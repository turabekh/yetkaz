from datetime import datetime
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import Boards, require_roles
from app.core.accounts.entities import AccessClaims, Role
from app.core.orders.board import Board, BoardCard

router = APIRouter(prefix="/api/staff/operations", tags=["staff"])

OPERATIONS_ROLES = frozenset({Role.OPERATOR, Role.OWNER, Role.ADMIN})
OperationsClaims = Annotated[AccessClaims, require_roles(OPERATIONS_ROLES)]


class CustomerOut(BaseModel):
    first_name: str | None
    phone: str | None


class PersonOut(BaseModel):
    id: str
    name: str | None


class CourierOut(BaseModel):
    id: str
    name: str | None
    delivery_status: str


class CardOut(BaseModel):
    id: str
    number: int
    status: str
    placed_at: datetime
    status_since: datetime
    age_minutes: int
    status_minutes: int
    customer: CustomerOut
    landmark: str | None
    total: int
    payment_method: str
    amount_due: int
    payment_status: str
    picker: PersonOut | None
    courier: CourierOut | None
    pending_requests: int
    flags: list[str]
    delivery_provider: str | None = None
    delivery_status: str | None = None
    tracking_url: str | None = None
    delivery_auto: bool = False
    dispatch_hold: str | None = None


class ColumnOut(BaseModel):
    status: str
    count: int
    cards: list[CardOut]


class SummaryOut(BaseModel):
    delivered_today: int
    cancelled_today: int


class ThresholdsOut(BaseModel):
    late_minutes: int
    stuck_minutes: int


class BoardOut(BaseModel):
    version: str
    generated_at: datetime
    thresholds: ThresholdsOut
    columns: list[ColumnOut]
    summary: SummaryOut


class VersionOut(BaseModel):
    version: str


def card_out(card: BoardCard) -> CardOut:
    row = card.row
    return CardOut(
        id=row.id,
        number=row.number,
        status=row.status,
        placed_at=row.placed_at,
        status_since=row.status_since,
        age_minutes=card.age_minutes,
        status_minutes=card.status_minutes,
        customer=CustomerOut(first_name=row.customer_name, phone=row.customer_phone),
        landmark=row.landmark,
        total=row.total,
        payment_method=row.payment_method,
        amount_due=card.amount_due,
        payment_status=row.payment_status,
        picker=PersonOut(id=row.picker.id, name=row.picker.name) if row.picker else None,
        courier=(
            CourierOut(
                id=row.courier.id,
                name=row.courier.name,
                delivery_status=row.courier.delivery_status,
            )
            if row.courier
            else None
        ),
        pending_requests=row.pending_requests,
        flags=card.flags,
        delivery_provider=row.delivery_provider,
        delivery_status=row.delivery_status,
        tracking_url=row.tracking_url,
        delivery_auto=row.delivery_auto,
        dispatch_hold=row.dispatch_hold,
    )


def board_out(board: Board) -> BoardOut:
    return BoardOut(
        version=board.version,
        generated_at=board.generated_at,
        thresholds=ThresholdsOut(
            late_minutes=board.thresholds.late_minutes,
            stuck_minutes=board.thresholds.stuck_minutes,
        ),
        columns=[
            ColumnOut(status=c.status, count=c.count, cards=[card_out(x) for x in c.cards])
            for c in board.columns
        ],
        summary=SummaryOut(
            delivered_today=board.summary.delivered_today,
            cancelled_today=board.summary.cancelled_today,
        ),
    )


@router.get("/board", response_model=BoardOut)
async def get_board(claims: OperationsClaims, boards: Boards) -> BoardOut:
    return board_out(await boards.board(claims.store_id))


@router.get("/board/version", response_model=VersionOut)
async def get_board_version(claims: OperationsClaims, boards: Boards) -> VersionOut:
    return VersionOut(version=await boards.version(claims.store_id))
