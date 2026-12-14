from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.approvals import ApprovalOut, approval_out
from app.api.delivery_out import DeliveryOut, delivery_out
from app.api.deps import (
    Deliveries,
    OrderStatuses,
    Payments,
    Picking,
    YandexEstimates,
    require_roles,
)
from app.api.packing import SlipOut, slip_out
from app.api.payments_out import PaymentOut, payment_out
from app.core.accounts.entities import AccessClaims, Role
from app.core.delivery.couriers import NOTE_MAX, DeliveryService
from app.core.fulfilment.picking import PickingService
from app.core.notifications.service import Notification
from app.core.orders.machine import REASON_MAX, OrderEventKind, actors_for
from app.core.orders.payment_due import amount_due, overpaid, refund_due
from app.core.orders.placement import OrderStatus
from app.core.orders.status import (
    OrderActor,
    OrderDetail,
    OrderFilters,
    OrderStatusService,
    OrderSummary,
    PersonRef,
    tashkent_range,
)
from app.core.payments.service import PaymentService

router = APIRouter(prefix="/api/admin/orders", tags=["admin"])

ORDER_ROLES = frozenset({Role.OWNER, Role.ADMIN, Role.OPERATOR})
OrderClaims = Annotated[AccessClaims, require_roles(ORDER_ROLES)]
LIST_DEFAULT = 50
LIST_MAX = 100


class CustomerOut(BaseModel):
    id: str
    name: str | None
    phone: str | None


class OrderRowOut(BaseModel):
    id: str
    number: int
    placed_at: datetime
    status: str
    customer: CustomerOut
    total: int
    payment_method: str
    payment_status: str
    item_count: int
    source: str


class OrderListOut(BaseModel):
    items: list[OrderRowOut]
    next_cursor: str | None
    counts_by_status: dict[str, int]


class ItemOut(BaseModel):
    id: str
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    requested_qty: str
    picked_qty: str | None
    returned_qty: str
    unit_price: int
    line_total: int
    status: str
    weight_approval: str | None
    substitute_for: str | None
    request: ApprovalOut | None


class AddressOut(BaseModel):
    lat: str | None
    lng: str | None
    landmark: str | None
    street: str | None
    house: str | None
    phone: str | None
    label: str | None


class ActorOut(BaseModel):
    id: str
    name: str | None
    roles: list[str]


class NotificationOut(BaseModel):
    status: str
    reason: str | None
    sent_at: datetime | None


class EventOut(BaseModel):
    id: str
    at: datetime
    from_: str | None = Field(serialization_alias="from")
    to: str
    event: str
    actor: ActorOut | None
    note: str | None
    notification: NotificationOut | None = None


class OrderDetailOut(BaseModel):
    id: str
    number: int
    status: str
    placed_at: datetime
    source: str
    customer: CustomerOut
    substitution_policy: str
    payment_method: str
    payment_status: str
    amount_paid: int
    amount_due: int
    overpaid: int
    refund_due: int
    cancelled_at: datetime | None
    cancel_reason: str | None
    address: AddressOut
    delivery_zone_id: str | None
    delivery_zone_name: str | None
    subtotal: int
    delivery_fee: int
    total: int
    note: str | None
    items: list[ItemOut]
    original_subtotal: int | None
    events: list[EventOut]
    allowed_events: list[str]
    packing: SlipOut | None = None
    delivery: DeliveryOut | None = None
    payments: list[PaymentOut] = Field(default_factory=list)


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: OrderEventKind
    reason: Annotated[str, Field(max_length=REASON_MAX)] | None = None


class ApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    note: Annotated[str, Field(max_length=REASON_MAX)] | None = None


class OverrideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to_status: OrderStatus
    reason: Annotated[str, Field(max_length=REASON_MAX)]


def notification_out(notification: Notification | None) -> NotificationOut | None:
    if notification is None:
        return None
    return NotificationOut(
        status=notification.status.value,
        reason=notification.error,
        sent_at=notification.sent_at,
    )


def customer_out(person: PersonRef) -> CustomerOut:
    return CustomerOut(id=person.id, name=person.name, phone=person.phone)


def row_out(summary: OrderSummary) -> OrderRowOut:
    o = summary.order
    return OrderRowOut(
        id=o.id,
        number=o.number,
        placed_at=o.placed_at,
        status=o.status,
        customer=customer_out(summary.customer),
        total=o.total,
        payment_method=o.payment_method,
        payment_status=o.payment_status,
        item_count=summary.item_count,
        source=o.source,
    )


def detail_out(detail: OrderDetail, packing: SlipOut | None = None) -> OrderDetailOut:
    o = detail.order
    a = o.address
    return OrderDetailOut(
        id=o.id,
        number=o.number,
        status=o.status,
        placed_at=o.placed_at,
        source=o.source,
        customer=customer_out(detail.customer),
        substitution_policy=o.substitution_policy,
        payment_method=o.payment_method,
        payment_status=o.payment_status,
        amount_paid=o.amount_paid,
        amount_due=amount_due(o.total, o.amount_paid, o.status),
        overpaid=overpaid(o.total, o.amount_paid),
        refund_due=refund_due(o.status, o.amount_paid),
        cancelled_at=o.cancelled_at,
        cancel_reason=o.cancel_reason,
        address=AddressOut(
            lat=a.get("lat"),
            lng=a.get("lng"),
            landmark=a.get("landmark"),
            street=a.get("street"),
            house=a.get("house"),
            phone=a.get("phone"),
            label=a.get("label"),
        ),
        delivery_zone_id=o.delivery_zone_id,
        delivery_zone_name=o.delivery_zone_name,
        subtotal=o.subtotal,
        delivery_fee=o.delivery_fee,
        total=o.total,
        original_subtotal=o.original_subtotal,
        note=o.note,
        items=[
            ItemOut(
                id=i.id,
                product_id=i.product_id,
                name_uz=i.name_uz,
                name_ru=i.name_ru,
                unit=i.unit,
                requested_qty=str(i.requested_qty),
                picked_qty=None if i.picked_qty is None else str(i.picked_qty),
                returned_qty=str(i.returned_qty),
                unit_price=i.unit_price,
                line_total=i.line_total,
                status=i.status,
                weight_approval=i.weight_approval,
                substitute_for=i.substitute_for,
                request=approval_out(i.request),
            )
            for i in o.items
        ],
        events=[
            EventOut(
                id=e.id,
                at=e.at,
                from_=e.from_status,
                to=e.to_status,
                event=e.event,
                actor=None
                if e.actor is None
                else ActorOut(id=e.actor.id, name=e.actor.name, roles=list(e.actor.roles)),
                note=e.note,
                notification=notification_out(detail.notifications.get(e.id)),
            )
            for e in detail.timeline
        ],
        allowed_events=detail.allowed_events,
        packing=packing,
    )


def actor_of(claims: AccessClaims) -> OrderActor:
    return OrderActor(claims.store_id, claims.user_id, actors_for(claims.roles))


@router.get("", response_model=OrderListOut, response_model_by_alias=True)
async def list_orders(
    claims: OrderClaims,
    service: OrderStatuses,
    status: Annotated[list[OrderStatus] | None, Query(max_length=8)] = None,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    q: Annotated[str | None, Query(max_length=64)] = None,
    source: Annotated[str | None, Query(max_length=32)] = None,
    payment_method: Annotated[str | None, Query(max_length=32)] = None,
    payment_status: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=LIST_MAX)] = LIST_DEFAULT,
    cursor: UUID | None = None,
) -> OrderListOut:
    low, high = tashkent_range(from_, to)
    filters = OrderFilters(
        tuple(dict.fromkeys(status or [])),
        low,
        high,
        q,
        source,
        payment_method,
        payment_status,
    )
    page = await service.list(
        claims.store_id, filters, limit, str(cursor) if cursor is not None else None
    )
    return OrderListOut(
        items=[row_out(s) for s in page.items],
        next_cursor=page.next_cursor,
        counts_by_status={s.value: page.counts_by_status.get(s.value, 0) for s in OrderStatus},
    )


async def full_detail(
    order_id: str,
    actor: OrderActor,
    service: OrderStatusService,
    picking: PickingService,
    deliveries: DeliveryService,
    payments: PaymentService,
) -> OrderDetailOut:
    packing = await picking.packing(order_id, actor)
    out = detail_out(await service.detail(order_id, actor), slip_out(packing) if packing else None)
    delivery = await deliveries.for_order(order_id, actor)
    out.delivery = delivery_out(delivery) if delivery else None
    out.payments = [payment_out(p) for p in await payments.for_order(order_id, actor)]
    return out


class AssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    courier_id: UUID


@router.post("/{order_id}/delivery", response_model=OrderDetailOut, response_model_by_alias=True)
async def assign_courier(
    order_id: UUID,
    body: AssignIn,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    actor = actor_of(claims)
    await deliveries.assign(str(order_id), str(body.courier_id), actor)
    return await full_detail(str(order_id), actor, service, picking, deliveries, payments)


class OutsideAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    phone: str = Field(max_length=40)


@router.post(
    "/{order_id}/delivery/outside", response_model=OrderDetailOut, response_model_by_alias=True
)
async def assign_outside_courier(
    order_id: UUID,
    body: OutsideAssignIn,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    actor = actor_of(claims)
    await deliveries.assign_outside(str(order_id), body.name, body.phone, actor)
    return await full_detail(str(order_id), actor, service, picking, deliveries, payments)


class YandexAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tracking_url: str | None = Field(default=None, min_length=1, max_length=500)
    external_id: str | None = Field(default=None, max_length=100)
    fee: int | None = Field(default=None, ge=0, le=2**53 - 1, strict=True)


@router.post(
    "/{order_id}/delivery/yandex", response_model=OrderDetailOut, response_model_by_alias=True
)
async def assign_yandex(
    order_id: UUID,
    body: YandexAssignIn,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    actor = actor_of(claims)
    await deliveries.assign_yandex(
        str(order_id), body.tracking_url, body.external_id, body.fee, actor
    )
    return await full_detail(str(order_id), actor, service, picking, deliveries, payments)


class YandexEstimateOut(BaseModel):
    price: int
    eta_minutes: int | None
    distance_meters: int | None


@router.post("/{order_id}/delivery/yandex/estimate", response_model=YandexEstimateOut)
async def estimate_yandex(
    order_id: UUID, claims: OrderClaims, estimator: YandexEstimates
) -> YandexEstimateOut:
    estimate = await estimator.estimate(str(order_id), actor_of(claims))
    return YandexEstimateOut(
        price=estimate.price,
        eta_minutes=estimate.eta_minutes,
        distance_meters=estimate.distance_meters,
    )


class YandexFailIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, Field(max_length=32)]
    note: Annotated[str, Field(max_length=NOTE_MAX)] | None = None


@router.post(
    "/{order_id}/delivery/yandex/picked-up",
    response_model=OrderDetailOut,
    response_model_by_alias=True,
)
async def yandex_picked_up(
    order_id: UUID,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    actor = actor_of(claims)
    await deliveries.yandex_picked_up(str(order_id), actor)
    return await full_detail(str(order_id), actor, service, picking, deliveries, payments)


@router.post(
    "/{order_id}/delivery/yandex/delivered",
    response_model=OrderDetailOut,
    response_model_by_alias=True,
)
async def yandex_delivered(
    order_id: UUID,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    actor = actor_of(claims)
    await deliveries.yandex_delivered(str(order_id), actor)
    return await full_detail(str(order_id), actor, service, picking, deliveries, payments)


@router.post(
    "/{order_id}/delivery/yandex/failed",
    response_model=OrderDetailOut,
    response_model_by_alias=True,
)
async def yandex_failed(
    order_id: UUID,
    body: YandexFailIn,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    actor = actor_of(claims)
    await deliveries.yandex_failed(str(order_id), body.reason, body.note, actor)
    return await full_detail(str(order_id), actor, service, picking, deliveries, payments)


@router.get("/{order_id}", response_model=OrderDetailOut, response_model_by_alias=True)
async def get_order(
    order_id: UUID,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    return await full_detail(
        str(order_id), actor_of(claims), service, picking, deliveries, payments
    )


@router.post("/{order_id}/events", response_model=OrderDetailOut, response_model_by_alias=True)
async def post_event(
    order_id: UUID,
    body: EventIn,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    actor = actor_of(claims)
    await service.transition(str(order_id), body.event, actor, body.reason)
    return await full_detail(str(order_id), actor, service, picking, deliveries, payments)


@router.post("/{order_id}/override", response_model=OrderDetailOut, response_model_by_alias=True)
async def override_status(
    order_id: UUID,
    body: OverrideIn,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    actor = actor_of(claims)
    await service.override(str(order_id), body.to_status, body.reason, actor)
    return await full_detail(str(order_id), actor, service, picking, deliveries, payments)


@router.post(
    "/{order_id}/approvals/{request_id}",
    response_model=OrderDetailOut,
    response_model_by_alias=True,
)
async def answer_approval(
    order_id: UUID,
    request_id: UUID,
    body: ApprovalIn,
    claims: OrderClaims,
    service: OrderStatuses,
    picking: Picking,
    deliveries: Deliveries,
    payments: Payments,
) -> OrderDetailOut:
    actor = actor_of(claims)
    await picking.answer(
        str(order_id), str(request_id), body.decision == "approve", actor, body.note
    )
    return await full_detail(str(order_id), actor, service, picking, deliveries, payments)
