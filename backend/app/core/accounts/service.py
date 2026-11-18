import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from app.core.accounts.entities import RefreshToken as RefreshTokenEntity
from app.core.accounts.entities import Role, Session, Store, User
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
from app.core.clock import Clock
from app.core.ids import new_id

MIN_PASSWORD_LENGTH = 12
DEFAULT_STORE_SLUG = "main"
DEFAULT_STORE_NAME = "Yetkaz"
ACCESS_TTL = timedelta(minutes=15)
REFRESH_TTL = timedelta(days=30)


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
    store_slug: str = DEFAULT_STORE_SLUG
    access_ttl: timedelta = ACCESS_TTL
    refresh_ttl: timedelta = REFRESH_TTL

    async def login(self, username: str, password: str, ip: str | None = None) -> Session:
        store = await self.stores.get_by_slug(self.store_slug)
        if store is None:
            raise StoreNotConfigured()
        name = normalise_username(username)
        now = self.clock.now()
        if await self.throttle.blocked(name, ip, now):
            raise TooManyAttempts()
        user = await self.users.get_by_username(store.id, name)
        if user is None:
            await self.hasher.hash(password)
            await self.throttle.record_failure(name, ip, now)
            raise InvalidCredentials()
        if not await self.hasher.verify(user.password_hash, password) or not user.active:
            await self.throttle.record_failure(name, ip, now)
            raise InvalidCredentials()
        await self.throttle.reset(name)
        return await self.open_session(user)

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
        if stored is not None and stored.revoked_at is None:
            await self.refresh_tokens.revoke(stored.id, self.clock.now())

    async def me(self, user_id: str) -> User:
        user = await self.users.get(user_id)
        if user is None or not user.active:
            raise SessionExpired()
        return user

    async def open_session(self, user: User) -> Session:
        now = self.clock.now()
        access_expires_at = now + self.access_ttl
        refresh_expires_at = now + self.refresh_ttl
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
