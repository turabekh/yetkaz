from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.entities import (
    ZERO,
    MovementDraft,
    MovementType,
    Stocktake,
    StocktakeLine,
    StocktakeScope,
    StocktakeStatus,
)
from app.core.inventory.errors import (
    InventoryQuantityInvalid,
    StocktakeAlreadyOpen,
    StocktakeCategoryNotFound,
    StocktakeEmptyScope,
    StocktakeInvalidCursor,
    StocktakeNegativeResult,
    StocktakeNotCounting,
    StocktakeNotFound,
    StocktakeProductOutOfScope,
    StocktakeQtyInvalid,
    StocktakeScopeInvalid,
)
from app.core.inventory.ports import StocktakeRepo
from app.core.inventory.service import InventoryService, quantise

REF_TYPE = "stocktake"
MAX_NOTE = 500


def clean_qty(value: Decimal | int | str, allow_zero: bool = True) -> Decimal:
    try:
        qty = quantise(value)
    except InventoryQuantityInvalid as exc:
        raise StocktakeQtyInvalid(fields={"counted": "invalid"}) from exc
    if not allow_zero and qty == 0:
        raise StocktakeQtyInvalid(fields={"delta": "must_not_be_zero"})
    return qty


def value_impact(difference: Decimal, last_cost: int | None) -> int | None:
    if last_cost is None:
        return None
    return int((difference * last_cost).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class ReviewLine:
    line: StocktakeLine
    on_hand: Decimal
    since_start: Decimal
    difference: Decimal | None
    value_impact: int | None


@dataclass(frozen=True)
class ReviewSummary:
    total_lines: int
    counted_lines: int
    uncounted_lines: int
    changed_lines: int
    lines_without_cost: int
    value_up: int
    value_down: int
    value_net: int


@dataclass(frozen=True)
class StocktakeReview:
    stocktake: Stocktake
    lines: list[ReviewLine]
    summary: ReviewSummary


@dataclass(frozen=True)
class StocktakePage:
    items: list[Stocktake]
    next_cursor: str | None


def review_line(line: StocktakeLine, on_hand: Decimal) -> ReviewLine:
    since = on_hand - line.expected
    if line.counted is None:
        return ReviewLine(line, on_hand, since, None, None)
    if line.applied_difference is not None:
        return ReviewLine(line, on_hand, since, line.applied_difference, line.applied_value)
    base = line.expected if line.on_hand_at_count is None else line.on_hand_at_count
    difference = line.counted - base
    return ReviewLine(line, on_hand, since, difference, value_impact(difference, line.last_cost))


def summarise(lines: list[ReviewLine]) -> ReviewSummary:
    impacts = [r.value_impact for r in lines if r.value_impact is not None]
    up = sum(v for v in impacts if v > 0)
    down = sum(v for v in impacts if v < 0)
    counted = sum(r.line.counted is not None for r in lines)
    return ReviewSummary(
        total_lines=len(lines),
        counted_lines=counted,
        uncounted_lines=len(lines) - counted,
        changed_lines=sum(bool(r.difference) for r in lines),
        lines_without_cost=sum(
            r.line.counted is not None and r.line.last_cost is None for r in lines
        ),
        value_up=up,
        value_down=down,
        value_net=up + down,
    )


@dataclass
class StocktakeService:
    repo: StocktakeRepo
    inventory: InventoryService
    audit: AuditService
    clock: Clock

    async def start(
        self,
        store_id: str,
        actor_id: str | None,
        scope: StocktakeScope | str,
        category_id: str | None = None,
        note: str | None = None,
    ) -> StocktakeReview:
        try:
            kind = StocktakeScope(scope)
        except ValueError as exc:
            raise StocktakeScopeInvalid(fields={"scope": "invalid"}) from exc
        if (kind is StocktakeScope.CATEGORY) != (category_id is not None):
            raise StocktakeScopeInvalid(fields={"category_id": "invalid"})
        text = " ".join(note.split())[:MAX_NOTE] if note else None
        await self.repo.lock_store_stocktakes(store_id)
        if await self.repo.open_stocktake(store_id) is not None:
            raise StocktakeAlreadyOpen()
        category_name = None
        if category_id is not None:
            category_name = await self.repo.category_name(store_id, category_id)
            if category_name is None:
                raise StocktakeCategoryNotFound(fields={"category_id": "not_found"})
        product_ids = await self.repo.scope_products(store_id, category_id)
        if not product_ids:
            raise StocktakeEmptyScope()
        levels = await self.inventory.lock_levels(store_id, product_ids)
        now = self.clock.now()
        stocktake = Stocktake(
            id=new_id(),
            store_id=store_id,
            number=await self.repo.next_number(store_id),
            scope=kind,
            category_id=category_id,
            status=StocktakeStatus.COUNTING,
            started_at=now,
            started_by=actor_id,
            note=text or None,
            category_name=category_name,
        )
        lines = [
            StocktakeLine(new_id(), store_id, stocktake.id, p, levels[p].on_hand)
            for p in sorted(product_ids)
        ]
        await self.repo.add(stocktake, lines)
        await self.audit.record(
            "stocktake.start",
            "stocktake",
            stocktake.id,
            None,
            {
                "number": stocktake.number,
                "scope": str(kind),
                "category_id": category_id,
                "lines": len(lines),
            },
            store_id=store_id,
        )
        return await self.review(store_id, stocktake.id)

    async def require(self, store_id: str, stocktake_id: str, lock: bool = False) -> Stocktake:
        found = await self.repo.get(store_id, stocktake_id, lock)
        if found is None:
            raise StocktakeNotFound()
        return found

    async def require_counting(self, store_id: str, stocktake_id: str) -> Stocktake:
        found = await self.require(store_id, stocktake_id, lock=True)
        if found.status is not StocktakeStatus.COUNTING:
            raise StocktakeNotCounting()
        return found

    async def require_line(
        self, store_id: str, stocktake_id: str, product_id: str
    ) -> StocktakeLine:
        line = await self.repo.line(store_id, stocktake_id, product_id, lock=True)
        if line is None:
            raise StocktakeProductOutOfScope(fields={"product_id": "out_of_scope"})
        return line

    async def set_count(
        self,
        store_id: str,
        actor_id: str | None,
        stocktake_id: str,
        product_id: str,
        counted: Decimal | int | str,
    ) -> ReviewLine:
        qty = clean_qty(counted)
        if qty < 0:
            raise StocktakeQtyInvalid(fields={"counted": "must_not_be_negative"})
        await self.require_counting(store_id, stocktake_id)
        line = await self.require_line(store_id, stocktake_id, product_id)
        return await self.save_count(store_id, actor_id, line, qty, recapture=True)

    async def add_count(
        self,
        store_id: str,
        actor_id: str | None,
        stocktake_id: str,
        product_id: str,
        delta: Decimal | int | str,
    ) -> ReviewLine:
        step = clean_qty(delta, allow_zero=False)
        await self.require_counting(store_id, stocktake_id)
        line = await self.require_line(store_id, stocktake_id, product_id)
        total = (line.counted or ZERO) + step
        if total < 0:
            raise StocktakeQtyInvalid(fields={"delta": "would_go_negative"})
        return await self.save_count(
            store_id, actor_id, line, clean_qty(total), recapture=line.counted is None
        )

    async def save_count(
        self,
        store_id: str,
        actor_id: str | None,
        line: StocktakeLine,
        qty: Decimal,
        recapture: bool,
    ) -> ReviewLine:
        # AI-CONTEXT: on_hand_at_count read under level lock; post adjusts counted minus it.
        level = (await self.inventory.lock_levels(store_id, [line.product_id]))[line.product_id]
        if recapture or line.on_hand_at_count is None:
            line.on_hand_at_count = level.on_hand
        line.counted = qty
        line.counted_at = self.clock.now()
        line.counted_by = actor_id
        await self.repo.save_line(line)
        return review_line(line, level.on_hand)

    async def review(self, store_id: str, stocktake_id: str) -> StocktakeReview:
        stocktake = await self.require(store_id, stocktake_id)
        lines = await self.repo.lines(store_id, stocktake_id)
        levels = await self.inventory.levels_for(store_id, [x.product_id for x in lines])
        rows = [review_line(x, levels[x.product_id].on_hand) for x in lines]
        return StocktakeReview(stocktake, rows, summarise(rows))

    async def post(self, store_id: str, actor_id: str | None, stocktake_id: str) -> StocktakeReview:
        stocktake = await self.require_counting(store_id, stocktake_id)
        all_lines = await self.repo.lines(store_id, stocktake_id)
        counted = [x for x in all_lines if x.counted is not None]
        levels = await self.inventory.lock_levels(store_id, [x.product_id for x in counted])
        reviewed = [review_line(x, levels[x.product_id].on_hand) for x in counted]
        if not await self.inventory.allows_negative(store_id):
            negative = {
                r.line.product_id: "negative"
                for r in reviewed
                if r.difference and r.on_hand + r.difference < 0
            }
            if negative:
                raise StocktakeNegativeResult(fields=negative)
        drafts = [
            MovementDraft(
                product_id=r.line.product_id,
                qty=r.difference,
                type=MovementType.ADJUST,
                ref_type=REF_TYPE,
                ref_id=stocktake.id,
                note=f"stocktake {stocktake.number}",
            )
            for r in reviewed
            if r.difference
        ]
        if drafts:
            await self.inventory.post(store_id, drafts, actor_id)
        for r in reviewed:
            r.line.applied_difference = r.difference
            r.line.applied_value = r.value_impact
            await self.repo.save_line(r.line)
        stocktake.status = StocktakeStatus.POSTED
        stocktake.posted_at = self.clock.now()
        stocktake.posted_by = actor_id
        await self.repo.save(stocktake)
        summary = summarise(reviewed)
        await self.audit.record(
            "stocktake.post",
            "stocktake",
            stocktake.id,
            {"status": "counting"},
            {
                "number": stocktake.number,
                "scope": str(stocktake.scope),
                "lines": len(drafts),
                "counted_lines": summary.counted_lines,
                "value_up": summary.value_up,
                "value_down": summary.value_down,
                "value_impact": summary.value_net,
                "lines_without_cost": summary.lines_without_cost,
                "adjustments": {d.product_id: str(d.qty) for d in drafts},
            },
            store_id=store_id,
        )
        return await self.review(store_id, stocktake_id)

    async def cancel(self, store_id: str, actor_id: str | None, stocktake_id: str) -> Stocktake:
        stocktake = await self.require_counting(store_id, stocktake_id)
        stocktake.status = StocktakeStatus.CANCELLED
        stocktake.posted_at = self.clock.now()
        stocktake.posted_by = actor_id
        await self.repo.save(stocktake)
        await self.audit.record(
            "stocktake.cancel",
            "stocktake",
            stocktake.id,
            {"status": "counting"},
            {"number": stocktake.number, "scope": str(stocktake.scope), "status": "cancelled"},
            store_id=store_id,
        )
        return stocktake

    async def list_stocktakes(
        self, store_id: str, limit: int = 50, cursor: str | None = None
    ) -> StocktakePage:
        before = None
        if cursor is not None:
            if not cursor.isdigit() or not 0 < int(cursor) <= 2**31 - 1:
                raise StocktakeInvalidCursor()
            before = int(cursor)
        rows = await self.repo.list_page(store_id, before, limit + 1)
        page = rows[:limit]
        return StocktakePage(page, str(page[-1].number) if len(rows) > limit else None)
