from datetime import datetime
from typing import Any

from sqlalchemy import any_, delete, func, not_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import RefreshToken, Role, Store, TelegramLinkCode, User
from app.core.accounts.errors import PhoneTaken, TelegramAccountTaken, UsernameTaken
from app.infra.db.models import (
    RefreshTokenRow,
    StoreDomainRow,
    StoreRow,
    TelegramLinkCodeRow,
    UserRow,
)


def user_from_row(row: UserRow) -> User:
    return User(
        id=row.id,
        store_id=row.store_id,
        username=row.username,
        password_hash=row.password_hash,
        roles=tuple(Role(role) for role in row.roles),
        active=row.active,
        locale=row.locale,
        phone=row.phone,
        full_name=row.full_name,
        telegram_id=row.telegram_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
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


def store_from_row(row: StoreRow) -> Store:
    return Store(id=row.id, name=row.name, slug=row.slug, active=row.active)


class SqlStoreRepo:
    def __init__(self, session: AsyncSession, tenant_cache: Any = None) -> None:
        self.session = session
        self.tenant_cache = tenant_cache

    def forget_hosts(self) -> None:
        if self.tenant_cache is not None:
            self.tenant_cache.clear()

    async def set_active(self, store_id: str, active: bool) -> None:
        await self.session.execute(
            update(StoreRow).where(StoreRow.id == store_id).values(active=active)
        )
        self.forget_hosts()

    async def active_ids(self) -> list[str]:
        rows = await self.session.scalars(
            select(StoreRow.id).where(StoreRow.active.is_(True)).order_by(StoreRow.id)
        )
        return [str(row) for row in rows]

    async def is_active(self, store_id: str) -> bool:
        active = await self.session.scalar(select(StoreRow.active).where(StoreRow.id == store_id))
        return bool(active)

    async def activity_counts(self) -> tuple[int, int]:
        rows = await self.session.execute(
            select(StoreRow.active, func.count()).group_by(StoreRow.active)
        )
        counts = {bool(active): int(count) for active, count in rows}
        return counts.get(True, 0), counts.get(False, 0)

    async def get_by_slug(self, slug: str) -> Store | None:
        row = await self.session.scalar(select(StoreRow).where(StoreRow.slug == slug))
        return store_from_row(row) if row else None

    async def by_slug(self, slug: str) -> Store | None:
        return await self.get_by_slug(slug)

    async def by_host(self, host: str) -> Store | None:
        row = await self.session.scalar(
            select(StoreRow)
            .join(StoreDomainRow, StoreDomainRow.store_id == StoreRow.id)
            .where(StoreDomainRow.host == host)
        )
        return store_from_row(row) if row else None

    async def add(self, store: Store) -> None:
        self.session.add(
            StoreRow(id=store.id, name=store.name, slug=store.slug, active=store.active)
        )
        await self.session.flush()

    async def slug_of(self, store_id: str) -> str | None:
        return await self.session.scalar(select(StoreRow.slug).where(StoreRow.id == store_id))

    async def first_host(self, store_id: str) -> str | None:
        return await self.session.scalar(
            select(StoreDomainRow.host)
            .where(StoreDomainRow.store_id == store_id)
            .order_by(StoreDomainRow.id)
            .limit(1)
        )

    async def add_domain(self, store_id: str, host: str) -> None:
        self.session.add(StoreDomainRow(store_id=store_id, host=host))
        await self.session.flush()
        self.forget_hosts()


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

    async def get_by_phone(self, store_id: str, phone: str) -> User | None:
        row = await self.session.scalar(
            select(UserRow).where(UserRow.store_id == store_id, UserRow.phone == phone)
        )
        return user_from_row(row) if row else None

    async def add(self, user: User) -> None:
        row = UserRow(
            id=user.id,
            store_id=user.store_id,
            username=user.username,
            password_hash=user.password_hash,
            roles=[str(role) for role in user.roles],
            active=user.active,
            locale=user.locale,
            phone=user.phone,
            full_name=user.full_name,
            telegram_id=user.telegram_id,
        )
        if user.created_at is not None:
            row.created_at = user.created_at
        if user.updated_at is not None:
            row.updated_at = user.updated_at
        self.session.add(row)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if "uq_users_store_id_username" in str(exc.orig):
                raise UsernameTaken() from exc
            if "uq_users_store_id_phone" in str(exc.orig):
                raise PhoneTaken() from exc
            if "uq_users_customer_telegram_id" in str(exc.orig):
                raise TelegramAccountTaken() from exc
            raise

    async def active_owner_ids(self, store_id: str, lock: bool = False) -> list[str]:
        query = (
            select(UserRow.id)
            .where(
                UserRow.store_id == store_id,
                UserRow.active.is_(True),
                str(Role.OWNER) == any_(UserRow.roles),
            )
            .order_by(UserRow.id)
        )
        if lock:
            query = query.with_for_update()
        return list(await self.session.scalars(query))

    async def list(self, store_id: str) -> list[User]:
        rows = await self.session.scalars(
            select(UserRow)
            .where(UserRow.store_id == store_id)
            .order_by(UserRow.username, UserRow.id)
        )
        return [user_from_row(row) for row in rows]

    async def update(self, user: User) -> None:
        values = {
            "password_hash": user.password_hash,
            "roles": [str(role) for role in user.roles],
            "active": user.active,
            "locale": user.locale,
            "full_name": user.full_name,
        }
        if user.updated_at is not None:
            values["updated_at"] = user.updated_at
        await self.session.execute(
            update(UserRow)
            .where(UserRow.id == user.id, UserRow.store_id == user.store_id)
            .values(**values)
            .execution_options(synchronize_session="fetch")
        )

    async def get_customer_by_telegram_id(self, store_id: str, telegram_id: int) -> User | None:
        row = await self.session.scalar(
            select(UserRow).where(
                UserRow.store_id == store_id,
                UserRow.telegram_id == telegram_id,
                str(Role.CUSTOMER) == any_(UserRow.roles),
            )
        )
        return user_from_row(row) if row else None

    async def set_telegram_id(self, user: User, telegram_id: int | None) -> None:
        await self.session.execute(
            update(UserRow)
            .where(UserRow.id == user.id, UserRow.store_id == user.store_id)
            .values(telegram_id=telegram_id)
            .execution_options(synchronize_session="fetch")
        )

    async def clear_staff_telegram_id(self, store_id: str, telegram_id: int) -> tuple[str, ...]:
        cleared = await self.session.scalars(
            update(UserRow)
            .where(
                UserRow.store_id == store_id,
                UserRow.telegram_id == telegram_id,
                not_(str(Role.CUSTOMER) == any_(UserRow.roles)),
            )
            .values(telegram_id=None)
            .returning(UserRow.id)
            .execution_options(synchronize_session="fetch")
        )
        return tuple(cleared)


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


class SqlTelegramLinkCodeRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, code: TelegramLinkCode) -> None:
        self.session.add(
            TelegramLinkCodeRow(
                id=code.id,
                store_id=code.store_id,
                user_id=code.user_id,
                code_hash=code.code_hash,
                expires_at=code.expires_at,
                created_at=code.created_at,
                used_at=code.used_at,
            )
        )
        await self.session.flush()

    async def discard_unused(self, store_id: str, user_id: str) -> None:
        await self.session.execute(
            delete(TelegramLinkCodeRow).where(
                TelegramLinkCodeRow.store_id == store_id,
                TelegramLinkCodeRow.user_id == user_id,
                TelegramLinkCodeRow.used_at.is_(None),
            )
        )

    async def get_by_hash(self, code_hash: str) -> TelegramLinkCode | None:
        row = await self.session.scalar(
            select(TelegramLinkCodeRow).where(TelegramLinkCodeRow.code_hash == code_hash)
        )
        if row is None:
            return None
        return TelegramLinkCode(
            row.id,
            row.store_id,
            row.user_id,
            row.code_hash,
            row.expires_at,
            row.created_at,
            row.used_at,
        )

    async def mark_used(self, code_id: str, at: datetime) -> bool:
        used = await self.session.scalar(
            update(TelegramLinkCodeRow)
            .where(TelegramLinkCodeRow.id == code_id, TelegramLinkCodeRow.used_at.is_(None))
            .values(used_at=at)
            .returning(TelegramLinkCodeRow.id)
        )
        return used is not None
