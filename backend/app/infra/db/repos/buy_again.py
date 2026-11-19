from collections.abc import Collection
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on

from app.core.catalog.entities import Product
from app.core.orders.buy_again import BuyAgainRepo, FrequentRow
from app.infra.db.models import OrderItemRow, OrderRow, ProductRow
from app.infra.db.repos.catalog import product_from_row


class SqlBuyAgainRepo(BuyAgainRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def products(self, store_id: str, product_ids: Collection[str]) -> dict[str, Product]:
        if not product_ids:
            return {}
        rows = await self.session.scalars(
            select(ProductRow).where(
                ProductRow.store_id == store_id, ProductRow.id.in_(list(product_ids))
            )
        )
        return {row.id: product_from_row(row) for row in rows}

    async def frequent(
        self,
        store_id: str,
        customer_id: str,
        since: datetime,
        excluded_status: str,
        limit: int,
    ) -> list[FrequentRow]:
        scope = (
            OrderItemRow.store_id == store_id,
            OrderRow.store_id == store_id,
            OrderRow.customer_id == customer_id,
            OrderRow.status != excluded_status,
            OrderRow.placed_at >= since,
            OrderItemRow.substitute_for.is_(None),
        )
        orders_count = func.count(func.distinct(OrderRow.id)).label("orders_count")
        last_placed = func.max(OrderRow.placed_at).label("last_placed")
        ranked = await self.session.execute(
            select(ProductRow, orders_count, last_placed)
            .select_from(OrderItemRow)
            .join(OrderRow, OrderRow.id == OrderItemRow.order_id)
            .join(ProductRow, ProductRow.id == OrderItemRow.product_id)
            .where(*scope, ProductRow.store_id == store_id, ProductRow.active.is_(True))
            .group_by(ProductRow.id)
            .order_by(orders_count.desc(), last_placed.desc(), ProductRow.id)
            .limit(limit)
        )
        found = list(ranked.all())
        if not found:
            return []
        ids = [row[0].id for row in found]
        last_rows = await self.session.execute(
            select(OrderItemRow.product_id, OrderItemRow.requested_qty)
            .join(OrderRow, OrderRow.id == OrderItemRow.order_id)
            .where(*scope, OrderItemRow.product_id.in_(ids))
            .order_by(
                OrderItemRow.product_id,
                OrderRow.placed_at.desc(),
                OrderRow.id.desc(),
                OrderItemRow.sort,
            )
            .ext(distinct_on(OrderItemRow.product_id))
        )
        last_qty: dict[str, Decimal] = {row[0]: row[1] for row in last_rows.all()}
        return [
            FrequentRow(product_from_row(product), count, placed, last_qty[product.id])
            for product, count, placed in found
        ]
