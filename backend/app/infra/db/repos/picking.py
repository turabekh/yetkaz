from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.core.delivery.couriers import ACTIVE, OUTSIDE, OWN
from app.core.fulfilment.errors import PickingActionConflict, PickingBagCountInvalid
from app.core.fulfilment.picking import (
    PENDING,
    Outgoing,
    OutgoingDelivery,
    OutgoingEntry,
    PickAction,
    PickingRepo,
    PickLine,
    QueueEntry,
    SubstituteProduct,
    first_name,
)
from app.core.orders.placement import ApprovalRequest, OrderItem, OrderStatus
from app.core.orders.status import PersonRef
from app.infra.db.models import (
    DeliveryRow,
    OrderEventRow,
    OrderItemRow,
    OrderRow,
    PickActionRow,
    ProductBarcodeRow,
    ProductRow,
    SubstitutionRequestRow,
    UserRow,
)
from app.infra.db.repos.orders import pending_requests, person_ref, to_item, to_request

OUTGOING_LIMIT = 200


def outgoing_delivery(
    delivery: DeliveryRow | None, name: str | None, username: str | None, phone: str | None
) -> OutgoingDelivery | None:
    if delivery is None:
        return None
    courier_name, courier_phone = None, None
    if delivery.provider == OWN:
        courier_name, courier_phone = name or username, phone
    elif delivery.provider == OUTSIDE:
        courier_name, courier_phone = delivery.courier_name, delivery.courier_phone
    return OutgoingDelivery(
        delivery.provider, delivery.status, delivery.courier_id, courier_name, courier_phone
    )


class SqlPickingRepo(PickingRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def outgoing(self, store_id: str) -> Outgoing:
        packed = OrderRow.status == OrderStatus.PACKED.value
        failed = OrderRow.status == OrderStatus.DELIVERY_FAILED.value
        out = OrderRow.status == OrderStatus.OUT_FOR_DELIVERY.value
        sent = DeliveryRow.id.is_not(None)
        to_send = await self.outgoing_entries(store_id, (packed & ~sent) | failed)
        last = await self.last_deliveries(
            store_id,
            [e.id for e in to_send if e.status == OrderStatus.DELIVERY_FAILED.value],
        )
        return Outgoing(
            [replace(entry, delivery=last.get(entry.id)) for entry in to_send],
            await self.outgoing_entries(store_id, (packed & sent) | out),
        )

    async def outgoing_entries(self, store_id: str, condition: Any) -> list[OutgoingEntry]:
        customer = UserRow.__table__.alias("customer")
        courier = UserRow.__table__.alias("courier")
        entered = (
            select(func.max(OrderEventRow.created_at))
            .where(
                OrderEventRow.store_id == store_id,
                OrderEventRow.order_id == OrderRow.id,
                OrderEventRow.to_status == OrderRow.status,
            )
            .correlate(OrderRow)
            .scalar_subquery()
        )
        since = func.coalesce(
            case((OrderRow.status == OrderStatus.PACKED.value, OrderRow.packed_at)),
            entered,
            OrderRow.placed_at,
        ).label("since")
        rows = await self.session.execute(
            select(
                OrderRow,
                since,
                customer.c.full_name,
                DeliveryRow,
                courier.c.full_name,
                courier.c.username,
                courier.c.phone,
            )
            .join(customer, customer.c.id == OrderRow.customer_id)
            .outerjoin(
                DeliveryRow,
                (DeliveryRow.order_id == OrderRow.id)
                & (DeliveryRow.store_id == store_id)
                & DeliveryRow.status.in_(sorted(ACTIVE)),
            )
            .outerjoin(
                courier, (courier.c.id == DeliveryRow.courier_id) & (courier.c.store_id == store_id)
            )
            .where(OrderRow.store_id == store_id, condition)
            .order_by(since, OrderRow.number)
            .limit(OUTGOING_LIMIT)
            .execution_options(populate_existing=True)
        )
        return [
            OutgoingEntry(
                order.id,
                order.number,
                order.status,
                first_name(customer_name),
                (order.address or {}).get("landmark"),
                order.total,
                order.payment_method,
                order.bag_count,
                entered_at,
                outgoing_delivery(delivery, c_name, c_username, c_phone),
            )
            for order, entered_at, customer_name, delivery, c_name, c_username, c_phone in rows
        ]

    async def last_deliveries(
        self, store_id: str, order_ids: list[str]
    ) -> dict[str, OutgoingDelivery | None]:
        if not order_ids:
            return {}
        rows = await self.session.execute(
            select(DeliveryRow, UserRow.full_name, UserRow.username, UserRow.phone)
            .outerjoin(
                UserRow, (UserRow.id == DeliveryRow.courier_id) & (UserRow.store_id == store_id)
            )
            .where(DeliveryRow.store_id == store_id, DeliveryRow.order_id.in_(order_ids))
            .order_by(DeliveryRow.assigned_at.desc(), DeliveryRow.id.desc())
            .execution_options(populate_existing=True)
        )
        found: dict[str, OutgoingDelivery | None] = {}
        for delivery, name, username, phone in rows:
            found.setdefault(delivery.order_id, outgoing_delivery(delivery, name, username, phone))
        return found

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
        in_picking = OrderRow.status.in_(
            [OrderStatus.PICKING.value, OrderStatus.AWAITING_CUSTOMER.value]
        )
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
        asks = await pending_requests(self.session, [order_id])
        return [
            PickLine(
                replace(to_item(row), request=asks.get(row.id)),
                shelf,
                tuple(codes.get(row.product_id, ())),
            )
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
        self,
        store_id: str,
        item_id: str,
        status: str,
        picked_qty: Decimal | None,
        line_total: int,
        weight_approval: str | None,
    ) -> None:
        await self.session.execute(
            update(OrderItemRow)
            .where(OrderItemRow.store_id == store_id, OrderItemRow.id == item_id)
            .values(
                status=status,
                picked_qty=picked_qty,
                line_total=line_total,
                weight_approval=weight_approval,
            )
            .execution_options(synchronize_session="fetch")
        )

    async def set_totals(
        self, store_id: str, order_id: str, subtotal: int, total: int, payment_status: str
    ) -> None:
        await self.session.execute(
            update(OrderRow)
            .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
            .values(subtotal=subtotal, total=total, payment_status=payment_status)
            .execution_options(synchronize_session="fetch")
        )

    async def add_request(self, request: ApprovalRequest) -> None:
        self.session.add(
            SubstitutionRequestRow(
                id=request.id,
                store_id=request.store_id,
                order_id=request.order_id,
                order_item_id=request.order_item_id,
                kind=request.kind,
                proposed_qty=request.proposed_qty,
                proposed_line_total=request.proposed_line_total,
                status=request.status,
                created_by=request.created_by,
                created_at=request.created_at,
                substitute_product_id=request.substitute_product_id,
                substitute_unit_price=request.substitute_unit_price,
                expires_at=request.expires_at,
            )
        )
        await self.session.flush()

    async def request(self, store_id: str, request_id: str) -> ApprovalRequest | None:
        row = await self.session.scalar(
            select(SubstitutionRequestRow)
            .where(
                SubstitutionRequestRow.store_id == store_id,
                SubstitutionRequestRow.id == request_id,
            )
            .execution_options(populate_existing=True)
        )
        return to_request(row) if row else None

    async def answer_request(
        self, store_id: str, request_id: str, status: str, by: str | None, at: datetime
    ) -> None:
        await self.session.execute(
            update(SubstitutionRequestRow)
            .where(
                SubstitutionRequestRow.store_id == store_id,
                SubstitutionRequestRow.id == request_id,
            )
            .values(status=status, answered_by=by, answered_at=at)
            .execution_options(synchronize_session="fetch")
        )

    async def pending_count(self, store_id: str, order_id: str) -> int:
        return int(
            await self.session.scalar(
                select(func.count()).where(
                    SubstitutionRequestRow.store_id == store_id,
                    SubstitutionRequestRow.order_id == order_id,
                    SubstitutionRequestRow.status == "pending",
                )
            )
            or 0
        )

    async def pending_substitutes(
        self, store_id: str, order_id: str, exclude: str | None = None
    ) -> set[str]:
        query = select(SubstitutionRequestRow.substitute_product_id).where(
            SubstitutionRequestRow.store_id == store_id,
            SubstitutionRequestRow.order_id == order_id,
            SubstitutionRequestRow.status == "pending",
            SubstitutionRequestRow.substitute_product_id.is_not(None),
        )
        if exclude is not None:
            query = query.where(SubstitutionRequestRow.id != exclude)
        return {str(value) for value in (await self.session.scalars(query)).all()}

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

    async def product(self, store_id: str, product_id: str) -> SubstituteProduct | None:
        row = await self.session.scalar(
            select(ProductRow).where(ProductRow.store_id == store_id, ProductRow.id == product_id)
        )
        if row is None:
            return None
        return SubstituteProduct(
            row.id,
            row.name_uz,
            row.name_ru,
            row.unit,
            row.step,
            row.is_weighed,
            row.price,
            row.active,
        )

    async def add_item(self, item: OrderItem, substitute_for: str) -> None:
        self.session.add(
            OrderItemRow(
                id=item.id,
                store_id=item.store_id,
                order_id=item.order_id,
                product_id=item.product_id,
                name_uz=item.name_uz,
                name_ru=item.name_ru,
                unit=item.unit,
                step=item.step,
                is_weighed=item.is_weighed,
                requested_qty=item.requested_qty,
                picked_qty=item.picked_qty,
                unit_price=item.unit_price,
                line_total=item.line_total,
                status=item.status,
                substitute_for=substitute_for,
                weight_approval=item.weight_approval,
                sort=item.sort,
            )
        )
        await self.session.flush()

    async def set_packing(
        self, store_id: str, order_id: str, bag_count: int, at: datetime, by: str | None
    ) -> None:
        try:
            async with self.session.begin_nested():
                await self.session.execute(
                    update(OrderRow)
                    .where(OrderRow.store_id == store_id, OrderRow.id == order_id)
                    .values(bag_count=bag_count, packed_at=at, packed_by=by)
                    .execution_options(synchronize_session="fetch")
                )
        except IntegrityError as exc:
            raise PickingBagCountInvalid(fields={"bag_count": "range"}) from exc
