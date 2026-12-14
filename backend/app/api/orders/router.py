from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.api.approvals import ApprovalOut, approval_out
from app.api.cart.router import CartOut, cart_out
from app.api.chat import AUDIO_CACHE, MessageIn, MessageOut, ThreadOut, message_out, thread_out
from app.api.deps import (
    BuyAgain,
    CurrentClaims,
    NotImpersonating,
    OrderChat,
    OrderPlacement,
    OrderStatuses,
    Picking,
)
from app.core.accounts.entities import AccessClaims, Role
from app.core.orders.buy_again import ReorderResult
from app.core.orders.cart import CartOwner
from app.core.orders.chat import CLIENT_ID_MAX, CUSTOMER
from app.core.orders.errors import OrderCustomersOnly, OrderImpersonationBlocked
from app.core.orders.machine import Actor
from app.core.orders.payment_due import amount_due
from app.core.orders.placement import (
    NOTE_MAX,
    CheckoutOptions,
    Order,
    OrderPayment,
    OrderTracking,
    PlaceRequest,
    SubstitutionPolicy,
)
from app.core.orders.status import CUSTOMER_REASON_MAX, OrderActor

router = APIRouter(prefix="/api/orders", tags=["orders"])
checkout_router = APIRouter(prefix="/api/checkout", tags=["orders"])

CUSTOMER_ONLY = frozenset({Role.CUSTOMER})
MONEY_MAX = 2**53 - 1
LIST_MAX = 50
VERSION_MAX = 32


class PlaceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    address_id: UUID
    substitution_policy: Literal["call_me", "best_match", "no_substitute"] = "call_me"
    payment_method: Literal["cash", "transfer", "click", "payme"]
    note: Annotated[str, Field(max_length=NOTE_MAX)] | None = None
    expected_total: Annotated[int, Field(ge=0, le=MONEY_MAX, strict=True)] | None = None


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, Field(max_length=CUSTOMER_REASON_MAX)] | None = None


class ApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]


class OrderItemOut(BaseModel):
    id: str
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    requested_qty: str
    unit_price: int
    line_total: int
    status: str
    picked_qty: str | None
    weight_approval: str | None
    substitute_for: str | None
    request: ApprovalOut | None


class OrderAddressOut(BaseModel):
    lat: str
    lng: str
    landmark: str
    street: str | None
    house: str | None
    phone: str
    label: str | None


class OrderOut(BaseModel):
    id: str
    number: int
    status: str
    placed_at: str
    substitution_policy: str
    payment_method: str
    payment_status: str
    amount_paid: int
    amount_due: int
    address: OrderAddressOut
    delivery_zone_name: str | None
    subtotal: int
    delivery_fee: int
    total: int
    note: str | None
    items: list[OrderItemOut]
    original_subtotal: int | None
    unread_messages: int = 0


class TimelineStepOut(BaseModel):
    status: str
    at: str
    reason: str | None = None


class OrderTrackOut(OrderOut):
    timeline: list[TimelineStepOut]
    version: str
    tracking_url: str | None = None
    delivery_provider: str | None = None


class ClickLinkOut(BaseModel):
    url: str


class PaymeLinkOut(BaseModel):
    url: str


class OrderStatusOut(BaseModel):
    status: str
    version: str
    changed: bool


class ReorderAddedOut(BaseModel):
    product_id: str
    qty: str


class ReorderSkippedOut(BaseModel):
    product_id: str
    name_uz: str
    name_ru: str
    reason: str


class ReorderOut(BaseModel):
    cart: CartOut
    added: list[ReorderAddedOut]
    skipped: list[ReorderSkippedOut]


class OrderListOut(BaseModel):
    items: list[OrderOut]
    next_cursor: str | None


class CheckoutAddressOut(BaseModel):
    id: str
    landmark: str
    phone: str
    label: str | None


class CheckoutOptionsOut(BaseModel):
    payment_methods: list[str]
    transfer_card: str | None
    min_total: int
    substitution_policies: list[str]
    default_address: CheckoutAddressOut | None
    ordering_enabled: bool
    store_phone: str | None
    click_available: bool
    payme_available: bool


def order_out(order: Order) -> OrderOut:
    return OrderOut(
        id=order.id,
        number=order.number,
        status=order.status,
        placed_at=order.placed_at.isoformat(),
        substitution_policy=order.substitution_policy,
        payment_method=order.payment_method,
        payment_status=order.payment_status,
        amount_paid=order.amount_paid,
        amount_due=amount_due(order.total, order.amount_paid, order.status),
        address=OrderAddressOut(**order.address),
        delivery_zone_name=order.delivery_zone_name,
        subtotal=order.subtotal,
        delivery_fee=order.delivery_fee,
        total=order.total,
        original_subtotal=order.original_subtotal,
        note=order.note,
        items=[
            OrderItemOut(
                id=i.id,
                product_id=i.product_id,
                name_uz=i.name_uz,
                name_ru=i.name_ru,
                unit=i.unit,
                requested_qty=str(i.requested_qty),
                unit_price=i.unit_price,
                line_total=i.line_total,
                status=i.status,
                picked_qty=str(i.picked_qty) if i.picked_qty is not None else None,
                weight_approval=i.weight_approval,
                substitute_for=i.substitute_for,
                request=approval_out(i.request),
            )
            for i in order.items
        ],
    )


def track_out(tracking: OrderTracking) -> OrderTrackOut:
    return OrderTrackOut(
        **order_out(tracking.order).model_dump(),
        timeline=[
            TimelineStepOut(status=s.status, at=s.at.isoformat(), reason=s.reason)
            for s in tracking.timeline
        ],
        version=tracking.version,
        tracking_url=tracking.tracking_url,
        delivery_provider=tracking.delivery_provider,
    )


def options_out(options: CheckoutOptions) -> CheckoutOptionsOut:
    address = options.default_address
    return CheckoutOptionsOut(
        payment_methods=options.payment_methods,
        transfer_card=options.transfer_card,
        min_total=options.min_total,
        substitution_policies=options.substitution_policies,
        default_address=CheckoutAddressOut(
            id=address.id, landmark=address.landmark, phone=address.phone, label=address.label
        )
        if address
        else None,
        ordering_enabled=options.ordering_enabled,
        store_phone=options.store_phone,
        click_available=options.click_available,
        payme_available=options.payme_available,
    )


def customer_owner(request: Request, claims: AccessClaims) -> CartOwner:
    if not claims.has_any(CUSTOMER_ONLY):
        raise OrderCustomersOnly()
    ip = request.client.host if request.client else None
    return CartOwner(user_id=claims.user_id, ip=ip, impersonator_id=claims.impersonator_id)


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.post("", response_model=OrderOut, status_code=201)
async def place_order(
    body: PlaceIn,
    request: Request,
    response: Response,
    claims: CurrentClaims,
    orders: OrderPlacement,
) -> OrderOut:
    no_store(response)
    owner = customer_owner(request, claims)
    order, created = await orders.place(
        owner,
        PlaceRequest(
            client_id=str(body.client_id),
            address_id=str(body.address_id),
            substitution_policy=SubstitutionPolicy(body.substitution_policy),
            payment_method=OrderPayment(body.payment_method),
            note=body.note,
            expected_total=body.expected_total,
        ),
    )
    if not created:
        response.status_code = 200
    return order_out(order)


@router.get("", response_model=OrderListOut)
async def list_orders(
    request: Request,
    response: Response,
    claims: CurrentClaims,
    orders: OrderPlacement,
    chat: OrderChat,
    limit: Annotated[int, Query(ge=1, le=LIST_MAX)] = 20,
    cursor: UUID | None = None,
) -> OrderListOut:
    no_store(response)
    owner = customer_owner(request, claims)
    found = await orders.list(owner, limit + 1, str(cursor) if cursor else None)
    page = found[:limit]
    next_cursor = page[-1].id if len(found) > limit else None
    unread = await chat.customer_unread(claims.store_id, claims.user_id, [o.id for o in page])
    items = [order_out(o).model_copy(update={"unread_messages": unread.get(o.id, 0)}) for o in page]
    return OrderListOut(items=items, next_cursor=next_cursor)


@router.get("/{order_id}", response_model=OrderTrackOut)
async def get_order(
    order_id: UUID,
    request: Request,
    response: Response,
    claims: CurrentClaims,
    orders: OrderPlacement,
    chat: OrderChat,
) -> OrderTrackOut:
    no_store(response)
    shown = track_out(await orders.track(customer_owner(request, claims), str(order_id)))
    unread = await chat.customer_unread(claims.store_id, claims.user_id, [shown.id])
    return shown.model_copy(update={"unread_messages": unread.get(shown.id, 0)})


@router.get("/{order_id}/messages", response_model=ThreadOut)
async def get_messages(
    order_id: UUID,
    request: Request,
    response: Response,
    claims: CurrentClaims,
    chat: OrderChat,
) -> ThreadOut:
    no_store(response)
    owner = customer_owner(request, claims)
    thread = await chat.thread(
        claims.store_id, claims.user_id, str(order_id), mark_read=owner.impersonator_id is None
    )
    return thread_out(thread, CUSTOMER)


@router.post(
    "/{order_id}/messages",
    response_model=MessageOut,
    status_code=201,
    dependencies=[NotImpersonating],
)
async def send_message(
    order_id: UUID,
    payload: MessageIn,
    request: Request,
    claims: CurrentClaims,
    chat: OrderChat,
) -> MessageOut:
    customer_owner(request, claims)
    sent = await chat.send_text(
        claims.store_id, claims.user_id, str(order_id), payload.text, payload.client_id
    )
    return message_out(sent, CUSTOMER)


@router.post(
    "/{order_id}/messages/voice",
    response_model=MessageOut,
    status_code=201,
    dependencies=[NotImpersonating],
)
async def send_voice_message(
    order_id: UUID,
    request: Request,
    claims: CurrentClaims,
    chat: OrderChat,
    audio: Annotated[UploadFile, File()],
    duration_ms: Annotated[int, Form(ge=0, le=3_600_000)],
    client_id: Annotated[str, Form(min_length=1, max_length=CLIENT_ID_MAX)],
) -> MessageOut:
    customer_owner(request, claims)
    sent = await chat.send_voice(
        claims.store_id,
        claims.user_id,
        str(order_id),
        await audio.read(),
        audio.content_type or "",
        duration_ms,
        client_id,
    )
    return message_out(sent, CUSTOMER)


@router.get("/{order_id}/messages/{message_id}/audio")
async def get_message_audio(
    order_id: UUID,
    message_id: UUID,
    request: Request,
    claims: CurrentClaims,
    chat: OrderChat,
) -> Response:
    customer_owner(request, claims)
    data, mime = await chat.audio(claims.store_id, claims.user_id, str(order_id), str(message_id))
    return Response(content=data, media_type=mime, headers={"Cache-Control": AUDIO_CACHE})


@router.get("/{order_id}/status", response_model=OrderStatusOut)
async def get_order_status(
    order_id: UUID,
    request: Request,
    response: Response,
    claims: CurrentClaims,
    orders: OrderPlacement,
    since_version: Annotated[str | None, Query(max_length=VERSION_MAX)] = None,
) -> OrderStatusOut:
    no_store(response)
    snapshot = await orders.status(customer_owner(request, claims), str(order_id))
    return OrderStatusOut(
        status=snapshot.status,
        version=snapshot.version,
        changed=since_version != snapshot.version,
    )


@checkout_router.get("/options", response_model=CheckoutOptionsOut)
async def checkout_options(
    request: Request, response: Response, claims: CurrentClaims, orders: OrderPlacement
) -> CheckoutOptionsOut:
    no_store(response)
    return options_out(await orders.options(customer_owner(request, claims)))


@router.post("/{order_id}/approvals/{request_id}", response_model=OrderTrackOut)
async def answer_approval(
    order_id: UUID,
    request_id: UUID,
    body: ApprovalIn,
    request: Request,
    response: Response,
    claims: CurrentClaims,
    orders: OrderPlacement,
    picking: Picking,
) -> OrderTrackOut:
    no_store(response)
    owner = customer_owner(request, claims)
    if owner.impersonator_id is not None:
        raise OrderImpersonationBlocked()
    actor = OrderActor(claims.store_id, claims.user_id, frozenset({Actor.CUSTOMER}))
    await picking.answer(str(order_id), str(request_id), body.decision == "approve", actor)
    return track_out(await orders.track(owner, str(order_id)))


@router.post("/{order_id}/cancel", response_model=OrderTrackOut)
async def cancel_order(
    order_id: UUID,
    request: Request,
    response: Response,
    claims: CurrentClaims,
    orders: OrderPlacement,
    statuses: OrderStatuses,
    body: CancelIn | None = None,
) -> OrderTrackOut:
    no_store(response)
    owner = customer_owner(request, claims)
    if owner.impersonator_id is not None:
        raise OrderImpersonationBlocked()
    actor = OrderActor(claims.store_id, claims.user_id, frozenset({Actor.CUSTOMER}))
    await statuses.customer_cancel(str(order_id), actor, body.reason if body else None)
    return track_out(await orders.track(owner, str(order_id)))


def reorder_out(result: ReorderResult) -> ReorderOut:
    return ReorderOut(
        cart=cart_out(result.cart),
        added=[ReorderAddedOut(product_id=a.product_id, qty=str(a.qty)) for a in result.added],
        skipped=[
            ReorderSkippedOut(
                product_id=s.product_id, name_uz=s.name_uz, name_ru=s.name_ru, reason=s.reason.value
            )
            for s in result.skipped
        ],
    )


@router.post("/{order_id}/reorder", response_model=ReorderOut)
async def reorder(
    order_id: UUID,
    request: Request,
    response: Response,
    claims: CurrentClaims,
    buy_again: BuyAgain,
) -> ReorderOut:
    no_store(response)
    return reorder_out(await buy_again.reorder(customer_owner(request, claims), str(order_id)))


@router.get("/{order_id}/click-link", response_model=ClickLinkOut, dependencies=[NotImpersonating])
async def click_pay_link(
    order_id: UUID,
    request: Request,
    response: Response,
    claims: CurrentClaims,
    orders: OrderPlacement,
) -> ClickLinkOut:
    no_store(response)
    owner = customer_owner(request, claims)
    return ClickLinkOut(url=await orders.click_pay_link(owner, str(order_id)))


@router.get("/{order_id}/payme-link", response_model=PaymeLinkOut, dependencies=[NotImpersonating])
async def payme_pay_link(
    order_id: UUID,
    request: Request,
    response: Response,
    claims: CurrentClaims,
    orders: OrderPlacement,
) -> PaymeLinkOut:
    no_store(response)
    owner = customer_owner(request, claims)
    return PaymeLinkOut(url=await orders.payme_pay_link(owner, str(order_id)))
