from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from app.api.deps import Sales, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims, Role
from app.core.inventory.service import MAX_QTY
from app.core.sales.entities import SaleLineDraft, SaleStatus, SaleView
from app.core.sales.errors import SaleNotFound

router = APIRouter(prefix="/api/staff/sales", tags=["staff"])

SELLER_ROLES = frozenset({Role.CASHIER, Role.ADMIN, Role.OWNER})
SellerClaims = Annotated[AccessClaims, require_roles(SELLER_ROLES)]
VoiderClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
Qty = Annotated[Decimal, Field(gt=0, le=MAX_QTY, allow_inf_nan=False)]


class SaleLineIn(BaseModel):
    product_id: UUID
    qty: Qty


class SaleIn(BaseModel):
    client_id: UUID
    payment_method: Literal["cash", "card"]
    lines: list[SaleLineIn] = Field(min_length=1, max_length=200)


class VoidIn(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class CashierOut(BaseModel):
    id: str | None
    username: str | None


class SaleLineOut(BaseModel):
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    qty: str
    unit_price: int
    line_total: int


class SalePaymentOut(BaseModel):
    method: str
    amount: int


class SaleOut(BaseModel):
    id: str
    number: int
    status: str
    payment_method: str
    total: int
    completed_at: datetime
    cashier: CashierOut
    void_reason: str | None
    voided_at: datetime | None
    lines: list[SaleLineOut]
    payments: list[SalePaymentOut]
    cash_tendered: int | None
    change: int | None
    shift_id: str | None


class SaleTotalsOut(BaseModel):
    cash: int
    card: int
    count: int


class SaleDayOut(BaseModel):
    items: list[SaleOut]
    totals: SaleTotalsOut


def sale_out(view: SaleView) -> SaleOut:
    sale = view.sale
    return SaleOut(
        id=sale.id,
        number=sale.number,
        status=str(sale.status),
        payment_method=str(sale.payment_method),
        total=sale.total,
        completed_at=sale.completed_at,
        cashier=CashierOut(id=sale.cashier_id, username=view.cashier_username),
        void_reason=sale.void_reason,
        voided_at=sale.voided_at,
        payments=[SalePaymentOut(method=str(p.method), amount=p.amount) for p in view.payments],
        cash_tendered=sale.cash_tendered,
        change=view.change,
        shift_id=sale.shift_id,
        lines=[
            SaleLineOut(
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


def sees_all(claims: AccessClaims) -> bool:
    return claims.has_any(ADMIN_ROLES)


@router.post("", response_model=SaleOut, status_code=201)
async def complete_sale(
    body: SaleIn, claims: SellerClaims, sales: Sales, response: Response
) -> SaleOut:
    view, created = await sales.complete(
        claims.store_id,
        claims.user_id,
        str(body.client_id),
        body.payment_method,
        [SaleLineDraft(str(x.product_id), x.qty) for x in body.lines],
    )
    if not created:
        response.status_code = 200
    return sale_out(view)


@router.get("", response_model=SaleDayOut)
async def list_sales(
    claims: SellerClaims,
    sales: Sales,
    day: Annotated[date | None, Query(alias="date")] = None,
    status: SaleStatus | None = None,
    cashier_id: UUID | None = None,
) -> SaleDayOut:
    cashier = str(cashier_id) if cashier_id else None
    if not sees_all(claims):
        cashier = claims.user_id
    result = await sales.list_day(claims.store_id, day, cashier, status)
    return SaleDayOut(
        items=[sale_out(x) for x in result.items],
        totals=SaleTotalsOut(
            cash=result.totals.cash, card=result.totals.card, count=result.totals.count
        ),
    )


@router.get("/{sale_id}", response_model=SaleOut)
async def get_sale(sale_id: UUID, claims: SellerClaims, sales: Sales) -> SaleOut:
    view = await sales.get(claims.store_id, str(sale_id))
    if not sees_all(claims) and view.sale.cashier_id != claims.user_id:
        raise SaleNotFound()
    return sale_out(view)


@router.post("/{sale_id}/void", response_model=SaleOut)
async def void_sale(sale_id: UUID, body: VoidIn, claims: VoiderClaims, sales: Sales) -> SaleOut:
    view = await sales.void(claims.store_id, claims.user_id, str(sale_id), body.reason)
    return sale_out(view)
