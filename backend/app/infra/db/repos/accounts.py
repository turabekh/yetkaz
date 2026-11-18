from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import RefreshToken, Role, Store, User
from app.infra.db.models import RefreshTokenRow, StoreRow, UserRow


def user_from_row(row: UserRow) -> User:
    return User(
        id=row.id,
        store_id=row.store_id,
        username=row.username,
        password_hash=row.password_hash,
        roles=tuple(Role(role) for role in row.roles),
        active=row.active,
        locale=row.locale,
    )


def token_from_row(row: RefreshTokenRow) -> RefreshToken:
    return RefreshToken(
        id=row.id,
        store_id=row.store_id,
        user_id=row.user_id,
        token_hash=row.token_hash,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
    )


class SqlStoreRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_slug(self, slug: str) -> Store | None:
        row = await self.session.scalar(select(StoreRow).where(StoreRow.slug == slug))
        return Store(id=row.id, name=row.name, slug=row.slug) if row else None

    async def add(self, store: Store) -> None:
        self.session.add(StoreRow(id=store.id, name=store.name, slug=store.slug))
        await self.session.flush()


class SqlUserRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, user_id: str) -> User | None:
        row = await self.session.get(UserRow, user_id)
        return user_from_row(row) if row else None

    async def get_by_username(self, store_id: str, username: str) -> User | None:
        row = await self.session.scalar(
            select(UserRow).where(UserRow.store_id == store_id, UserRow.username == username)
        )
        return user_from_row(row) if row else None

    async def add(self, user: User) -> None:
        self.session.add(
            UserRow(
                id=user.id,
                store_id=user.store_id,
                username=user.username,
                password_hash=user.password_hash,
                roles=[str(role) for role in user.roles],
                active=user.active,
                locale=user.locale,
            )
        )
        await self.session.flush()


class SqlRefreshTokenRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, token: RefreshToken) -> None:
        self.session.add(
            RefreshTokenRow(
                id=token.id,
                store_id=token.store_id,
                user_id=token.user_id,
                token_hash=token.token_hash,
                expires_at=token.expires_at,
                revoked_at=token.revoked_at,
            )
        )
        await self.session.flush()

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        row = await self.session.scalar(
            select(RefreshTokenRow).where(RefreshTokenRow.token_hash == token_hash)
        )
        return token_from_row(row) if row else None

    async def revoke(self, token_id: str, at: datetime) -> bool:
        revoked = await self.session.scalar(
            update(RefreshTokenRow)
            .where(RefreshTokenRow.id == token_id, RefreshTokenRow.revoked_at.is_(None))
            .values(revoked_at=at)
            .returning(RefreshTokenRow.id)
        )
        return revoked is not None

    async def revoke_all_for_user(self, store_id: str, user_id: str, at: datetime) -> int:
        revoked = await self.session.scalars(
            update(RefreshTokenRow)
            .where(
                RefreshTokenRow.store_id == store_id,
                RefreshTokenRow.user_id == user_id,
                RefreshTokenRow.revoked_at.is_(None),
            )
            .values(revoked_at=at)
            .returning(RefreshTokenRow.id)
        )
        return len(revoked.all())
