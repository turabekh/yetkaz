from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.admin.orders import OrderClaims, actor_of
from app.api.deps import NotImpersonating, Payments
from app.api.payments_out import (
    AwaitingTransferListOut,
    CashReportOut,
    CourierCashOut,
    PaymentOut,
    awaiting_out,
    cash_report_out,
    courier_cash_out,
    payment_out,
)
from app.core.payments.service import MONEY_MAX, NOTE_MAX, NOTE_MIN

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[NotImpersonating])

Note = Annotated[str, Field(max_length=NOTE_MAX * 2)]


class TransferIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Annotated[int, Field(ge=1, le=MONEY_MAX, strict=True)]
    note: Note | None = None


class VoidIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, Field(min_length=NOTE_MIN, max_length=NOTE_MAX * 2)]


class RefundIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: Annotated[int, Field(ge=1, le=MONEY_MAX, strict=True)]
    method: Literal["cash", "transfer", "click", "payme"]
    note: Note | None = None


class HandoverIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    courier_id: UUID
    day: date
    received: Annotated[int, Field(ge=0, le=MONEY_MAX, strict=True)]
    note: Annotated[str, Field(min_length=NOTE_MIN, max_length=NOTE_MAX)] | None = None


@router.get("/payments/awaiting-transfers", response_model=AwaitingTransferListOut)
async def awaiting_transfers(claims: OrderClaims, payments: Payments) -> AwaitingTransferListOut:
    items = await payments.awaiting_transfers(actor_of(claims))
    return AwaitingTransferListOut(items=[awaiting_out(i) for i in items])


@router.post("/orders/{order_id}/payments/transfer", response_model=PaymentOut, status_code=201)
async def mark_transfer(
    order_id: UUID, body: TransferIn, claims: OrderClaims, payments: Payments
) -> PaymentOut:
    view = await payments.mark_transfer_received(
        str(order_id), body.amount, body.note, actor_of(claims)
    )
    return payment_out(view)


@router.post("/orders/{order_id}/refund", response_model=PaymentOut, status_code=201)
async def record_refund(
    order_id: UUID, body: RefundIn, claims: OrderClaims, payments: Payments
) -> PaymentOut:
    view = await payments.record_refund(
        str(order_id), body.amount, body.method, body.note, actor_of(claims)
    )
    return payment_out(view)


@router.post("/payments/{payment_id}/void", response_model=PaymentOut)
async def void_payment(
    payment_id: UUID, body: VoidIn, claims: OrderClaims, payments: Payments
) -> PaymentOut:
    return payment_out(await payments.void_payment(str(payment_id), body.reason, actor_of(claims)))


@router.get("/cash/report", response_model=CashReportOut)
async def cash_report(
    claims: OrderClaims, payments: Payments, day: Annotated[date, Query()]
) -> CashReportOut:
    return cash_report_out(await payments.cash_report(day, actor_of(claims)))


@router.post("/cash/handovers", response_model=CourierCashOut)
async def confirm_handover(
    body: HandoverIn, claims: OrderClaims, payments: Payments
) -> CourierCashOut:
    line = await payments.confirm_handover(
        str(body.courier_id), body.day, body.received, body.note, actor_of(claims)
    )
    return courier_cash_out(line)
