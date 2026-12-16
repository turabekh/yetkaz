from datetime import datetime
from typing import Any

from sqlalchemy import any_, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role, Store, User
from app.core.tenancy.platform import (
    HostTaken,
    PlatformAdminAccount,
    ShopCounts,
    ShopDomain,
    ShopRecord,
    SlugTaken,
)
from app.infra.db.models import (
    OrderRow,
    PlatformAdminRow,
    ProductRow,
    StoreDomainRow,
    StoreRow,
    UserRow,
)
from app.infra.db.repos.accounts import user_from_row

HOST_UNIQUE = "uq_store_domains_host"
SLUG_UNIQUE = "stores_slug"


def admin_from_row(row: PlatformAdminRow) -> PlatformAdminAccount:
    return PlatformAdminAccount(row.id, row.username, row.password_hash, row.active)


def shop_from_row(row: StoreRow) -> ShopRecord:
    return ShopRecord(row.id, row.slug, row.name, row.active, row.created_at)


class SqlPlatformAdminRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, admin_id: str) -> PlatformAdminAccount | None:
        row = await self.session.scalar(
            select(PlatformAdminRow).where(PlatformAdminRow.id == admin_id)
        )
        return admin_from_row(row) if row else None

    async def get_by_username(self, username: str) -> PlatformAdminAccount | None:
        row = await self.session.scalar(
            select(PlatformAdminRow).where(PlatformAdminRow.username == username)
        )
        return admin_from_row(row) if row else None

    async def add(self, admin: PlatformAdminAccount) -> None:
        self.session.add(
            PlatformAdminRow(
                id=admin.id,
                username=admin.username,
                password_hash=admin.password_hash,
                active=admin.active,
            )
        )
        await self.session.flush()


class SqlShopRepo:
    def __init__(self, session: AsyncSession, tenant_cache: Any = None) -> None:
        self.session = session
        self.tenant_cache = tenant_cache

    def forget_hosts(self) -> None:
        if self.tenant_cache is not None:
            self.tenant_cache.clear()

    async def every(self) -> list[ShopRecord]:
        rows = await self.session.scalars(
            select(StoreRow).order_by(StoreRow.created_at.desc(), StoreRow.id.desc())
        )
        return [shop_from_row(row) for row in rows]

    async def get(self, shop_id: str) -> ShopRecord | None:
        row = await self.session.scalar(select(StoreRow).where(StoreRow.id == shop_id))
        return shop_from_row(row) if row else None

    async def slug_exists(self, slug: str) -> bool:
        found = await self.session.scalar(select(StoreRow.id).where(StoreRow.slug == slug))
        return found is not None

    async def add(self, store: Store) -> None:
        try:
            async with self.session.begin_nested():
                self.session.add(
                    StoreRow(id=store.id, name=store.name, slug=store.slug, active=store.active)
                )
                await self.session.flush()
        except IntegrityError as exc:
            if SLUG_UNIQUE in str(exc.orig):
                raise SlugTaken() from exc
            raise
        self.forget_hosts()

    async def update(self, shop_id: str, name: str, active: bool) -> None:
        await self.session.execute(
            update(StoreRow)
            .where(StoreRow.id == shop_id)
            .values(name=name, active=active)
            .execution_options(synchronize_session="fetch")
        )
        self.forget_hosts()

    async def domains(self, shop_id: str) -> list[ShopDomain]:
        rows = await self.session.scalars(
            select(StoreDomainRow)
            .where(StoreDomainRow.store_id == shop_id)
            .order_by(StoreDomainRow.created_at, StoreDomainRow.id)
        )
        return [ShopDomain(row.id, row.host) for row in rows]

    async def add_domain(self, shop_id: str, host: str) -> None:
        try:
            async with self.session.begin_nested():
                self.session.add(StoreDomainRow(store_id=shop_id, host=host))
                await self.session.flush()
        except IntegrityError as exc:
            if HOST_UNIQUE in str(exc.orig):
                raise HostTaken() from exc
            raise
        self.forget_hosts()

    async def remove_domain(self, shop_id: str, domain_id: str) -> str | None:
        host = await self.session.scalar(
            delete(StoreDomainRow)
            .where(StoreDomainRow.id == domain_id, StoreDomainRow.store_id == shop_id)
            .returning(StoreDomainRow.host)
        )
        self.forget_hosts()
        return host

    async def counts(self, shop_id: str, orders_since: datetime) -> ShopCounts:
        products = await self.session.scalar(
            select(func.count()).select_from(ProductRow).where(ProductRow.store_id == shop_id)
        )
        customers = await self.session.scalar(
            select(func.count())
            .select_from(UserRow)
            .where(UserRow.store_id == shop_id, str(Role.CUSTOMER) == any_(UserRow.roles))
        )
        orders = await self.session.scalar(
            select(func.count())
            .select_from(OrderRow)
            .where(OrderRow.store_id == shop_id, OrderRow.created_at >= orders_since)
        )
        return ShopCounts(products or 0, customers or 0, orders or 0)

    async def owner(self, shop_id: str) -> User | None:
        row = await self.session.scalar(
            select(UserRow)
            .where(UserRow.store_id == shop_id, str(Role.OWNER) == any_(UserRow.roles))
            .order_by(UserRow.active.desc(), UserRow.created_at, UserRow.id)
            .limit(1)
        )
        return user_from_row(row) if row else None
