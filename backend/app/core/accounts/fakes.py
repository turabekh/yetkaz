from dataclasses import replace
from datetime import UTC, datetime

from app.core.accounts.entities import (
    AccessClaims,
    ImpersonationClaims,
    RefreshToken,
    Role,
    Store,
    User,
)
from app.core.accounts.errors import PhoneTaken, SessionExpired


class PlainHasher:
    async def hash(self, password: str) -> str:
        return f"plain:{password}"

    async def verify(self, password_hash: str, password: str) -> bool:
        return password_hash == f"plain:{password}"


class FakeAccessTokens:
    def issue(self, user: User, expires_at: datetime) -> str:
        roles = ",".join(user.roles)
        return f"{user.id}|{user.store_id}|{roles}|{expires_at.timestamp()}"

    def decode(self, token: str, now: datetime) -> AccessClaims:
        try:
            user_id, store_id, roles, expires = token.split("|")
            expires_at = datetime.fromtimestamp(float(expires), UTC)
        except ValueError as exc:
            raise SessionExpired() from exc
        if expires_at <= now:
            raise SessionExpired()
        parsed = frozenset(Role(role) for role in roles.split(",") if role)
        return AccessClaims(user_id, store_id, parsed, expires_at)


class InMemoryStoreRepo:
    def __init__(self) -> None:
        self.rows: dict[str, Store] = {}

    async def get_by_slug(self, slug: str) -> Store | None:
        return next((store for store in self.rows.values() if store.slug == slug), None)

    async def add(self, store: Store) -> None:
        self.rows[store.id] = store


class InMemoryUserRepo:
    def __init__(self) -> None:
        self.rows: dict[str, User] = {}

    async def get(self, user_id: str) -> User | None:
        return self.rows.get(user_id)

    async def get_by_username(self, store_id: str, username: str) -> User | None:
        return next(
            (u for u in self.rows.values() if u.store_id == store_id and u.username == username),
            None,
        )

    async def get_by_phone(self, store_id: str, phone: str) -> User | None:
        return next(
            (u for u in self.rows.values() if u.store_id == store_id and u.phone == phone),
            None,
        )

    async def add(self, user: User) -> None:
        if user.phone is not None and await self.get_by_phone(user.store_id, user.phone):
            raise PhoneTaken()
        self.rows[user.id] = user

    async def active_owner_ids(self, store_id: str, lock: bool = False) -> list[str]:
        return sorted(
            u.id
            for u in self.rows.values()
            if u.store_id == store_id and u.active and Role.OWNER in u.roles
        )

    async def list(self, store_id: str) -> list[User]:
        return sorted(
            (u for u in self.rows.values() if u.store_id == store_id),
            key=lambda u: u.username or "",
        )

    async def update(self, user: User) -> None:
        self.rows[user.id] = user


class InMemoryRefreshTokenRepo:
    def __init__(self) -> None:
        self.rows: dict[str, RefreshToken] = {}

    async def add(self, token: RefreshToken) -> None:
        self.rows[token.id] = token

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        return next((t for t in self.rows.values() if t.token_hash == token_hash), None)

    async def revoke(self, token_id: str, at: datetime) -> bool:
        token = self.rows.get(token_id)
        if token is None or token.revoked_at is not None:
            return False
        self.rows[token_id] = replace(token, revoked_at=at)
        return True

    async def revoke_all_for_user(self, store_id: str, user_id: str, at: datetime) -> int:
        live = [
            t
            for t in self.rows.values()
            if t.store_id == store_id and t.user_id == user_id and t.revoked_at is None
        ]
        for token in live:
            self.rows[token.id] = replace(token, revoked_at=at)
        return len(live)


class FakeImpersonationTokens:
    def issue(self, actor_id: str, target_id: str, store_id: str, expires_at: datetime) -> str:
        return f"imp|{actor_id}|{target_id}|{store_id}|{expires_at.timestamp()}"

    def decode(self, token: str, now: datetime) -> ImpersonationClaims:
        try:
            kind, actor_id, target_id, store_id, expires = token.split("|")
            expires_at = datetime.fromtimestamp(float(expires), UTC)
        except ValueError as exc:
            raise SessionExpired() from exc
        if kind != "imp" or expires_at <= now:
            raise SessionExpired()
        return ImpersonationClaims(actor_id, target_id, store_id, expires_at)
