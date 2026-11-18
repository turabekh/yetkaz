from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Receiving, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.inventory.entities import Receipt, ReceiptLine, ReceiptStatus, ReceiptView, Supplier
from app.core.inventory.receiving import UNSET, line_total

suppliers_router = APIRouter(prefix="/api/admin/suppliers", tags=["admin"])
receipts_router = APIRouter(prefix="/api/admin/receipts", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
MAX_INT = 2**53 - 1
Qty = Annotated[Decimal, Field(gt=0, le=Decimal("999999999.999"), allow_inf_nan=False)]
Cost = Annotated[int, Field(ge=0, le=MAX_INT, strict=True)]
Text = Annotated[str, Field(max_length=500)]
Phone = Annotated[str, Field(max_length=32)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SupplierCreateIn(Strict):
    name: Annotated[str, Field(min_length=1, max_length=400)]
    phone: Phone | None = None
    note: Text | None = None


class SupplierUpdateIn(Strict):
    name: Annotated[str, Field(min_length=1, max_length=400)] | None = None
    phone: Phone | None = None
    note: Text | None = None
    active: bool | None = None


class SupplierOut(BaseModel):
    id: str
    name: str
    phone: str | None
    note: str | None
    active: bool


class SupplierListOut(BaseModel):
    items: list[SupplierOut]


class ReceiptCreateIn(Strict):
    supplier_id: UUID | None = None
    note: Text | None = None


class ReceiptUpdateIn(Strict):
    supplier_id: UUID | None = None
    note: Text | None = None


class LineCreateIn(Strict):
    product_id: UUID
    qty: Qty
    unit_cost: Cost
    expiry_date: date | None = None


class LineUpdateIn(Strict):
    qty: Qty | None = None
    unit_cost: Cost | None = None
    expiry_date: date | None = None


class ReverseIn(Strict):
    reason: Annotated[str, Field(min_length=1, max_length=500)]


class LineOut(BaseModel):
    id: str
    product_id: str
    qty: str
    unit_cost: int
    expiry_date: date | None
    total: int


class ReceiptOut(BaseModel):
    id: str
    number: int
    status: str
    supplier_id: str | None
    note: str | None
    posted_at: datetime | None
    posted_by: str | None
    reverses_id: str | None
    reversed_by_id: str | None
    created_by: str | None
    created_at: datetime | None
    total: int
    line_count: int


class ReceiptDetailOut(ReceiptOut):
    lines: list[LineOut]


class ReceiptPageOut(BaseModel):
    items: list[ReceiptOut]
    next_cursor: str | None


def supplier_out(s: Supplier) -> SupplierOut:
    return SupplierOut(id=s.id, name=s.name, phone=s.phone, note=s.note, active=s.active)


def receipt_fields(r: Receipt, total: int, line_count: int) -> dict[str, Any]:
    return {
        "id": r.id,
        "number": r.number,
        "status": str(r.status),
        "supplier_id": r.supplier_id,
        "note": r.note,
        "posted_at": r.posted_at,
        "posted_by": r.posted_by,
        "reverses_id": r.reverses_id,
        "reversed_by_id": r.reversed_by_id,
        "created_by": r.created_by,
        "created_at": r.created_at,
        "total": total,
        "line_count": line_count,
    }


def line_out(x: ReceiptLine) -> LineOut:
    return LineOut(
        id=x.id,
        product_id=x.product_id,
        qty=str(x.qty),
        unit_cost=x.unit_cost,
        expiry_date=x.expiry_date,
        total=line_total(x),
    )


def detail_out(view: ReceiptView) -> ReceiptDetailOut:
    return ReceiptDetailOut(
        **receipt_fields(view.receipt, view.total, len(view.lines)),
        lines=[line_out(x) for x in view.lines],
    )


def given(body: BaseModel, name: str, value: Any) -> Any:
    return value if name in body.model_fields_set else UNSET


def given_id(body: BaseModel, name: str, value: UUID | None) -> Any:
    return (str(value) if value else None) if name in body.model_fields_set else UNSET


@suppliers_router.get("", response_model=SupplierListOut)
async def list_suppliers(
    claims: AdminClaims,
    receiving: Receiving,
    q: Annotated[str | None, Query(max_length=200)] = None,
    active: bool | None = None,
) -> SupplierListOut:
    found = await receiving.list_suppliers(claims.store_id, q, active)
    return SupplierListOut(items=[supplier_out(s) for s in found])


@suppliers_router.post("", response_model=SupplierOut, status_code=201)
async def create_supplier(
    body: SupplierCreateIn, claims: AdminClaims, receiving: Receiving
) -> SupplierOut:
    return supplier_out(
        await receiving.create_supplier(claims.store_id, body.name, body.phone, body.note)
    )


@suppliers_router.patch("/{supplier_id}", response_model=SupplierOut)
async def update_supplier(
    supplier_id: UUID, body: SupplierUpdateIn, claims: AdminClaims, receiving: Receiving
) -> SupplierOut:
    name = given(body, "name", body.name)
    active = given(body, "active", body.active)
    updated = await receiving.update_supplier(
        claims.store_id,
        str(supplier_id),
        UNSET if name is None else name,
        given(body, "phone", body.phone),
        given(body, "note", body.note),
        UNSET if active is None else active,
    )
    return supplier_out(updated)


@receipts_router.get("", response_model=ReceiptPageOut)
async def list_receipts(
    claims: AdminClaims,
    receiving: Receiving,
    status: ReceiptStatus | None = None,
    supplier_id: UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[str | None, Query(max_length=32)] = None,
) -> ReceiptPageOut:
    page = await receiving.list_receipts(
        claims.store_id,
        status,
        str(supplier_id) if supplier_id else None,
        date_from,
        date_to,
        limit,
        cursor,
    )
    return ReceiptPageOut(
        items=[ReceiptOut(**receipt_fields(r, t.total, t.line_count)) for r, t in page.items],
        next_cursor=page.next_cursor,
    )


@receipts_router.post("", response_model=ReceiptDetailOut, status_code=201)
async def create_receipt(
    body: ReceiptCreateIn, claims: AdminClaims, receiving: Receiving
) -> ReceiptDetailOut:
    view = await receiving.create_receipt(
        claims.store_id,
        claims.user_id,
        str(body.supplier_id) if body.supplier_id else None,
        body.note,
    )
    return detail_out(view)


@receipts_router.get("/{receipt_id}", response_model=ReceiptDetailOut)
async def get_receipt(
    receipt_id: UUID, claims: AdminClaims, receiving: Receiving
) -> ReceiptDetailOut:
    return detail_out(await receiving.view(claims.store_id, str(receipt_id)))


@receipts_router.patch("/{receipt_id}", response_model=ReceiptDetailOut)
async def update_receipt(
    receipt_id: UUID, body: ReceiptUpdateIn, claims: AdminClaims, receiving: Receiving
) -> ReceiptDetailOut:
    view = await receiving.update_receipt(
        claims.store_id,
        str(receipt_id),
        given_id(body, "supplier_id", body.supplier_id),
        given(body, "note", body.note),
    )
    return detail_out(view)


@receipts_router.delete("/{receipt_id}", status_code=204)
async def delete_receipt(receipt_id: UUID, claims: AdminClaims, receiving: Receiving) -> Response:
    await receiving.delete_receipt(claims.store_id, str(receipt_id))
    return Response(status_code=204)


@receipts_router.post("/{receipt_id}/lines", response_model=ReceiptDetailOut, status_code=201)
async def add_line(
    receipt_id: UUID, body: LineCreateIn, claims: AdminClaims, receiving: Receiving
) -> ReceiptDetailOut:
    view = await receiving.add_line(
        claims.store_id,
        str(receipt_id),
        str(body.product_id),
        body.qty,
        body.unit_cost,
        body.expiry_date,
    )
    return detail_out(view)


@receipts_router.patch("/{receipt_id}/lines/{line_id}", response_model=ReceiptDetailOut)
async def update_line(
    receipt_id: UUID,
    line_id: UUID,
    body: LineUpdateIn,
    claims: AdminClaims,
    receiving: Receiving,
) -> ReceiptDetailOut:
    qty = given(body, "qty", body.qty)
    cost = given(body, "unit_cost", body.unit_cost)
    view = await receiving.update_line(
        claims.store_id,
        str(receipt_id),
        str(line_id),
        UNSET if qty is None else qty,
        UNSET if cost is None else cost,
        given(body, "expiry_date", body.expiry_date),
    )
    return detail_out(view)


@receipts_router.delete("/{receipt_id}/lines/{line_id}", response_model=ReceiptDetailOut)
async def remove_line(
    receipt_id: UUID, line_id: UUID, claims: AdminClaims, receiving: Receiving
) -> ReceiptDetailOut:
    return detail_out(await receiving.remove_line(claims.store_id, str(receipt_id), str(line_id)))


@receipts_router.post("/{receipt_id}/post", response_model=ReceiptDetailOut)
async def post_receipt(
    receipt_id: UUID, claims: AdminClaims, receiving: Receiving
) -> ReceiptDetailOut:
    return detail_out(await receiving.post(claims.store_id, str(receipt_id), claims.user_id))


@receipts_router.post("/{receipt_id}/reverse", response_model=ReceiptDetailOut, status_code=201)
async def reverse_receipt(
    receipt_id: UUID, body: ReverseIn, claims: AdminClaims, receiving: Receiving
) -> ReceiptDetailOut:
    view = await receiving.reverse(claims.store_id, str(receipt_id), body.reason, claims.user_id)
    return detail_out(view)
