from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.approvals import ApprovalOut, approval_out
from app.api.delivery_out import CourierListOut, courier_out, delivery_out
from app.api.deps import Deliveries, Picking, require_roles
from app.api.packing import SlipOut, slip_out
from app.core.accounts.entities import AccessClaims, Role
from app.core.delivery.couriers import SendState
from app.core.fulfilment.picking import (
    Outgoing,
    OutgoingEntry,
    PickLine,
    PickList,
    QueueEntry,
)
from app.core.orders.machine import actors_for
from app.core.orders.status import OrderActor, PersonRef

router = APIRouter(prefix="/api/staff/picking", tags=["staff"])

PICKING_ROLES = frozenset({Role.PICKER, Role.OPERATOR, Role.OWNER, Role.ADMIN})
PickerClaims = Annotated[AccessClaims, require_roles(PICKING_ROLES)]
CODE_MAX = 64
BAG_LIMIT = 2**53 - 1
WeightIn = Annotated[
    Decimal,
    Field(gt=0, le=Decimal("999999999.999"), max_digits=12, decimal_places=3, allow_inf_nan=False),
]


class ActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_action_id: UUID


class PickIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_action_id: UUID
    qty: WeightIn | None = None


class SubstituteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_action_id: UUID
    product_id: UUID
    qty: WeightIn


class PackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bag_count: Annotated[int, Field(strict=True, ge=-BAG_LIMIT, le=BAG_LIMIT)]


class ScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_action_id: UUID
    code: Annotated[str, Field(min_length=1, max_length=CODE_MAX)]


class SendCourierIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    courier_id: UUID


class SendOutsideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=200)
    phone: str = Field(max_length=40)


class SentDeliveryOut(BaseModel):
    provider: str
    status: str
    courier_id: str | None
    courier_name: str | None
    courier_phone: str | None
    link_url: str | None


class SentOut(BaseModel):
    order_status: str
    delivery: SentDeliveryOut | None


class ClosedOut(BaseModel):
    order_status: str


class PersonOut(BaseModel):
    id: str
    name: str | None


class QueueItemOut(BaseModel):
    id: str
    number: int
    placed_at: datetime
    customer_first_name: str | None
    item_count: int
    picked_count: int
    status: str
    picker: PersonOut | None


class QueueOut(BaseModel):
    items: list[QueueItemOut]


class OutgoingDeliveryOut(BaseModel):
    provider: str
    status: str
    courier_id: str | None
    courier_name: str | None
    courier_phone: str | None


class OutgoingItemOut(BaseModel):
    id: str
    number: int
    status: str
    customer_first_name: str | None
    landmark: str | None
    total: int
    payment_method: str
    bag_count: int | None
    since: datetime
    delivery: OutgoingDeliveryOut | None


class OutgoingOut(BaseModel):
    to_send: list[OutgoingItemOut]
    on_the_way: list[OutgoingItemOut]


class PickLineOut(BaseModel):
    id: str
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    step: str
    is_weighed: bool
    requested_qty: str
    picked_qty: str | None
    status: str
    shelf_location: str | None
    zone: str | None
    barcodes: list[str]
    unit_price: int
    line_total: int
    weight_approval: str | None
    request: ApprovalOut | None


class ProgressOut(BaseModel):
    done: int
    total: int


class PickListOut(BaseModel):
    id: str
    number: int
    status: str
    customer_first_name: str | None
    customer_phone: str | None
    landmark: str | None
    payment_method: str
    placed_at: datetime
    substitution_policy: str
    note: str | None
    picker: PersonOut | None
    progress: ProgressOut
    lines: list[PickLineOut]
    subtotal: int
    delivery_fee: int
    total: int
    original_subtotal: int | None
    overweight_pct: int


def actor_of(claims: AccessClaims) -> OrderActor:
    return OrderActor(claims.store_id, claims.user_id, actors_for(claims.roles))


def sent_out(state: SendState) -> SentOut:
    if state.view is None:
        return SentOut(order_status=state.order_status, delivery=None)
    shown = delivery_out(state.view)
    return SentOut(
        order_status=state.order_status,
        delivery=SentDeliveryOut(
            provider=shown.provider,
            status=shown.status,
            courier_id=shown.courier.id if shown.courier else None,
            courier_name=shown.courier_name,
            courier_phone=shown.courier_phone,
            link_url=shown.link_url,
        ),
    )


def person_out(person: PersonRef | None) -> PersonOut | None:
    return PersonOut(id=person.id, name=person.name) if person else None


def queue_item_out(entry: QueueEntry) -> QueueItemOut:
    return QueueItemOut(
        id=entry.id,
        number=entry.number,
        placed_at=entry.placed_at,
        customer_first_name=entry.customer_first_name,
        item_count=entry.item_count,
        picked_count=entry.picked_count,
        status=entry.status,
        picker=person_out(entry.picker),
    )


def outgoing_item_out(entry: OutgoingEntry) -> OutgoingItemOut:
    sent = entry.delivery
    return OutgoingItemOut(
        id=entry.id,
        number=entry.number,
        status=entry.status,
        customer_first_name=entry.customer_first_name,
        landmark=entry.landmark,
        total=entry.total,
        payment_method=entry.payment_method,
        bag_count=entry.bag_count,
        since=entry.since,
        delivery=OutgoingDeliveryOut(
            provider=sent.provider,
            status=sent.status,
            courier_id=sent.courier_id,
            courier_name=sent.courier_name,
            courier_phone=sent.courier_phone,
        )
        if sent
        else None,
    )


def outgoing_out(found: Outgoing) -> OutgoingOut:
    return OutgoingOut(
        to_send=[outgoing_item_out(e) for e in found.to_send],
        on_the_way=[outgoing_item_out(e) for e in found.on_the_way],
    )


def line_out(line: PickLine) -> PickLineOut:
    item = line.item
    return PickLineOut(
        id=item.id,
        product_id=item.product_id,
        name_uz=item.name_uz,
        name_ru=item.name_ru,
        unit=item.unit,
        step=str(item.step),
        is_weighed=item.is_weighed,
        requested_qty=str(item.requested_qty),
        picked_qty=str(item.picked_qty) if item.picked_qty is not None else None,
        status=item.status,
        shelf_location=line.shelf_location,
        zone=line.zone,
        barcodes=list(line.barcodes),
        unit_price=item.unit_price,
        line_total=item.line_total,
        weight_approval=item.weight_approval,
        request=approval_out(item.request),
    )


def pick_list_out(view: PickList) -> PickListOut:
    order = view.order
    return PickListOut(
        id=order.id,
        number=order.number,
        status=order.status,
        customer_first_name=view.customer_first_name,
        customer_phone=view.customer_phone,
        landmark=view.landmark,
        payment_method=order.payment_method,
        placed_at=order.placed_at,
        substitution_policy=order.substitution_policy,
        note=order.note,
        picker=person_out(view.picker),
        progress=ProgressOut(done=view.done, total=view.total),
        lines=[line_out(line) for line in view.lines],
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total=order.total,
        original_subtotal=order.original_subtotal,
        overweight_pct=view.overweight_pct,
    )


@router.get("/queue")
async def queue(claims: PickerClaims, service: Picking) -> QueueOut:
    entries = await service.queue(actor_of(claims))
    return QueueOut(items=[queue_item_out(e) for e in entries])


@router.get("/outgoing")
async def outgoing(claims: PickerClaims, service: Picking) -> OutgoingOut:
    return outgoing_out(await service.outgoing(actor_of(claims)))


@router.get("/couriers")
async def couriers(claims: PickerClaims, deliveries: Deliveries) -> CourierListOut:
    found = await deliveries.send_couriers(actor_of(claims))
    return CourierListOut(items=[courier_out(c) for c in found])


@router.get("/orders/{order_id}/delivery")
async def sent_delivery(order_id: UUID, claims: PickerClaims, deliveries: Deliveries) -> SentOut:
    return sent_out(await deliveries.sent(str(order_id), actor_of(claims)))


@router.post("/orders/{order_id}/send/courier")
async def send_to_courier(
    order_id: UUID, body: SendCourierIn, claims: PickerClaims, deliveries: Deliveries
) -> SentOut:
    return sent_out(await deliveries.send(str(order_id), str(body.courier_id), actor_of(claims)))


@router.post("/orders/{order_id}/send/outside")
async def send_to_outside(
    order_id: UUID, body: SendOutsideIn, claims: PickerClaims, deliveries: Deliveries
) -> SentOut:
    return sent_out(
        await deliveries.send_outside(str(order_id), body.name, body.phone, actor_of(claims))
    )


@router.get("/orders/{order_id}")
async def pick_list(order_id: UUID, claims: PickerClaims, service: Picking) -> PickListOut:
    return pick_list_out(await service.pick_list(str(order_id), actor_of(claims)))


@router.post("/orders/{order_id}/claim")
async def claim(order_id: UUID, claims: PickerClaims, service: Picking) -> PickListOut:
    return pick_list_out(await service.claim(str(order_id), actor_of(claims)))


@router.post("/orders/{order_id}/release", status_code=204)
async def release(order_id: UUID, claims: PickerClaims, service: Picking) -> Response:
    await service.release(str(order_id), actor_of(claims))
    return Response(status_code=204)


@router.post("/orders/{order_id}/items/{item_id}/pick")
async def pick(
    order_id: UUID, item_id: UUID, body: PickIn, claims: PickerClaims, service: Picking
) -> PickLineOut:
    line = await service.pick(
        str(order_id), str(item_id), str(body.client_action_id), actor_of(claims), body.qty
    )
    return line_out(line)


@router.post("/orders/{order_id}/items/{item_id}/unpick")
async def unpick(
    order_id: UUID, item_id: UUID, body: ActionIn, claims: PickerClaims, service: Picking
) -> PickLineOut:
    line = await service.unpick(
        str(order_id), str(item_id), str(body.client_action_id), actor_of(claims)
    )
    return line_out(line)


@router.post("/orders/{order_id}/scan")
async def scan(order_id: UUID, body: ScanIn, claims: PickerClaims, service: Picking) -> PickLineOut:
    line = await service.scan(
        str(order_id), body.code, str(body.client_action_id), actor_of(claims)
    )
    return line_out(line)


@router.post("/orders/{order_id}/items/{item_id}/out")
async def mark_out(
    order_id: UUID, item_id: UUID, body: ActionIn, claims: PickerClaims, service: Picking
) -> PickLineOut:
    line = await service.mark_out(
        str(order_id), str(item_id), str(body.client_action_id), actor_of(claims)
    )
    return line_out(line)


@router.post("/orders/{order_id}/items/{item_id}/substitute")
async def substitute(
    order_id: UUID, item_id: UUID, body: SubstituteIn, claims: PickerClaims, service: Picking
) -> PickLineOut:
    line = await service.propose_substitute(
        str(order_id),
        str(item_id),
        str(body.product_id),
        body.qty,
        str(body.client_action_id),
        actor_of(claims),
    )
    return line_out(line)


@router.post("/orders/{order_id}/pack")
async def pack(order_id: UUID, body: PackIn, claims: PickerClaims, service: Picking) -> SlipOut:
    return slip_out(await service.pack(str(order_id), body.bag_count, actor_of(claims)))


@router.post("/orders/{order_id}/close-empty")
async def close_empty(order_id: UUID, claims: PickerClaims, service: Picking) -> ClosedOut:
    order = await service.close_empty(str(order_id), actor_of(claims))
    return ClosedOut(order_status=order.status)


@router.get("/orders/{order_id}/slip")
async def slip(order_id: UUID, claims: PickerClaims, service: Picking) -> SlipOut:
    return slip_out(await service.slip(str(order_id), actor_of(claims)))
