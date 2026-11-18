from collections.abc import Collection, Sequence
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.sales.entities import PaymentMethod, Sale, SaleLine, SaleProduct, SaleStatus
from app.core.sales.errors import SaleClientIdTaken
from app.infra.db.models import ProductRow, SaleLineRow, SaleRow, UserRow


def to_sale(row: SaleRow) -> Sale:
    return Sale(
        id=row.id,
        store_id=row.store_id,
        number=row.number,
        client_id=row.client_id,
        status=SaleStatus(row.status),
        payment_method=PaymentMethod(row.payment_method),
        total=row.total,
        cashier_id=row.cashier_id,
        completed_at=row.completed_at,
        voided_at=row.voided_at,
        voided_by=row.voided_by,
        void_reason=row.void_reason,
    )


class SqlSaleRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def products(self, store_id: str, product_ids: Collection[str]) -> dict[str, SaleProduct]:
        if not product_ids:
            return {}
        rows = await self.session.scalars(
            select(ProductRow).where(
                ProductRow.store_id == store_id, ProductRow.id.in_(list(product_ids))
            )
        )
        return {
            r.id: SaleProduct(
                id=r.id,
                name_uz=r.name_uz,
                name_ru=r.name_ru,
                unit=r.unit,
                step=r.step,
                is_weighed=r.is_weighed,
                price=r.price,
                last_cost=r.last_cost,
                active=r.active,
            )
            for r in rows
        }

    async def by_client_id(self, store_id: str, client_id: str) -> Sale | None:
        row = await self.session.scalar(
            select(SaleRow)
            .where(SaleRow.store_id == store_id, SaleRow.client_id == client_id)
            .execution_options(populate_existing=True)
        )
        return to_sale(row) if row else None

    async def next_number(self, store_id: str) -> int:
        # AI-CONTEXT: advisory lock serialises same client_id retries; never FOR UPDATE stores.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"sale_number:{store_id}"},
        )
        current = await self.session.scalar(
            select(func.coalesce(func.max(SaleRow.number), 0)).where(SaleRow.store_id == store_id)
        )
        return int(current) + 1

    async def add(self, sale: Sale, lines: Sequence[SaleLine]) -> None:
        try:
            self.session.add(
                SaleRow(
                    id=sale.id,
                    store_id=sale.store_id,
                    number=sale.number,
                    client_id=sale.client_id,
                    status=str(sale.status),
                    payment_method=str(sale.payment_method),
                    total=sale.total,
                    cashier_id=sale.cashier_id,
                    completed_at=sale.completed_at,
                )
            )
            await self.session.flush()
        except IntegrityError as exc:
            if "uq_sales_store_id_client_id" in str(exc.orig):
                raise SaleClientIdTaken() from exc
            raise
        self.session.add_all(
            SaleLineRow(
                id=x.id,
                store_id=x.store_id,
                sale_id=x.sale_id,
                product_id=x.product_id,
                qty=x.qty,
                unit_price=x.unit_price,
                line_total=x.line_total,
                unit_cost=x.unit_cost,
                sort=x.sort,
            )
            for x in lines
        )
        await self.session.flush()

    async def get(self, store_id: str, sale_id: str, lock: bool = False) -> Sale | None:
        query = (
            select(SaleRow)
            .where(SaleRow.store_id == store_id, SaleRow.id == sale_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update(key_share=True)
        row = await self.session.scalar(query)
        return to_sale(row) if row else None

    async def save(self, sale: Sale) -> None:
        row = await self.session.get(SaleRow, sale.id)
        if row is None or row.store_id != sale.store_id:
            return
        row.status = str(sale.status)
        row.voided_at = sale.voided_at
        row.voided_by = sale.voided_by
        row.void_reason = sale.void_reason
        await self.session.flush()

    async def lines(self, store_id: str, sale_ids: Collection[str]) -> dict[str, list[SaleLine]]:
        found: dict[str, list[SaleLine]] = {i: [] for i in sale_ids}
        if not sale_ids:
            return found
        rows = await self.session.execute(
            select(SaleLineRow, ProductRow.name_uz, ProductRow.name_ru, ProductRow.unit)
            .join(ProductRow, ProductRow.id == SaleLineRow.product_id)
            .where(SaleLineRow.store_id == store_id, SaleLineRow.sale_id.in_(list(sale_ids)))
            .order_by(SaleLineRow.sale_id, SaleLineRow.sort)
        )
        for line, name_uz, name_ru, unit in rows:
            found[line.sale_id].append(
                SaleLine(
                    id=line.id,
                    store_id=line.store_id,
                    sale_id=line.sale_id,
                    product_id=line.product_id,
                    qty=line.qty,
                    unit_price=line.unit_price,
                    line_total=line.line_total,
                    unit_cost=line.unit_cost,
                    sort=line.sort,
                    name_uz=name_uz,
                    name_ru=name_ru,
                    unit=unit,
                )
            )
        return found

    async def usernames(self, store_id: str, user_ids: Collection[str]) -> dict[str, str]:
        if not user_ids:
            return {}
        rows = await self.session.execute(
            select(UserRow.id, UserRow.username).where(
                UserRow.store_id == store_id, UserRow.id.in_(list(user_ids))
            )
        )
        return {str(i): str(name) for i, name in rows.tuples()}

    async def list(
        self,
        store_id: str,
        start: datetime,
        end: datetime,
        cashier_id: str | None,
        status: SaleStatus | None,
    ) -> list[Sale]:
        query = select(SaleRow).where(
            SaleRow.store_id == store_id,
            SaleRow.completed_at >= start,
            SaleRow.completed_at < end,
        )
        if cashier_id is not None:
            query = query.where(SaleRow.cashier_id == cashier_id)
        if status is not None:
            query = query.where(SaleRow.status == str(status))
        rows = await self.session.scalars(query.order_by(SaleRow.number.desc()))
        return [to_sale(r) for r in rows]
