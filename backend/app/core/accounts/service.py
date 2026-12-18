import hashlib
import secrets
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import NoReturn

from app.core.accounts.entities import (
    STAFF_LOCALES,
    Role,
    Session,
    Store,
    TelegramPublicInfo,
    ThrottleLimits,
    User,
    is_customer,
    is_staff,
)
from app.core.accounts.entities import RefreshToken as RefreshTokenEntity
from app.core.accounts.errors import (
    InvalidCredentials,
    PasswordTooShort,
    PasswordWeak,
    PhoneInvalid,
    PhoneTaken,
    RefreshTokenReplayed,
    SessionExpired,
    StoreNotConfigured,
    TelegramInitDataInvalid,
    TooManyAttempts,
)
from app.core.accounts.phone import mask_phone, normalise_phone
from app.core.accounts.ports import (
    AccessTokens,
    LoginThrottle,
    PasswordHasher,
    RefreshTokenRepo,
    StoreRepo,
    UserRepo,
)
from app.core.accounts.telegram_auth import verify_init_data
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.errors import ValidationFailed
from app.core.ids import new_id
from app.core.settings.service import SettingsService
from app.core.telegram.ports import TelegramChatRepo
from app.core.tenancy.context import forbid_default_store

MIN_PASSWORD_LENGTH = 12
STAFF_PASSWORD_MIN = 8
CUSTOMER_PASSWORD_MIN = 6
CUSTOMER_PASSWORD_MAX = 128
FULL_NAME_MAX = 100
PHONE_THROTTLE_PREFIX = "phone:"
CUSTOMER_IP_PREFIX = "customer-ip:"
REGISTER_THROTTLE_PREFIX = "register:"
TELEGRAM_THROTTLE_PREFIX = "telegram-signin:"
UNKNOWN_IP = "unknown"
DEFAULT_STORE_SLUG = "main"
DEFAULT_STORE_NAME = "Yetkaz"


def new_telegram_customer(
    store_id: str, telegram_id: int, full_name: str | None, locale: str, now: datetime
) -> User:
    name = " ".join((full_name or "").split())[:FULL_NAME_MAX]
    return User(
        id=new_id(),
        store_id=store_id,
        username=None,
        password_hash="",
        roles=(Role.CUSTOMER,),
        locale=locale,
        full_name=name or None,
        telegram_id=telegram_id,
        created_at=now,
        updated_at=now,
    )


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def check_password_rule(password: str, minimum: int = STAFF_PASSWORD_MIN) -> None:
    if len(password) < minimum:
        raise PasswordTooShort()


def check_customer_password(password: str) -> None:
    if not CUSTOMER_PASSWORD_MIN <= len(password) <= CUSTOMER_PASSWORD_MAX:
        raise PasswordWeak()


def clean_full_name(full_name: str) -> str:
    name = " ".join(full_name.split())
    if not name or len(name) > FULL_NAME_MAX or not name.isprintable():
        raise ValidationFailed(fields={"full_name": "invalid"})
    return name


def check_locale(locale: str) -> None:
    if locale not in STAFF_LOCALES:
        raise ValidationFailed(fields={"locale": "invalid"})


def normalise_username(username: str) -> str:
    return username.strip().lower()


def store_key(store_id: str, key: str) -> str:
    return f"{store_id}|{key}"


def customer_ip_key(ip: str | None) -> str | None:
    return None if ip is None else CUSTOMER_IP_PREFIX + ip


@dataclass
class AuthService:
    stores: StoreRepo
    users: UserRepo
    refresh_tokens: RefreshTokenRepo
    hasher: PasswordHasher
    access_tokens: AccessTokens
    clock: Clock
    throttle: LoginThrottle
    audit: AuditService
    settings: SettingsService
    store_slug: str = DEFAULT_STORE_SLUG
    bot_token: Callable[[], str] = str
    telegram_chats: TelegramChatRepo | None = None

    async def request_store(self, store_id: str | None) -> Store:
        if store_id is not None:
            return Store(id=store_id, name="", slug="")
        forbid_default_store("AuthService")
        store = await self.stores.get_by_slug(self.store_slug)
        if store is None:
            raise StoreNotConfigured()
        return store

    async def login(
        self, username: str, password: str, ip: str | None = None, store_id: str | None = None
    ) -> Session:
        store = await self.request_store(store_id)
        name = normalise_username(username)
        now = self.clock.now()
        if ":" in name:
            raise InvalidCredentials()
        if await self.throttle.blocked(
            store_key(store.id, name), ip, now, await self.throttle_limits(store.id)
        ):
            raise TooManyAttempts()
        user = await self.users.get_by_username(store.id, name)
        if user is None:
            await self.hasher.hash(password)
            await self.fail_login(store.id, None, name, ip, now, "unknown_user")
        elif not await self.hasher.verify(user.password_hash, password):
            await self.fail_login(store.id, user.id, name, ip, now, "wrong_password")
        elif not user.active:
            await self.fail_login(store.id, user.id, name, ip, now, "inactive")
        elif not is_staff(user):
            await self.fail_login(store.id, user.id, name, ip, now, "not_staff")
        await self.throttle.reset(store_key(store.id, name))
        session = await self.open_session(user)
        await self.audit.record(
            "auth.login",
            "user",
            user.id,
            after={"username": user.username, "roles": user.roles},
            store_id=user.store_id,
            actor_id=user.id,
        )
        return session

    async def throttle_limits(self, store_id: str) -> ThrottleLimits:
        return ThrottleLimits(
            max_per_username=await self.settings.get(
                "auth.login_max_failures_per_username", store_id
            ),
            max_per_ip=await self.settings.get("auth.login_max_failures_per_ip", store_id),
            window=timedelta(
                minutes=await self.settings.get("auth.login_failure_window_minutes", store_id)
            ),
        )

    async def fail_login(
        self,
        store_id: str,
        user_id: str | None,
        username: str,
        ip: str | None,
        now: datetime,
        reason: str,
    ) -> NoReturn:
        await self.throttle.record_failure(store_key(store_id, username), ip, now)
        subject = (
            {"phone": mask_phone(username.removeprefix(PHONE_THROTTLE_PREFIX))}
            if username.startswith(PHONE_THROTTLE_PREFIX)
            else {"username": username}
        )
        await self.audit.record(
            "auth.login_failed",
            "user",
            user_id,
            after={**subject, "reason": reason},
            store_id=store_id,
            actor_id=user_id,
        )
        raise InvalidCredentials()

    async def refresh(self, refresh_token: str | None, store_id: str | None = None) -> Session:
        if not refresh_token:
            raise SessionExpired()
        stored = await self.refresh_tokens.get_by_hash(hash_refresh_token(refresh_token))
        now = self.clock.now()
        if stored is None or stored.expires_at <= now:
            raise SessionExpired()
        if store_id is not None and stored.store_id != store_id:
            raise SessionExpired()
        if stored.revoked_at is not None:
            await self.refresh_tokens.revoke_all_for_user(stored.store_id, stored.user_id, now)
            raise RefreshTokenReplayed()
        user = await self.users.get(stored.user_id)
        if user is None or not user.active:
            raise SessionExpired()
        if store_id is not None and user.store_id != store_id:
            raise SessionExpired()
        if not await self.refresh_tokens.revoke(stored.id, now):
            raise SessionExpired()
        return await self.open_session(user)

    async def logout(self, refresh_token: str | None) -> None:
        if not refresh_token:
            return
        stored = await self.refresh_tokens.get_by_hash(hash_refresh_token(refresh_token))
        if stored is None or stored.revoked_at is not None:
            return
        if await self.refresh_tokens.revoke(stored.id, self.clock.now()):
            await self.audit.record(
                "auth.logout",
                "user",
                stored.user_id,
                store_id=stored.store_id,
                actor_id=stored.user_id,
            )

    async def me(self, user_id: str) -> User:
        user = await self.users.get(user_id)
        if user is None or not user.active:
            raise SessionExpired()
        return user

    async def register_customer(
        self,
        phone: str,
        password: str,
        full_name: str,
        locale: str = "uz",
        ip: str | None = None,
        store_id: str | None = None,
    ) -> Session:
        store = await self.request_store(store_id)
        await self.count_register_attempt(store.id, ip)
        canonical = normalise_phone(phone)
        name = clean_full_name(full_name)
        check_locale(locale)
        check_customer_password(password)
        if await self.users.get_by_phone(store.id, canonical) is not None:
            raise PhoneTaken()
        now = self.clock.now()
        user = User(
            id=new_id(),
            store_id=store.id,
            username=None,
            password_hash=await self.hasher.hash(password),
            roles=(Role.CUSTOMER,),
            locale=locale,
            phone=canonical,
            full_name=name,
            created_at=now,
            updated_at=now,
        )
        await self.users.add(user)
        await self.audit.record(
            "account.register",
            "user",
            user.id,
            after={"phone": mask_phone(canonical), "full_name": name, "locale": locale},
            store_id=store.id,
            actor_id=user.id,
        )
        return await self.open_session(user)

    async def count_register_attempt(
        self, store_id: str, ip: str | None, prefix: str = REGISTER_THROTTLE_PREFIX
    ) -> None:
        now = self.clock.now()
        limit = await self.settings.get("auth.register_max_per_ip", store_id)
        window = timedelta(
            minutes=await self.settings.get("auth.register_window_minutes", store_id)
        )
        key = store_key(store_id, prefix + (ip or UNKNOWN_IP))
        limits = ThrottleLimits(max_per_username=limit, max_per_ip=limit, window=window)
        if await self.throttle.blocked(key, None, now, limits):
            raise TooManyAttempts()
        await self.throttle.record_failure(key, None, now)

    async def login_customer(
        self, phone: str, password: str, ip: str | None = None, store_id: str | None = None
    ) -> Session:
        store = await self.request_store(store_id)
        now = self.clock.now()
        ip = customer_ip_key(ip)
        limits = await self.throttle_limits(store.id)
        try:
            canonical = normalise_phone(phone)
        except PhoneInvalid:
            if await self.throttle.blocked(
                store_key(store.id, PHONE_THROTTLE_PREFIX), ip, now, limits
            ):
                raise TooManyAttempts() from None
            await self.hasher.hash(password)
            await self.fail_login(store.id, None, PHONE_THROTTLE_PREFIX, ip, now, "bad_phone")
        key = PHONE_THROTTLE_PREFIX + canonical
        if await self.throttle.blocked(store_key(store.id, key), ip, now, limits):
            raise TooManyAttempts()
        user = await self.users.get_by_phone(store.id, canonical)
        if user is None:
            await self.hasher.hash(password)
            await self.fail_login(store.id, None, key, ip, now, "unknown_user")
        elif not await self.hasher.verify(user.password_hash, password):
            await self.fail_login(store.id, user.id, key, ip, now, "wrong_password")
        elif not user.active:
            await self.fail_login(store.id, user.id, key, ip, now, "inactive")
        elif not is_customer(user):
            await self.fail_login(store.id, user.id, key, ip, now, "not_customer")
        await self.throttle.reset(store_key(store.id, key))
        session = await self.open_session(user)
        await self.audit.record(
            "auth.login",
            "user",
            user.id,
            after={"phone": mask_phone(canonical), "roles": user.roles},
            store_id=user.store_id,
            actor_id=user.id,
        )
        return session

    async def update_profile(
        self, user_id: str, full_name: str | None = None, locale: str | None = None
    ) -> User:
        user = await self.me(user_id)
        changed = user
        if full_name is not None:
            if not is_customer(user):
                raise ValidationFailed(fields={"full_name": "not_allowed"})
            changed = replace(changed, full_name=clean_full_name(full_name))
        if locale is not None:
            check_locale(locale)
            changed = replace(changed, locale=locale)
        if changed == user:
            return user
        changed = replace(changed, updated_at=self.clock.now())
        await self.users.update(changed)
        await self.audit.record(
            "account.profile",
            "user",
            user.id,
            before={"full_name": user.full_name, "locale": user.locale},
            after={"full_name": changed.full_name, "locale": changed.locale},
            store_id=user.store_id,
            actor_id=user.id,
        )
        return changed

    async def open_session(self, user: User) -> Session:
        now = self.clock.now()
        access_minutes = await self.settings.get("auth.access_ttl_minutes", user.store_id)
        refresh_days = await self.settings.get("auth.refresh_ttl_days", user.store_id)
        access_expires_at = now + timedelta(minutes=access_minutes)
        refresh_expires_at = now + timedelta(days=refresh_days)
        raw_refresh = secrets.token_urlsafe(32)
        await self.refresh_tokens.add(
            RefreshTokenEntity(
                id=new_id(),
                store_id=user.store_id,
                user_id=user.id,
                token_hash=hash_refresh_token(raw_refresh),
                expires_at=refresh_expires_at,
            )
        )
        return Session(
            user=user,
            access_token=self.access_tokens.issue(user, access_expires_at),
            refresh_token=raw_refresh,
            access_expires_at=access_expires_at,
            refresh_expires_at=refresh_expires_at,
            roles=frozenset(user.roles),
        )

    async def ensure_store_and_owner(self, username: str, password: str) -> User:
        check_password_rule(password, MIN_PASSWORD_LENGTH)
        store = await self.stores.get_by_slug(self.store_slug)
        if store is None:
            store = Store(id=new_id(), name=DEFAULT_STORE_NAME, slug=self.store_slug)
            await self.stores.add(store)
        name = normalise_username(username)
        existing = await self.users.get_by_username(store.id, name)
        if existing is not None:
            return existing
        owner = User(
            id=new_id(),
            store_id=store.id,
            username=name,
            password_hash=await self.hasher.hash(password),
            roles=(Role.OWNER,),
        )
        await self.users.add(owner)
        return owner

    async def telegram_locale(self, store_id: str, telegram_id: int, language_code: str) -> str:
        if self.telegram_chats is not None:
            chat = await self.telegram_chats.get(store_id, telegram_id)
            if chat is not None and chat.locale in STAFF_LOCALES:
                return chat.locale
        return "ru" if language_code.lower().startswith("ru") else "uz"

    async def signin_telegram(
        self, init_data: str, ip: str | None = None, store_id: str | None = None
    ) -> Session:
        store = await self.request_store(store_id)
        now = self.clock.now()
        key = TELEGRAM_THROTTLE_PREFIX + (ip or UNKNOWN_IP)
        limit = await self.settings.get("telegram.signin_max_failures_per_ip", store.id)
        window = timedelta(
            minutes=await self.settings.get("telegram.signin_failure_window_minutes", store.id)
        )
        limits = ThrottleLimits(max_per_username=limit, max_per_ip=limit, window=window)
        if await self.throttle.blocked(key, None, now, limits):
            raise TooManyAttempts()
        max_age = await self.settings.get("telegram.init_data_max_age_minutes", store.id)
        try:
            identity = verify_init_data(
                init_data, await self.shop_bot_token(store.id), now, timedelta(minutes=max_age)
            )
        except TelegramInitDataInvalid:
            await self.throttle.record_failure(key, None, now)
            raise
        user = await self.users.get_customer_by_telegram_id(store.id, identity.telegram_id)
        created = user is None
        if user is None:
            user = new_telegram_customer(
                store.id,
                identity.telegram_id,
                f"{identity.first_name} {identity.last_name}",
                await self.telegram_locale(store.id, identity.telegram_id, identity.language_code),
                self.clock.now(),
            )
            await self.users.add(user)
        elif not user.active:
            raise InvalidCredentials()
        await self.audit.record(
            "account.telegram_signin",
            "user",
            user.id,
            after={"telegram_id": identity.telegram_id, "created": created},
            store_id=store.id,
            actor_id=user.id,
        )
        return await self.open_session(user)

    async def telegram_public(self, store_id: str | None = None) -> TelegramPublicInfo:
        if store_id is None:
            forbid_default_store("AuthService.telegram_public")
            store = await self.stores.get_by_slug(self.store_slug)
            store_id = store.id if store else None
        username = str(await self.settings.get("telegram.bot_username", store_id) or "").strip()
        return TelegramPublicInfo(
            username.removeprefix("@") or None, bool(await self.shop_bot_token(store_id))
        )

    async def shop_bot_token(self, store_id: str | None) -> str:
        stored = await self.settings.stored("telegram.bot_token", store_id)
        if stored:
            return stored
        return self.bot_token() if await self.settings.env_applies(store_id) else ""
