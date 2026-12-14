from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.delivery_out import DeliveryListOut, DeliveryOut, delivery_out
from app.api.deps import Deliveries, require_roles
from app.core.accounts.entities import AccessClaims, Role
from app.core.delivery.couriers import CASH_MAX, NOTE_MAX, DeliveryStatus, ProblemReason
from app.core.orders.machine import actors_for
from app.core.orders.status import OrderActor

router = APIRouter(prefix="/api/staff/courier", tags=["staff"])

COURIER_ROLES = frozenset({Role.COURIER, Role.OPERATOR, Role.OWNER, Role.ADMIN})
SELF_DELIVERY_ROLES = COURIER_ROLES | {Role.PICKER}
CourierClaims = Annotated[AccessClaims, require_roles(SELF_DELIVERY_ROLES)]
AssignedCourierClaims = Annotated[AccessClaims, require_roles(COURIER_ROLES)]
CourierOnlyClaims = Annotated[AccessClaims, require_roles(frozenset({Role.COURIER}))]


class ShiftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on_shift: Annotated[bool, Field(strict=True)]


class ShiftOut(BaseModel):
    on_shift: bool


class DeliveredIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cash_collected: Annotated[int, Field(strict=True, ge=0, le=CASH_MAX)] | None = None


class ProblemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: ProblemReason
    note: Annotated[str, Field(max_length=NOTE_MAX)] | None = None


def actor_of(claims: AccessClaims) -> OrderActor:
    return OrderActor(claims.store_id, claims.user_id, actors_for(claims.roles))


@router.get("/deliveries", response_model=DeliveryListOut)
async def my_deliveries(claims: CourierClaims, deliveries: Deliveries) -> DeliveryListOut:
    views = await deliveries.mine(actor_of(claims))
    return DeliveryListOut(
        items=[delivery_out(v) for v in views],
        cash_total=sum(
            v.delivery.cash_collected or 0
            for v in views
            if v.delivery.status == DeliveryStatus.DELIVERED.value
        ),
        on_shift=await deliveries.on_shift(actor_of(claims)),
    )


@router.post("/shift", response_model=ShiftOut)
async def set_shift(body: ShiftIn, claims: CourierOnlyClaims, deliveries: Deliveries) -> ShiftOut:
    return ShiftOut(on_shift=await deliveries.set_shift(body.on_shift, actor_of(claims)))


@router.post("/orders/{order_id}/take", response_model=DeliveryOut)
async def take_order(order_id: UUID, claims: CourierClaims, deliveries: Deliveries) -> DeliveryOut:
    return delivery_out(await deliveries.take(str(order_id), actor_of(claims)))


@router.get("/deliveries/{delivery_id}", response_model=DeliveryOut)
async def get_delivery(
    delivery_id: UUID, claims: CourierClaims, deliveries: Deliveries
) -> DeliveryOut:
    return delivery_out(await deliveries.get(str(delivery_id), actor_of(claims)))


@router.post("/deliveries/{delivery_id}/picked-up", response_model=DeliveryOut)
async def picked_up(
    delivery_id: UUID, claims: AssignedCourierClaims, deliveries: Deliveries
) -> DeliveryOut:
    return delivery_out(await deliveries.picked_up(str(delivery_id), actor_of(claims)))


@router.post("/deliveries/{delivery_id}/delivered", response_model=DeliveryOut)
async def delivered(
    delivery_id: UUID, body: DeliveredIn, claims: CourierClaims, deliveries: Deliveries
) -> DeliveryOut:
    return delivery_out(
        await deliveries.delivered(str(delivery_id), body.cash_collected, actor_of(claims))
    )


@router.post("/deliveries/{delivery_id}/problem", response_model=DeliveryOut)
async def problem(
    delivery_id: UUID, body: ProblemIn, claims: CourierClaims, deliveries: Deliveries
) -> DeliveryOut:
    return delivery_out(
        await deliveries.problem(str(delivery_id), body.reason.value, body.note, actor_of(claims))
    )
