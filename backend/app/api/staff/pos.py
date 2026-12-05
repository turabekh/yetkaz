from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Path, Response
from pydantic import BaseModel, Field

from app.api.deps import Pos, Sales, Shifts
from app.api.staff.sales import (
    CashierOut,
    Qty,
    SaleLineIn,
    SaleOut,
    SalePaymentOut,
    SellerClaims,
    sale_out,
    sees_all,
)
from app.core.inventory.service import MAX_COST
from app.core.sales.entities import (
    PaymentMethod,
    PosShift,
    Receipt,
    ReturnLineDraft,
    ReturnView,
    SaleLineDraft,
    SalePayment,
    ShiftReport,
)

MAX_SAFE_INT = 2**53 - 1

router = APIRouter(prefix="/api/staff/pos", tags=["staff"])

Cash = Annotated[int, Field(ge=0, le=MAX_COST, strict=True)]


class OpenShiftIn(BaseModel):
    opening_cash: Cash


class CloseShiftIn(BaseModel):
    closing_cash: Cash
    note: str | None = Field(default=None, max_length=500)


class PaymentIn(BaseModel):
    method: Literal["cash", "card"]
    amount: Annotated[int, Field(gt=0, le=MAX_COST, strict=True)]


class PosSaleIn(BaseModel):
    client_id: UUID
    lines: list[SaleLineIn] = Field(min_length=1, max_length=200)
    payments: list[PaymentIn] = Field(min_length=1, max_length=2)
    cash_tendered: Cash | None = None


class ShiftOut(BaseModel):
    id: str
    cashier_id: str
    status: str
    opened_at: datetime
    opening_cash: int
    closed_at: datetime | None
    closed_by: str | None
    closing_cash: int | None
    expected_cash: int | None
    difference: int | None
    note: str | None


class CurrentShiftOut(BaseModel):
    shift: ShiftOut | None


def shift_out(shift: PosShift) -> ShiftOut:
    return ShiftOut(
        id=shift.id,
        cashier_id=shift.cashier_id,
        status=str(shift.status),
        opened_at=shift.opened_at,
        opening_cash=shift.opening_cash,
        closed_at=shift.closed_at,
        closed_by=shift.closed_by,
        closing_cash=shift.closing_cash,
        expected_cash=shift.expected_cash,
        difference=shift.difference,
        note=shift.note,
    )


@router.post("/shifts/open", response_model=ShiftOut, status_code=201)
async def open_shift(body: OpenShiftIn, claims: SellerClaims, shifts: Shifts) -> ShiftOut:
    return shift_out(await shifts.open(claims.store_id, claims.user_id, body.opening_cash))


@router.get("/shifts/current", response_model=CurrentShiftOut)
async def current_shift(claims: SellerClaims, shifts: Shifts) -> CurrentShiftOut:
    shift = await shifts.current(claims.store_id, claims.user_id)
    return CurrentShiftOut(shift=shift_out(shift) if shift else None)


@router.post("/shifts/{shift_id}/close", response_model=ShiftOut)
async def close_shift(
    shift_id: UUID, body: CloseShiftIn, claims: SellerClaims, shifts: Shifts
) -> ShiftOut:
    shift = await shifts.close(
        claims.store_id,
        claims.user_id,
        str(shift_id),
        body.closing_cash,
        body.note,
        sees_all(claims),
    )
    return shift_out(shift)


@router.post("/sales", response_model=SaleOut, status_code=201)
async def complete_pos_sale(
    body: PosSaleIn, claims: SellerClaims, sales: Sales, response: Response
) -> SaleOut:
    view, created = await sales.complete_pos(
        claims.store_id,
        claims.user_id,
        str(body.client_id),
        [SalePayment(PaymentMethod(p.method), p.amount) for p in body.payments],
        body.cash_tendered,
        [SaleLineDraft(str(x.product_id), x.qty) for x in body.lines],
    )
    if not created:
        response.status_code = 200
    return sale_out(view)


class ReturnLineIn(BaseModel):
    sale_line_id: UUID
    qty: Qty


class ReturnIn(BaseModel):
    client_id: UUID
    sale_id: UUID
    refund_method: Literal["cash", "card"]
    reason: str = Field(min_length=1, max_length=500)
    lines: list[ReturnLineIn] = Field(min_length=1, max_length=200)


class ReturnLineOut(BaseModel):
    sale_line_id: str
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    qty: str
    unit_price: int
    line_total: int


class ReturnOut(BaseModel):
    id: str
    number: int
    sale_id: str
    sale_number: int
    shift_id: str
    cashier: CashierOut
    refund_method: str
    total: int
    reason: str
    created_at: datetime
    lines: list[ReturnLineOut]


class ReturnableLineOut(BaseModel):
    id: str
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    qty: str
    returned_qty: str
    unit_price: int
    line_total: int


class ReturnableSaleOut(BaseModel):
    id: str
    number: int
    status: str
    total: int
    completed_at: datetime
    cashier: CashierOut
    payment_method: str
    payments: list[SalePaymentOut]
    lines: list[ReturnableLineOut]


class ShiftReportOut(BaseModel):
    shift: ShiftOut
    cashier_username: str | None
    opening_cash: int
    cash_sales: int
    card_sales: int
    cash_refunds: int
    card_refunds: int
    expected_cash: int
    closing_cash: int | None
    difference: int | None
    sales_count: int
    returns_count: int
    voided_count: int


class ShiftListOut(BaseModel):
    items: list[ShiftReportOut]


class ReceiptLineOut(BaseModel):
    name_uz: str
    name_ru: str
    unit: str
    qty: str
    unit_price: int
    line_total: int


class ReceiptOut(BaseModel):
    kind: str
    id: str
    number: int
    sale_number: int | None
    status: str
    at: datetime
    cashier: str | None
    store_name: str
    header: str
    footer: str
    lines: list[ReceiptLineOut]
    total: int
    payments: list[SalePaymentOut]
    cash_tendered: int | None
    change: int | None


def return_out(view: ReturnView) -> ReturnOut:
    ret = view.ret
    return ReturnOut(
        id=ret.id,
        number=ret.number,
        sale_id=ret.sale_id,
        sale_number=view.sale_number,
        shift_id=ret.shift_id,
        cashier=CashierOut(id=ret.cashier_id, username=view.cashier_username),
        refund_method=str(ret.refund_method),
        total=ret.total,
        reason=ret.reason,
        created_at=ret.created_at,
        lines=[
            ReturnLineOut(
                sale_line_id=x.sale_line_id,
                product_id=x.product_id,
                name_uz=x.name_uz,
                name_ru=x.name_ru,
                unit=x.unit,
                qty=str(x.qty),
                unit_price=x.unit_price,
                line_total=x.line_total,
            )
            for x in view.lines
        ],
    )


def report_out(report: ShiftReport) -> ShiftReportOut:
    totals = report.totals
    return ShiftReportOut(
        shift=shift_out(report.shift),
        cashier_username=report.cashier_username,
        opening_cash=report.shift.opening_cash,
        cash_sales=totals.cash_sales,
        card_sales=totals.card_sales,
        cash_refunds=totals.cash_refunds,
        card_refunds=totals.card_refunds,
        expected_cash=report.expected_cash,
        closing_cash=report.shift.closing_cash,
        difference=report.difference,
        sales_count=totals.sales_count,
        returns_count=totals.returns_count,
        voided_count=totals.voided_count,
    )


def receipt_out(receipt: Receipt) -> ReceiptOut:
    return ReceiptOut(
        kind=receipt.kind,
        id=receipt.id,
        number=receipt.number,
        sale_number=receipt.sale_number,
        status=receipt.status,
        at=receipt.at,
        cashier=receipt.cashier,
        store_name=receipt.store_name,
        header=receipt.header,
        footer=receipt.footer,
        lines=[
            ReceiptLineOut(
                name_uz=x.name_uz,
                name_ru=x.name_ru,
                unit=x.unit,
                qty=str(x.qty),
                unit_price=x.unit_price,
                line_total=x.line_total,
            )
            for x in receipt.lines
        ],
        total=receipt.total,
        payments=[SalePaymentOut(method=str(p.method), amount=p.amount) for p in receipt.payments],
        cash_tendered=receipt.cash_tendered,
        change=receipt.change,
    )


@router.post("/returns", response_model=ReturnOut, status_code=201)
async def create_return(
    body: ReturnIn, claims: SellerClaims, pos: Pos, response: Response
) -> ReturnOut:
    view, created = await pos.return_sale(
        claims.store_id,
        claims.user_id,
        str(body.client_id),
        str(body.sale_id),
        body.refund_method,
        body.reason,
        [ReturnLineDraft(str(x.sale_line_id), x.qty) for x in body.lines],
    )
    if not created:
        response.status_code = 200
    return return_out(view)


@router.get("/sales/by-number/{number}", response_model=ReturnableSaleOut)
async def sale_by_number(
    number: Annotated[int, Path(ge=1, le=MAX_SAFE_INT)], claims: SellerClaims, pos: Pos
) -> ReturnableSaleOut:
    found = await pos.lookup(claims.store_id, number)
    sale = found.view.sale
    return ReturnableSaleOut(
        id=sale.id,
        number=sale.number,
        status=str(sale.status),
        total=sale.total,
        completed_at=sale.completed_at,
        cashier=CashierOut(id=sale.cashier_id, username=found.view.cashier_username),
        payment_method=str(sale.payment_method),
        payments=[
            SalePaymentOut(method=str(p.method), amount=p.amount) for p in found.view.payments
        ],
        lines=[
            ReturnableLineOut(
                id=x.id,
                product_id=x.product_id,
                name_uz=x.name_uz,
                name_ru=x.name_ru,
                unit=x.unit,
                qty=str(x.qty),
                returned_qty=str(found.returned.get(x.id, Decimal("0.000"))),
                unit_price=x.unit_price,
                line_total=x.line_total,
            )
            for x in found.view.lines
        ],
    )


@router.get("/shifts", response_model=ShiftListOut)
async def list_shifts(
    claims: SellerClaims,
    shifts: Shifts,
    day: date | None = None,
    cashier_id: UUID | None = None,
) -> ShiftListOut:
    items = await shifts.list_day(
        claims.store_id,
        claims.user_id,
        sees_all(claims),
        day,
        str(cashier_id) if cashier_id else None,
    )
    return ShiftListOut(items=[report_out(x) for x in items])


@router.get("/shifts/{shift_id}/report", response_model=ShiftReportOut)
async def shift_report(shift_id: UUID, claims: SellerClaims, shifts: Shifts) -> ShiftReportOut:
    report = await shifts.report(claims.store_id, claims.user_id, str(shift_id), sees_all(claims))
    return report_out(report)


@router.get("/receipts/sale/{sale_id}", response_model=ReceiptOut)
async def sale_receipt(sale_id: UUID, claims: SellerClaims, pos: Pos) -> ReceiptOut:
    return receipt_out(await pos.sale_receipt(claims.store_id, str(sale_id)))


@router.get("/receipts/return/{return_id}", response_model=ReceiptOut)
async def return_receipt(return_id: UUID, claims: SellerClaims, pos: Pos) -> ReceiptOut:
    return receipt_out(await pos.return_receipt(claims.store_id, str(return_id)))
