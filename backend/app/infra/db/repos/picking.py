from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.core.fulfilment.errors import PickingActionConflict
from app.core.fulfilment.picking import (
    PENDING,
    PickAction,
    PickingRepo,
    PickLine,
    QueueEntry,
    first_name,
)
from app.core.orders.placement import OrderStatus
from app.core.orders.status import PersonRef
from app.infra.db.models import (
    OrderItemRow,
    OrderRow,
    PickActionRow,
    ProductBarcodeRow,
    ProductRow,
    UserRow,
)
from app.infra.db.repos.orders import person_ref, to_item


class SqlPickingRepo(PickingRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def queue(self, store_id: str, picker_id: str | None) -> list[QueueEntry]:
        customer = UserRow.__table__.alias("customer")
        picker = UserRow.__table__.alias("picker")
        items = (
            select(
                OrderItemRow.order_id,
                func.count().label("total"),
                func.count().filter(OrderItemRow.status != PENDING).label("done"),
            )
            .where(OrderItemRow.store_id == store_id)
            .group_by(OrderItemRow.order_id)
            .subquery()
        )
        in_picking = OrderRow.status == OrderStatus.PICKING.value
        conditions = [
            OrderRow.status == OrderStatus.CONFIRMED.value,
            in_picking & OrderRow.picker_id.is_(None),
        ]
        if picker_id:
            conditions.append(in_picking & (OrderRow.picker_id == picker_id))
        rows = await self.session.execute(
            select(
                OrderRow,
                customer.c.full_name,
                picker.c.id,
                picker.c.full_name,
                picker.c.username,
                func.coalesce(items.c.total, 0),
                func.coalesce(items.c.done, 0),
            )
            .join(customer, customer.c.id == OrderRow.customer_id)
            .outerjoin(picker, picker.c.id == OrderRow.picker_id)
            .outerjoin(items, items.c.order_id == OrderRow.id)
            .where(OrderRow.store_id == store_id, or_(*conditions))
            .order_by(OrderRow.placed_at, OrderRow.number)
            .limit(200)
        )
        return [
            QueueEntry(
                order.id,
                order.number,
                order.placed_at,
                first_name(customer_name),
                int(total),
                int(done),
                order.status,
                PersonRef(p_id, p_name or p_username, None) if p_id else None,
            )
            for order, customer_name, p_id, p_name, p_username, total, done in rows
        ]

    async def picker_of(self, store_id: str, order_id: str) -> str | None:
        return await self.session.scalar(
            select(OrderRow.picker_id)
            .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
            .execution_options(populate_existing=True)
        )

    async def set_picker(self, store_id, order_id, picker_id, started_at) -> None:
        await self.session.execute(
            update(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
            .values(picker_id=picker_id, picking_started_at=started_at)
            .execution_options(synchronize_session="fetch")
        )

    async def person(self, store_id: str, user_id: str) -> PersonRef | None:
        user = await self.session.scalar(
            select(UserRow).where(UserRow.store_id == store_id, UserRow.id == user_id)
        )
        return person_ref(user)

    async def lines(self, store_id: str, order_id: str) -> list[PickLine]:
        rows = (
            await self.session.execute(
                select(OrderItemRow, ProductRow.shelf_location)
                .join(ProductRow, ProductRow.id == OrderItemRow.product_id)
                .where(OrderItemRow.store_id == store_id, OrderItemRow.order_id == order_id)
                .order_by(OrderItemRow.sort)
                .execution_options(populate_existing=True)
            )
        ).all()
        codes: dict[str, list[str]] = {}
        if rows:
            found = await self.session.execute(
                select(ProductBarcodeRow.product_id, ProductBarcodeRow.code)
                .where(
                    ProductBarcodeRow.store_id == store_id,
                    ProductBarcodeRow.product_id.in_({row.product_id for row, _ in rows}),
                )
                .order_by(ProductBarcodeRow.code)
            )
            for product_id, code in found:
                codes.setdefault(product_id, []).append(code)
        return [
            PickLine(to_item(row), shelf, tuple(codes.get(row.product_id, ())))
            for row, shelf in rows
        ]

    async def action(self, store_id: str, client_action_id: str) -> PickAction | None:
        row = await self.session.scalar(
            select(PickActionRow).where(
                PickActionRow.store_id == store_id,
                PickActionRow.client_action_id == client_action_id,
            )
        )
        if row is None:
            return None
        return PickAction(
            row.id,
            row.store_id,
            row.order_id,
            row.order_item_id,
            row.picker_id,
            row.client_action_id,
            row.kind,
            row.qty,
            row.created_at,
        )

    async def add_action(self, action: PickAction) -> None:
        try:
            async with self.session.begin_nested():
                self.session.add(
                    PickActionRow(
                        id=action.id,
                        store_id=action.store_id,
                        order_id=action.order_id,
                        order_item_id=action.order_item_id,
                        picker_id=action.picker_id,
                        client_action_id=action.client_action_id,
                        kind=action.kind,
                        qty=action.qty,
                        created_at=action.created_at,
                    )
                )
        except IntegrityError as exc:
            raise PickingActionConflict() from exc

    async def set_item(
        self, store_id: str, item_id: str, status: str, picked_qty: Decimal | None
    ) -> None:
        await self.session.execute(
            update(OrderItemRow)
            .where(OrderItemRow.store_id == store_id, OrderItemRow.id == item_id)
            .values(status=status, picked_qty=picked_qty)
            .execution_options(synchronize_session="fetch")
        )

    async def pending_item_by_barcode(self, store_id: str, order_id: str, code: str) -> str | None:
        return await self.session.scalar(
            select(OrderItemRow.id)
            .join(
                ProductBarcodeRow,
                (ProductBarcodeRow.product_id == OrderItemRow.product_id)
                & (ProductBarcodeRow.store_id == store_id),
            )
            .where(
                OrderItemRow.store_id == store_id,
                OrderItemRow.order_id == order_id,
                OrderItemRow.status == PENDING,
                ProductBarcodeRow.code == code,
            )
            .order_by(OrderItemRow.sort)
            .limit(1)
        )
