from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import StockAdjustments, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.inventory.adjustments import StockDocumentResult
from app.core.inventory.entities import (
    StockDocument,
    StockDocumentKind,
    StockLevel,
    WriteoffReason,
)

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
