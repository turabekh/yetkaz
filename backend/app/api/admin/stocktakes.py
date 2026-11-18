from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Stocktakes, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.inventory.entities import Stocktake, StocktakeScope
from app.core.inventory.stocktake import ReviewLine, StocktakeReview

stocktakes_router = APIRouter(prefix="/api/admin/stocktakes", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
MAX_QTY = Decimal("999999999.999")
Counted = Annotated[Decimal, Field(ge=0, le=MAX_QTY, allow_inf_nan=False)]
Delta = Annotated[Decimal, Field(ge=-MAX_QTY, le=MAX_QTY, allow_inf_nan=False)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartIn(Strict):
    scope: StocktakeScope
    category_id: UUID | None = None
    note: Annotated[str, Field(max_length=500)] | None = None


class CountIn(Strict):
    counted: Counted


class AddIn(Strict):
    delta: Delta


class StocktakeOut(BaseModel):
    id: str
    number: int
    scope: str
    category_id: str | None
    category_name: str | None
    status: str
    note: str | None
    started_at: datetime
    started_by: str | None
    posted_at: datetime | None
    posted_by: str | None


class LineOut(BaseModel):
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    step: str
    is_weighed: bool
    last_cost: int | None
    expected: str
    on_hand: str
    since_start: str
    counted: str | None
    counted_at: datetime | None
    difference: str | None
    value_impact: int | None


class SummaryOut(BaseModel):
    total_lines: int
    counted_lines: int
    uncounted_lines: int
    changed_lines: int
    lines_without_cost: int
    value_up: int
    value_down: int
    value_net: int


class ReviewOut(BaseModel):
    stocktake: StocktakeOut
    lines: list[LineOut]
    summary: SummaryOut


class StocktakeListItemOut(StocktakeOut):
    counted_lines: int
    total_lines: int


class PageOut(BaseModel):
    items: list[StocktakeListItemOut]
    next_cursor: str | None


def stocktake_out(s: Stocktake) -> StocktakeOut:
    return StocktakeOut(
        id=s.id,
        number=s.number,
        scope=str(s.scope),
        category_id=s.category_id,
        category_name=s.category_name,
        status=str(s.status),
        note=s.note,
        started_at=s.started_at,
        started_by=s.started_by,
        posted_at=s.posted_at,
        posted_by=s.posted_by,
    )


def line_out(r: ReviewLine) -> LineOut:
    return LineOut(
        product_id=r.line.product_id,
        name_uz=r.line.name_uz,
        name_ru=r.line.name_ru,
        unit=r.line.unit,
        step=str(r.line.step),
        is_weighed=r.line.is_weighed,
        last_cost=r.line.last_cost,
        expected=str(r.line.expected),
        on_hand=str(r.on_hand),
        since_start=str(r.since_start),
        counted=str(r.line.counted) if r.line.counted is not None else None,
        counted_at=r.line.counted_at,
        difference=str(r.difference) if r.difference is not None else None,
        value_impact=r.value_impact,
    )


def review_out(review: StocktakeReview) -> ReviewOut:
    s = review.summary
    return ReviewOut(
        stocktake=stocktake_out(review.stocktake),
        lines=[line_out(r) for r in review.lines],
        summary=SummaryOut(**s.__dict__),
    )


@stocktakes_router.post("", response_model=ReviewOut, status_code=201)
async def start(body: StartIn, claims: AdminClaims, stocktakes: Stocktakes) -> ReviewOut:
    review = await stocktakes.start(
        claims.store_id,
        claims.user_id,
        body.scope,
        str(body.category_id) if body.category_id else None,
        body.note,
    )
    return review_out(review)


@stocktakes_router.get("", response_model=PageOut)
async def list_stocktakes(
    claims: AdminClaims,
    stocktakes: Stocktakes,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[str | None, Query(max_length=12)] = None,
) -> PageOut:
    page = await stocktakes.list_stocktakes(claims.store_id, limit, cursor)
    items = [
        StocktakeListItemOut(
            **stocktake_out(s).model_dump(),
            counted_lines=s.counted_lines or 0,
            total_lines=s.total_lines or 0,
        )
        for s in page.items
    ]
    return PageOut(items=items, next_cursor=page.next_cursor)


@stocktakes_router.get("/{stocktake_id}", response_model=ReviewOut)
async def review(stocktake_id: UUID, claims: AdminClaims, stocktakes: Stocktakes) -> ReviewOut:
    return review_out(await stocktakes.review(claims.store_id, str(stocktake_id)))


@stocktakes_router.put("/{stocktake_id}/lines/{product_id}", response_model=LineOut)
async def set_count(
    stocktake_id: UUID,
    product_id: UUID,
    body: CountIn,
    claims: AdminClaims,
    stocktakes: Stocktakes,
) -> LineOut:
    row = await stocktakes.set_count(
        claims.store_id, claims.user_id, str(stocktake_id), str(product_id), body.counted
    )
    return line_out(row)


@stocktakes_router.post("/{stocktake_id}/lines/{product_id}/add", response_model=LineOut)
async def add_count(
    stocktake_id: UUID,
    product_id: UUID,
    body: AddIn,
    claims: AdminClaims,
    stocktakes: Stocktakes,
) -> LineOut:
    row = await stocktakes.add_count(
        claims.store_id, claims.user_id, str(stocktake_id), str(product_id), body.delta
    )
    return line_out(row)


@stocktakes_router.post("/{stocktake_id}/post", response_model=ReviewOut)
async def post(stocktake_id: UUID, claims: AdminClaims, stocktakes: Stocktakes) -> ReviewOut:
    return review_out(await stocktakes.post(claims.store_id, claims.user_id, str(stocktake_id)))


@stocktakes_router.post("/{stocktake_id}/cancel", response_model=StocktakeOut)
async def cancel(stocktake_id: UUID, claims: AdminClaims, stocktakes: Stocktakes) -> StocktakeOut:
    return stocktake_out(
        await stocktakes.cancel(claims.store_id, claims.user_id, str(stocktake_id))
    )
