from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, cast, extract, func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.orders.placement import OrderStatus
from app.core.reports.dashboard import (
    DurationRow,
    DurationTotals,
    InstoreRow,
    InstoreTotals,
    OrderFigures,
)
from app.infra.db.models import DeliveryRow, OrderRow, SaleReturnRow, SaleRow, UserRow

VOICE_SOURCE = "voice"
SALE_COMPLETED = "completed"


def whole_seconds(end: Any, start: Any) -> Any:
    return cast(func.greatest(func.floor(extract("epoch", end - start)), 0), BigInteger)


def pick_scope(store_id: str, low: datetime, high: datetime) -> list[Any]:
    return [
        OrderRow.store_id == store_id,
        OrderRow.picking_started_at.is_not(None),
        OrderRow.packed_at.is_not(None),
        OrderRow.packed_at >= low,
        OrderRow.packed_at < high,
    ]


def delivery_scope(store_id: str, low: datetime, high: datetime) -> list[Any]:
    return [
        DeliveryRow.store_id == store_id,
        DeliveryRow.picked_up_at.is_not(None),
        DeliveryRow.delivered_at.is_not(None),
        DeliveryRow.delivered_at >= low,
        DeliveryRow.delivered_at < high,
    ]


def sale_scope(store_id: str, low: datetime, high: datetime) -> list[Any]:
    return [
        SaleRow.store_id == store_id,
        SaleRow.status == SALE_COMPLETED,
        SaleRow.completed_at >= low,
        SaleRow.completed_at < high,
    ]


def return_scope(store_id: str, low: datetime, high: datetime) -> list[Any]:
    return [
        SaleReturnRow.store_id == store_id,
        SaleReturnRow.created_at >= low,
        SaleReturnRow.created_at < high,
    ]


class SqlDashboardRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def order_figures(self, store_id: str, low: datetime, high: datetime) -> OrderFigures:
        delivered = OrderRow.status == OrderStatus.DELIVERED.value
        row = (
            await self.session.execute(
                select(
                    func.count(),
                    func.count().filter(OrderRow.source == VOICE_SOURCE),
                    func.coalesce(func.sum(OrderRow.total).filter(delivered), 0),
                ).where(
                    OrderRow.store_id == store_id,
                    OrderRow.placed_at >= low,
                    OrderRow.placed_at < high,
                )
            )
        ).one()
        return OrderFigures(int(row[0]), int(row[1]), int(row[2]))

    async def duration_totals(self, seconds: Any, scope: list[Any]) -> DurationTotals:
        row = (
            await self.session.execute(
                select(func.count(), func.coalesce(func.sum(seconds), 0)).where(*scope)
            )
        ).one()
        return DurationTotals(int(row[0]), int(row[1]))

    async def pick_totals(self, store_id: str, low: datetime, high: datetime) -> DurationTotals:
        seconds = whole_seconds(OrderRow.packed_at, OrderRow.picking_started_at)
        return await self.duration_totals(seconds, pick_scope(store_id, low, high))

    async def delivery_totals(self, store_id: str, low: datetime, high: datetime) -> DurationTotals:
        seconds = whole_seconds(DeliveryRow.delivered_at, DeliveryRow.picked_up_at)
        return await self.duration_totals(seconds, delivery_scope(store_id, low, high))

    async def instore_totals(self, store_id: str, low: datetime, high: datetime) -> InstoreTotals:
        sales = (
            await self.session.execute(
                select(func.count(), func.coalesce(func.sum(SaleRow.total), 0)).where(
                    *sale_scope(store_id, low, high)
                )
            )
        ).one()
        returns = (
            await self.session.execute(
                select(func.count(), func.coalesce(func.sum(SaleReturnRow.total), 0)).where(
                    *return_scope(store_id, low, high)
                )
            )
        ).one()
        return InstoreTotals(int(sales[0]), int(sales[1]), int(returns[0]), int(returns[1]))

    async def pick_rows(
        self, store_id: str, low: datetime, high: datetime, limit: int
    ) -> list[DurationRow]:
        seconds = whole_seconds(OrderRow.packed_at, OrderRow.picking_started_at)
        rows = await self.session.execute(
            select(
                OrderRow.id,
                OrderRow.number,
                OrderRow.picking_started_at,
                OrderRow.packed_at,
                seconds,
            )
            .where(*pick_scope(store_id, low, high))
            .order_by(OrderRow.packed_at.desc(), OrderRow.id.desc())
            .limit(limit)
        )
        return [DurationRow(r[0], int(r[1]), r[2], r[3], int(r[4])) for r in rows]

    async def delivery_rows(
        self, store_id: str, low: datetime, high: datetime, limit: int
    ) -> list[DurationRow]:
        seconds = whole_seconds(DeliveryRow.delivered_at, DeliveryRow.picked_up_at)
        rows = await self.session.execute(
            select(
                OrderRow.id,
                OrderRow.number,
                DeliveryRow.picked_up_at,
                DeliveryRow.delivered_at,
                seconds,
                DeliveryRow.provider,
            )
            .join(OrderRow, OrderRow.id == DeliveryRow.order_id)
            .where(*delivery_scope(store_id, low, high), OrderRow.store_id == store_id)
            .order_by(DeliveryRow.delivered_at.desc(), DeliveryRow.id.desc())
            .limit(limit)
        )
        return [DurationRow(r[0], int(r[1]), r[2], r[3], int(r[4]), r[5]) for r in rows]

    async def instore_rows(
        self, store_id: str, low: datetime, high: datetime, limit: int
    ) -> list[InstoreRow]:
        sales = select(
            literal("sale").label("kind"),
            SaleRow.id.label("id"),
            SaleRow.number.label("number"),
            SaleRow.completed_at.label("at"),
            SaleRow.total.label("amount"),
            SaleRow.cashier_id.label("cashier_id"),
        ).where(*sale_scope(store_id, low, high))
        returns = select(
            literal("return").label("kind"),
            SaleReturnRow.id.label("id"),
            SaleReturnRow.number.label("number"),
            SaleReturnRow.created_at.label("at"),
            (-SaleReturnRow.total).label("amount"),
            SaleReturnRow.cashier_id.label("cashier_id"),
        ).where(*return_scope(store_id, low, high))
        both = union_all(sales, returns).subquery()
        rows = await self.session.execute(
            select(
                both.c.kind,
                both.c.id,
                both.c.number,
                both.c.at,
                both.c.amount,
                func.coalesce(UserRow.full_name, UserRow.username),
            )
            .outerjoin(UserRow, UserRow.id == both.c.cashier_id)
            .order_by(both.c.at.desc(), both.c.id.desc())
            .limit(limit)
        )
        return [InstoreRow(r[0], r[1], int(r[2]), r[3], int(r[4]), r[5]) for r in rows]
