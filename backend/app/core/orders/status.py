from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Protocol

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.entities import MovementDraft, MovementType
from app.core.inventory.service import InventoryService
from app.core.jobs.registry import ORDER_NOTIFY, SUBSTITUTION_NOTIFY
from app.core.jobs.service import JobsService
from app.core.notifications.service import Notification
from app.core.orders.errors import (
    OrderCannotCancel,
    OrderIllegalTransition,
    OrderNotFound,
    OrderReasonInvalid,
    OrderTransitionForbidden,
)
from app.core.orders.machine import (
    OVERRIDE_ACTORS,
    OVERRIDE_EVENT,
    Actor,
    OrderEventKind,
    allowed_events,
    apply,
    clean_reason,
    valid_reason,
)
from app.core.orders.placement import ORDER_REF, Order, OrderEvent, OrderItem, OrderStatus
from app.core.timezone import STORE_TIME_ZONE

AUDITED = frozenset({Actor.OPERATOR, Actor.ADMIN})
CUSTOMER_ONLY = frozenset({Actor.CUSTOMER})
AWAITING = OrderStatus.AWAITING_CUSTOMER.value
DELIVERY_OPEN = frozenset({OrderStatus.PACKED, OrderStatus.OUT_FOR_DELIVERY})
RETURN_REF = "order_item_return"
PICKED_LINE = "picked"
CUSTOMER_REASON_MAX = 300
UNPACKED_STATUSES = frozenset(
    {OrderStatus.CONFIRMED.value, OrderStatus.PICKING.value, OrderStatus.AWAITING_CUSTOMER.value}
)


@dataclass(frozen=True)
class OrderActor:
    store_id: str
    user_id: str | None
    actors: frozenset[Actor]


@dataclass(frozen=True)
class PersonRef:
    id: str
    name: str | None
    phone: str | None = None
    roles: tuple[str, ...] = ()
    locale: str | None = None


@dataclass(frozen=True)
class TimelineEntry:
    id: str
    at: datetime
    from_status: str | None
    to_status: str
    event: str
    actor: PersonRef | None
    note: str | None


@dataclass(frozen=True)
class OrderSummary:
    order: Order
    customer: PersonRef
    item_count: int


@dataclass(frozen=True)
class OrderDetail:
    order: Order
    customer: PersonRef
    timeline: list[TimelineEntry]
    allowed_events: list[str]
    notifications: dict[str, Notification] = field(default_factory=dict)


@dataclass(frozen=True)
class OrderFilters:
    statuses: tuple[str, ...] = ()
    placed_from: datetime | None = None
    placed_to: datetime | None = None
    q: str | None = None
    source: str | None = None
    payment_method: str | None = None
    payment_status: str | None = None


@dataclass(frozen=True)
class OrderPage:
    items: list[OrderSummary]
    next_cursor: str | None
    counts_by_status: dict[str, int] = field(default_factory=dict)


class OrderAdminRepo(Protocol):
    async def lock(self, store_id: str, order_id: str) -> Order | None: ...

    async def set_status(self, store_id: str, order_id: str, status: str) -> None: ...

    async def add_event(self, event: OrderEvent) -> None: ...

    async def expire_requests(self, store_id: str, order_id: str, at: datetime) -> list[str]: ...

    async def mark_returned(self, store_id: str, item_id: str, qty: Decimal) -> None: ...

    async def set_cancelled(
        self, store_id: str, order_id: str, at: datetime, by: str | None, reason: str | None
    ) -> None: ...

    async def get(self, store_id: str, order_id: str) -> Order | None: ...

    async def person(self, store_id: str, user_id: str) -> PersonRef | None: ...

    async def timeline(self, store_id: str, order_id: str) -> list[TimelineEntry]: ...

    async def search(
        self, store_id: str, filters: OrderFilters, limit: int, before: str | None
    ) -> list[OrderSummary]: ...

    async def counts(self, store_id: str, filters: OrderFilters) -> dict[str, int]: ...


class DeliveryCloser(Protocol):
    async def close_active(self, store_id: str, order_id: str) -> None: ...


class NotificationLog(Protocol):
    async def for_order(self, store_id: str, order_id: str) -> list[Notification]: ...


def tashkent_range(start: date | None, end: date | None) -> tuple[datetime | None, datetime | None]:
    low = datetime.combine(start, time.min, STORE_TIME_ZONE) if start else None
    high = datetime.combine(end + timedelta(days=1), time.min, STORE_TIME_ZONE) if end else None
    return low, high


def closes_delivery(target: OrderStatus, event: str) -> bool:
    return target is OrderStatus.CANCELLED or (
        event == OVERRIDE_EVENT and target not in DELIVERY_OPEN
    )


def unreturned(item: OrderItem) -> Decimal:
    if item.status != PICKED_LINE or item.picked_qty is None:
        return Decimal("0.000")
    return max(Decimal("0.000"), item.picked_qty - item.returned_qty)


def owns(order: Order, actor: OrderActor) -> bool:
    return actor.actors != CUSTOMER_ONLY or order.customer_id == actor.user_id


@dataclass
class OrderStatusService:
    orders: OrderAdminRepo
    inventory: InventoryService
    jobs: JobsService
    audit: AuditService
    clock: Clock
    notifications: NotificationLog | None = None
    deliveries: DeliveryCloser | None = None

    async def transition(
        self, order_id: str, event: str, actor: OrderActor, reason: str | None = None
    ) -> Order:
        order = await self.orders.lock(actor.store_id, order_id)
        if order is None or not owns(order, actor):
            raise OrderNotFound()
        source = order.status
        target = apply(source, event, actor.actors, reason)
        await self.move(order, target, event, actor, clean_reason(reason))
        if actor.actors & AUDITED:
            await self.audit.record(
                "order.transition",
                "order",
                order.id,
                {"status": source},
                {"status": target.value, "event": event, "reason": clean_reason(reason)},
                store_id=actor.store_id,
            )
        return order

    async def override(
        self, order_id: str, target: OrderStatus, reason: str, actor: OrderActor
    ) -> Order:
        if not actor.actors & OVERRIDE_ACTORS:
            raise OrderTransitionForbidden(fields={"event": OVERRIDE_EVENT})
        note = valid_reason(reason)
        order = await self.orders.lock(actor.store_id, order_id)
        if order is None:
            raise OrderNotFound()
        source = order.status
        # AI-CONTEXT: cancel released the reservations; reviving would leave stock unprotected.
        if source == target.value or source == OrderStatus.CANCELLED.value:
            raise OrderIllegalTransition(fields={"from": source, "event": OVERRIDE_EVENT})
        await self.move(order, target, OVERRIDE_EVENT, actor, note)
        await self.audit.record(
            "order.override",
            "order",
            order.id,
            {"status": source},
            {"from": source, "to": target.value, "reason": note},
            store_id=actor.store_id,
        )
        return order

    async def move(
        self,
        order: Order,
        target: OrderStatus,
        event: str,
        actor: OrderActor,
        note: str | None,
    ) -> None:
        source = order.status
        await self.orders.set_status(order.store_id, order.id, target.value)
        record = OrderEvent(
            new_id(),
            order.store_id,
            order.id,
            source,
            target.value,
            event,
            actor.user_id,
            self.clock.now(),
            note,
        )
        await self.orders.add_event(record)
        order.status = target.value
        if source == AWAITING and target is not OrderStatus.AWAITING_CUSTOMER:
            expired = await self.orders.expire_requests(order.store_id, order.id, record.created_at)
            for request_id in expired:
                await self.jobs.enqueue(
                    SUBSTITUTION_NOTIFY,
                    {"request_id": request_id},
                    order.store_id,
                    dedupe_key=f"{SUBSTITUTION_NOTIFY}:{request_id}:closed",
                )
        if target is OrderStatus.CANCELLED:
            await self.inventory.release(order.store_id, ORDER_REF, order.id)
            if source != OrderStatus.DELIVERED.value:
                await self.return_picked(order, actor)
            reason = note if event == OrderEventKind.CANCEL.value else None
            await self.orders.set_cancelled(
                order.store_id, order.id, record.created_at, actor.user_id, reason
            )
        if self.deliveries is not None and closes_delivery(target, event):
            await self.deliveries.close_active(order.store_id, order.id)
        await self.jobs.enqueue(
            ORDER_NOTIFY, {"order_id": order.id, "event_id": record.id}, order.store_id
        )

    async def return_picked(self, order: Order, actor: OrderActor) -> None:
        lines = [(item, unreturned(item)) for item in order.items]
        lines = [(item, qty) for item, qty in lines if qty > 0]
        if not lines:
            return
        # AI-CONTEXT: unit_cost None like sale_online; margin reports net returns vs sales by ref.
        await self.inventory.post(
            order.store_id,
            [
                MovementDraft(item.product_id, qty, MovementType.RETURN, RETURN_REF, item.id)
                for item, qty in lines
            ],
            actor.user_id,
        )
        for item, qty in lines:
            item.returned_qty += qty
            await self.orders.mark_returned(order.store_id, item.id, item.returned_qty)

    async def customer_cancel(
        self, order_id: str, actor: OrderActor, reason: str | None = None
    ) -> Order:
        if actor.actors != CUSTOMER_ONLY:
            raise OrderTransitionForbidden(fields={"event": OrderEventKind.CANCEL.value})
        note = clean_reason(reason)
        if note is not None and len(note) > CUSTOMER_REASON_MAX:
            raise OrderReasonInvalid(fields={"reason": "too_long"})
        order = await self.orders.lock(actor.store_id, order_id)
        if order is None or not owns(order, actor):
            raise OrderNotFound()
        if order.status != OrderStatus.CONFIRMED.value:
            raise OrderCannotCancel(fields={"status": order.status})
        await self.move(order, OrderStatus.CANCELLED, OrderEventKind.CANCEL.value, actor, note)
        return order

    async def detail(self, order_id: str, actor: OrderActor) -> OrderDetail:
        order = await self.orders.get(actor.store_id, order_id)
        if order is None:
            raise OrderNotFound()
        customer = await self.orders.person(actor.store_id, order.customer_id)
        sent = (
            await self.notifications.for_order(actor.store_id, order_id)
            if self.notifications is not None
            else []
        )
        return OrderDetail(
            order,
            customer or PersonRef(order.customer_id, None),
            await self.orders.timeline(actor.store_id, order_id),
            allowed_events(order.status, actor.actors),
            {n.order_event_id: n for n in sent if n.order_event_id is not None},
        )

    async def list(
        self, store_id: str, filters: OrderFilters, limit: int, before: str | None
    ) -> OrderPage:
        rows = await self.orders.search(store_id, filters, limit + 1, before)
        more = len(rows) > limit
        rows = rows[:limit]
        return OrderPage(
            rows,
            rows[-1].order.id if more and rows else None,
            await self.orders.counts(store_id, filters),
        )
