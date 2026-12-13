from datetime import datetime
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import NewOrdersQuery, require_roles
from app.core.accounts.entities import AccessClaims, Role

router = APIRouter(prefix="/api/staff/orders", tags=["staff"])

NEW_ORDER_ROLES = frozenset({Role.PICKER, Role.OPERATOR, Role.ADMIN, Role.OWNER})
NewOrderClaims = Annotated[AccessClaims, require_roles(NEW_ORDER_ROLES)]


class NewOrderOut(BaseModel):
    id: str
    number: int
    created_at: datetime


class NewOrdersOut(BaseModel):
    count: int
    orders: list[NewOrderOut]


@router.get("/new", response_model=NewOrdersOut)
async def get_new_orders(claims: NewOrderClaims, query: NewOrdersQuery) -> NewOrdersOut:
    found = await query.new_orders(claims.store_id)
    return NewOrdersOut(
        count=found.count,
        orders=[
            NewOrderOut(id=o.id, number=o.number, created_at=o.created_at) for o in found.orders
        ],
    )
