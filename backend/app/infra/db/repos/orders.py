from collections import defaultdict
from typing import Any

from sqlalchemy import func, select, text

from app.core.orders.placement import FIRST_NUMBER, Order, OrderEvent, OrderItem, OrderRepo
from app.infra.db.models import OrderEventRow, OrderItemRow, OrderRow


def to_item(row: OrderItemRow) -> OrderItem:
    return OrderItem(
        id=row.id,
        store_id=row.store_id,
        order_id=row.order_id,
        product_id=row.product_id,
        name_uz=row.name_uz,
        name_ru=row.name_ru,
        unit=row.unit,
        step=row.step,
        is_weighed=row.is_weighed,
        requested_qty=row.requested_qty,
        unit_price=row.unit_price,
        line_total=row.line_total,
        sort=row.sort,
        status=row.status,
        picked_qty=row.picked_qty,
    )


def to_order(row: OrderRow, items: list[OrderItem]) -> Order:
    return Order(
        id=row.id,
        store_id=row.store_id,
        number=row.number,
        customer_id=row.customer_id,
        status=row.status,
        source=row.source,
        substitution_policy=row.substitution_policy,
        payment_method=row.payment_method,
        payment_status=row.payment_status,
        address=dict(row.address),
        delivery_zone_id=row.delivery_zone_id,
        delivery_zone_name=row.delivery_zone_name,
        subtotal=row.subtotal,
        delivery_fee=row.delivery_fee,
        total=row.total,
        note=row.note,
        client_id=row.client_id,
        placed_at=row.placed_at,
        items=items,
    )


class SqlOrderRepo(OrderRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def lock_placement(self, store_id: str) -> None:
        # AI-CONTEXT: serialises same client_id retries and numbering; never FOR UPDATE stores.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"order_place:{store_id}"},
        )

    async def with_items(self, rows: list[OrderRow]) -> list[Order]:
        if not rows:
            return []
        found = await self.session.scalars(
            select(OrderItemRow)
            .where(OrderItemRow.order_id.in_([r.id for r in rows]))
            .order_by(OrderItemRow.sort)
        )
        grouped: dict[str, list[OrderItem]] = defaultdict(list)
        for item in found:
            grouped[item.order_id].append(to_item(item))
        return [to_order(r, grouped[r.id]) for r in rows]

    async def by_client_id(self, store_id: str, client_id: str) -> Order | None:
        row = await self.session.scalar(
            select(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.client_id == client_id)
            .execution_options(populate_existing=True)
        )
        return (await self.with_items([row]))[0] if row else None

    async def next_number(self, store_id: str) -> int:
        current = await self.session.scalar(
            select(func.max(OrderRow.number)).where(OrderRow.store_id == store_id)
        )
        return FIRST_NUMBER if current is None else int(current) + 1

    async def add(self, order: Order, event: OrderEvent) -> None:
        self.session.add(
            OrderRow(
                id=order.id,
                store_id=order.store_id,
                number=order.number,
                customer_id=order.customer_id,
                status=order.status,
                source=order.source,
                substitution_policy=order.substitution_policy,
                payment_method=order.payment_method,
                payment_status=order.payment_status,
                address=order.address,
                delivery_zone_id=order.delivery_zone_id,
                delivery_zone_name=order.delivery_zone_name,
                subtotal=order.subtotal,
                delivery_fee=order.delivery_fee,
                total=order.total,
                note=order.note,
                client_id=order.client_id,
                placed_at=order.placed_at,
            )
        )
        await self.session.flush()
        self.session.add_all(
            [
                OrderItemRow(
                    id=i.id,
                    store_id=i.store_id,
                    order_id=i.order_id,
                    product_id=i.product_id,
                    name_uz=i.name_uz,
                    name_ru=i.name_ru,
                    unit=i.unit,
                    step=i.step,
                    is_weighed=i.is_weighed,
                    requested_qty=i.requested_qty,
                    picked_qty=i.picked_qty,
                    unit_price=i.unit_price,
                    line_total=i.line_total,
                    status=i.status,
                    sort=i.sort,
                )
                for i in order.items
            ]
        )
        self.session.add(
            OrderEventRow(
                id=event.id,
                store_id=event.store_id,
                order_id=event.order_id,
                from_status=event.from_status,
                to_status=event.to_status,
                event=event.event,
                actor_id=event.actor_id,
                created_at=event.created_at,
            )
        )
        await self.session.flush()

    async def get_for_customer(
        self, store_id: str, customer_id: str, order_id: str
    ) -> Order | None:
        row = await self.session.scalar(
            select(OrderRow).where(
                OrderRow.store_id == store_id,
                OrderRow.customer_id == customer_id,
                OrderRow.id == order_id,
            )
        )
        return (await self.with_items([row]))[0] if row else None

    async def list_for_customer(
        self, store_id: str, customer_id: str, limit: int, before: str | None
    ) -> list[Order]:
        query = select(OrderRow).where(
            OrderRow.store_id == store_id, OrderRow.customer_id == customer_id
        )
        if before is not None:
            query = query.where(OrderRow.id < before)
        rows = await self.session.scalars(query.order_by(OrderRow.id.desc()).limit(limit))
        return await self.with_items(list(rows))
