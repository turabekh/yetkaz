from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import StockAdjustments, StockOverview, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.inventory.adjustments import StockDocumentResult
from app.core.inventory.entities import (
    QTY_PLACES,
    StockDocument,
    StockDocumentKind,
    StockLevel,
    WriteoffReason,
)
from app.core.inventory.overview import HistoryEntry, StockFilter, StockItem, StockSummary

stock_router = APIRouter(prefix="/api/admin/stock", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
MAX_QTY = Decimal("999999999.999")
Qty = Annotated[Decimal, Field(gt=0, le=MAX_QTY, allow_inf_nan=False)]
SignedQty = Annotated[Decimal, Field(ge=-MAX_QTY, le=MAX_QTY, allow_inf_nan=False)]
Note = Annotated[str, Field(max_length=500)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WriteoffIn(Strict):
    product_id: UUID
    qty: Qty
    reason: WriteoffReason
    note: Note | None = None


class AdjustmentIn(Strict):
    product_id: UUID
    qty: SignedQty
    note: Note


class DocumentOut(BaseModel):
    id: str
    kind: str
    product_id: str
    name_uz: str | None
    name_ru: str | None
    unit: str | None
    qty: str
    reason: str | None
    note: str | None
    created_by: str | None
    created_at: datetime | None


class LevelOut(BaseModel):
    product_id: str
    on_hand: str
    reserved: str
    available: str


class DocumentResultOut(BaseModel):
    document: DocumentOut
    level: LevelOut


class DocumentPageOut(BaseModel):
    items: list[DocumentOut]
    next_cursor: str | None


def document_out(d: StockDocument) -> DocumentOut:
    return DocumentOut(
        id=d.id,
        kind=str(d.kind),
        product_id=d.product_id,
        name_uz=d.product.name_uz if d.product else None,
        name_ru=d.product.name_ru if d.product else None,
        unit=d.product.unit if d.product else None,
        qty=str(d.qty),
        reason=str(d.reason) if d.reason else None,
        note=d.note,
        created_by=d.created_by,
        created_at=d.created_at,
    )


def level_out(level: StockLevel) -> LevelOut:
    return LevelOut(
        product_id=level.product_id,
        on_hand=str(level.on_hand),
        reserved=str(level.reserved),
        available=str(level.available),
    )


def result_out(result: StockDocumentResult) -> DocumentResultOut:
    return DocumentResultOut(document=document_out(result.document), level=level_out(result.level))


@stock_router.post("/writeoffs", response_model=DocumentResultOut, status_code=201)
async def write_off(
    body: WriteoffIn, claims: AdminClaims, stock: StockAdjustments
) -> DocumentResultOut:
    result = await stock.write_off(
        claims.store_id, claims.user_id, str(body.product_id), body.qty, body.reason, body.note
    )
    return result_out(result)


@stock_router.post("/adjustments", response_model=DocumentResultOut, status_code=201)
async def adjust(
    body: AdjustmentIn, claims: AdminClaims, stock: StockAdjustments
) -> DocumentResultOut:
    result = await stock.adjust(
        claims.store_id, claims.user_id, str(body.product_id), body.qty, body.note
    )
    return result_out(result)


@stock_router.get("/documents", response_model=DocumentPageOut)
async def list_documents(
    claims: AdminClaims,
    stock: StockAdjustments,
    product_id: UUID | None = None,
    kind: StockDocumentKind | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[UUID | None, Query()] = None,
) -> DocumentPageOut:
    page = await stock.list_documents(
        claims.store_id,
        str(product_id) if product_id else None,
        kind,
        limit,
        str(cursor) if cursor else None,
    )
    return DocumentPageOut(
        items=[document_out(d) for d in page.items], next_cursor=page.next_cursor
    )


@stock_router.get("/levels/{product_id}", response_model=LevelOut)
async def product_level(product_id: UUID, claims: AdminClaims, stock: StockAdjustments) -> LevelOut:
    return level_out(await stock.level(claims.store_id, str(product_id)))


def qty_text(value: Decimal) -> str:
    return str(value.quantize(QTY_PLACES))


class SummaryOut(BaseModel):
    products: int
    low: int
    out: int
    negative: int
    stock_value: int
    products_without_cost: int


class StockItemOut(BaseModel):
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    shelf_location: str | None
    on_hand: str
    reserved: str
    available: str
    threshold: str | None
    effective_threshold: str
    value: int | None
    status: str


class StockPageOut(BaseModel):
    summary: SummaryOut
    items: list[StockItemOut]
    next_cursor: str | None


class HistoryProductOut(BaseModel):
    id: str
    name_uz: str
    name_ru: str
    unit: str
    on_hand: str


class MovementUserOut(BaseModel):
    id: str
    username: str


class MovementDocumentOut(BaseModel):
    kind: str
    id: str | None
    label: str
    link: str | None
    number: int | None
    ref_type: str | None


class MovementOut(BaseModel):
    id: str
    created_at: datetime
    type: str
    qty: str
    balance_after: str
    unit_cost: int | None
    expiry_date: date | None
    note: str | None
    user: MovementUserOut | None
    document: MovementDocumentOut


class HistoryPageOut(BaseModel):
    product: HistoryProductOut
    items: list[MovementOut]
    next_cursor: str | None


def summary_out(s: StockSummary) -> SummaryOut:
    return SummaryOut(
        products=s.products,
        low=s.low,
        out=s.out,
        negative=s.negative,
        stock_value=s.stock_value,
        products_without_cost=s.products_without_cost,
    )


def stock_item_out(item: StockItem) -> StockItemOut:
    row = item.row
    return StockItemOut(
        product_id=row.product_id,
        name_uz=row.name_uz,
        name_ru=row.name_ru,
        unit=row.unit,
        shelf_location=row.shelf_location,
        on_hand=qty_text(row.on_hand),
        reserved=qty_text(row.reserved),
        available=qty_text(row.available),
        threshold=qty_text(row.threshold) if row.threshold is not None else None,
        effective_threshold=qty_text(item.effective_threshold),
        value=item.value,
        status=str(item.status),
    )


def movement_out(entry: HistoryEntry) -> MovementOut:
    row, doc = entry.row, entry.document
    return MovementOut(
        id=row.id,
        created_at=row.created_at,
        type=row.type,
        qty=qty_text(row.qty),
        balance_after=qty_text(row.balance_after),
        unit_cost=row.unit_cost,
        expiry_date=row.expiry_date,
        note=row.note,
        user=MovementUserOut(id=row.user.id, username=row.user.username) if row.user else None,
        document=MovementDocumentOut(
            kind=str(doc.kind),
            id=doc.id,
            label=doc.label,
            link=doc.link,
            number=doc.number,
            ref_type=doc.ref_type,
        ),
    )


@stock_router.get("", response_model=StockPageOut)
async def stock_overview(
    claims: AdminClaims,
    overview: StockOverview,
    filter: StockFilter = StockFilter.ALL,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[str | None, Query(max_length=1200)] = None,
) -> StockPageOut:
    page = await overview.stock(
        claims.store_id, filter, q, str(category_id) if category_id else None, limit, cursor
    )
    return StockPageOut(
        summary=summary_out(page.summary),
        items=[stock_item_out(i) for i in page.items],
        next_cursor=page.next_cursor,
    )


@stock_router.get("/{product_id}/movements", response_model=HistoryPageOut)
async def product_movements(
    product_id: UUID,
    claims: AdminClaims,
    overview: StockOverview,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[str | None, Query(max_length=16)] = None,
) -> HistoryPageOut:
    page = await overview.history(claims.store_id, str(product_id), limit, cursor)
    p = page.product
    return HistoryPageOut(
        product=HistoryProductOut(
            id=p.id, name_uz=p.name_uz, name_ru=p.name_ru, unit=p.unit, on_hand=qty_text(p.on_hand)
        ),
        items=[movement_out(e) for e in page.items],
        next_cursor=page.next_cursor,
    )
