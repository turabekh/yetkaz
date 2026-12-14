from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response
from pydantic import BaseModel

from app.api.delivery_out import first_name
from app.api.deps import DbSession
from app.api.staff.courier import DeliveredIn, ProblemIn
from app.core.audit.entities import AuditContext
from app.core.delivery.errors import DeliveryLinkThrottled
from app.core.delivery.link_service import TOKEN_MAX, DeliveryLinkService, LinkCard

router = APIRouter(prefix="/api/public/delivery", tags=["public"])

LINK_REQUESTS_PER_MINUTE = 60
Token = Annotated[str, Path(min_length=1, max_length=TOKEN_MAX)]


class LinkAddressOut(BaseModel):
    landmark: str | None
    street: str | None
    house: str | None
    lat: str | None
    lng: str | None
    phone: str | None


class LinkDeliveryOut(BaseModel):
    order_number: int
    status: str
    provider: str
    customer_first_name: str | None
    customer_phone: str | None
    address: LinkAddressOut | None
    bag_count: int | None
    amount_to_collect: int
    payment_method: str
    courier_name: str | None
    store_name: str | None
    store_phone: str | None
    delivered_at: datetime | None
    can_act: bool


def get_link_service(
    request: Request, response: Response, session: DbSession
) -> DeliveryLinkService:
    ip = request.client.host if request.client else "unknown"
    response.headers["Cache-Control"] = "no-store"
    if not request.app.state.delivery_link_throttle.allow(
        f"delivery_link:{ip}", request.app.state.clock.now(), LINK_REQUESTS_PER_MINUTE
    ):
        raise DeliveryLinkThrottled()
    context = AuditContext(store_id=None, actor_id=None, impersonator_id=None, ip=ip)
    return DeliveryLinkService(request.app.state.delivery_service(session, context))


Links = Annotated[DeliveryLinkService, Depends(get_link_service)]


def link_out(card: LinkCard) -> LinkDeliveryOut:
    view = card.view
    d = view.delivery
    order = view.order
    a = order.address
    return LinkDeliveryOut(
        order_number=order.number,
        status=d.status,
        provider=d.provider,
        customer_first_name=first_name(view.customer.name),
        customer_phone=(a.get("phone") or view.customer.phone) if card.can_act else None,
        address=LinkAddressOut(
            landmark=a.get("landmark"),
            street=a.get("street"),
            house=a.get("house"),
            lat=a.get("lat"),
            lng=a.get("lng"),
            phone=a.get("phone"),
        )
        if card.can_act
        else None,
        bag_count=order.bag_count,
        amount_to_collect=view.amount_to_collect,
        payment_method=order.payment_method,
        courier_name=d.courier_name or (view.courier.name if view.courier else None),
        store_name=card.store_name,
        store_phone=card.store_phone,
        delivered_at=d.delivered_at,
        can_act=card.can_act,
    )


@router.get("/{token}", response_model=LinkDeliveryOut)
async def link_card(token: Token, links: Links) -> LinkDeliveryOut:
    return link_out(await links.card(token))


@router.post("/{token}/picked-up", response_model=LinkDeliveryOut)
async def link_picked_up(token: Token, links: Links) -> LinkDeliveryOut:
    return link_out(await links.picked_up(token))


@router.post("/{token}/delivered", response_model=LinkDeliveryOut)
async def link_delivered(token: Token, body: DeliveredIn, links: Links) -> LinkDeliveryOut:
    return link_out(await links.delivered(token, body.cash_collected))


@router.post("/{token}/problem", response_model=LinkDeliveryOut)
async def link_problem(token: Token, body: ProblemIn, links: Links) -> LinkDeliveryOut:
    return link_out(await links.problem(token, body.reason.value, body.note))
