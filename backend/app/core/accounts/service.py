import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NoReturn

from app.core.accounts.entities import RefreshToken as RefreshTokenEntity
from app.core.accounts.entities import Role, Session, Store, ThrottleLimits, User
from app.core.accounts.errors import (
    InvalidCredentials,
    PasswordTooShort,
    RefreshTokenReplayed,
    SessionExpired,
    StoreNotConfigured,
    TooManyAttempts,
)
from app.core.accounts.ports import (
    AccessTokens,
    LoginThrottle,
    PasswordHasher,
    RefreshTokenRepo,
    StoreRepo,
    UserRepo,
)
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.settings.service import SettingsService

MIN_PASSWORD_LENGTH = 12
DEFAULT_STORE_SLUG = "main"
DEFAULT_STORE_NAME = "Yetkaz"


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def check_password_rule(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordTooShort()


def normalise_username(username: str) -> str:
    return username.strip().lower()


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

    async def login(self, username: str, password: str, ip: str | None = None) -> Session:
        store = await self.stores.get_by_slug(self.store_slug)
        if store is None:
            raise StoreNotConfigured()
        name = normalise_username(username)
        now = self.clock.now()
        if await self.throttle.blocked(name, ip, now, await self.throttle_limits(store.id)):
            raise TooManyAttempts()
        user = await self.users.get_by_username(store.id, name)
        if user is None:
            await self.hasher.hash(password)
            await self.fail_login(store.id, None, name, ip, now, "unknown_user")
        elif not await self.hasher.verify(user.password_hash, password):
            await self.fail_login(store.id, user.id, name, ip, now, "wrong_password")
        elif not user.active:
            await self.fail_login(store.id, user.id, name, ip, now, "inactive")
        await self.throttle.reset(name)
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
        await self.throttle.record_failure(username, ip, now)
        await self.audit.record(
            "auth.login_failed",
            "user",
            user_id,
            after={"username": username, "reason": reason},
            store_id=store_id,
            actor_id=user_id,
        )
        raise InvalidCredentials()

    async def refresh(self, refresh_token: str | None) -> Session:
        if not refresh_token:
            raise SessionExpired()
        stored = await self.refresh_tokens.get_by_hash(hash_refresh_token(refresh_token))
        now = self.clock.now()
        if stored is None or stored.expires_at <= now:
            raise SessionExpired()
        if stored.revoked_at is not None:
            await self.refresh_tokens.revoke_all_for_user(stored.store_id, stored.user_id, now)
            raise RefreshTokenReplayed()
        user = await self.users.get(stored.user_id)
        if user is None or not user.active:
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
        check_password_rule(password)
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
