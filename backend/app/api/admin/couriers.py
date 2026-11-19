from fastapi import APIRouter

from app.api.admin.orders import OrderClaims, actor_of
from app.api.delivery_out import CourierListOut, courier_out
from app.api.deps import Deliveries

router = APIRouter(prefix="/api/admin/couriers", tags=["admin"])


@router.get("", response_model=CourierListOut)
async def list_couriers(claims: OrderClaims, deliveries: Deliveries) -> CourierListOut:
    return CourierListOut(
        items=[courier_out(c) for c in await deliveries.couriers(actor_of(claims))]
    )
