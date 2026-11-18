from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.inventory.entities import (
    Stocktake,
    StocktakeLine,
    StocktakeScope,
    StocktakeStatus,
)
from app.core.inventory.errors import StocktakeAlreadyOpen, StocktakeQtyInvalid
from app.infra.db.models import CategoryRow, ProductRow, StocktakeLineRow, StocktakeRow

STOCKTAKE_CONSTRAINT_ERRORS = {
    "uq_stocktakes_store_id_counting": lambda: StocktakeAlreadyOpen(),
    "ck_stocktake_lines_counted_not_negative": lambda: StocktakeQtyInvalid(
        fields={"counted": "must_not_be_negative"}
    ),
}


@contextmanager
def stocktake_constraints() -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        for constraint, error in STOCKTAKE_CONSTRAINT_ERRORS.items():
            if constraint in str(exc.orig):
                raise error() from exc
        raise


def to_stocktake(row: StocktakeRow) -> Stocktake:
    return Stocktake(
        id=row.id,
        store_id=row.store_id,
        number=row.number,
        scope=StocktakeScope(row.scope),
        category_id=row.category_id,
        category_name=row.category_name,
        status=StocktakeStatus(row.status),
        started_at=row.started_at,
        started_by=row.started_by,
        note=row.note,
        posted_at=row.posted_at,
        posted_by=row.posted_by,
    )


def to_line(row: StocktakeLineRow, product: ProductRow | None = None) -> StocktakeLine:
    line = StocktakeLine(
        id=row.id,
        store_id=row.store_id,
        stocktake_id=row.stocktake_id,
        product_id=row.product_id,
        expected=row.expected,
        counted=row.counted,
        counted_at=row.counted_at,
        counted_by=row.counted_by,
        on_hand_at_count=row.on_hand_at_count,
        applied_difference=row.applied_difference,
        applied_value=row.applied_value,
    )
    if product is not None:
        line.name_uz = product.name_uz
        line.name_ru = product.name_ru
        line.unit = product.unit
        line.step = product.step
        line.is_weighed = product.is_weighed
        line.last_cost = product.last_cost
    return line


class SqlStocktakeRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock_store_stocktakes(self, store_id: str) -> None:
        # AI-CONTEXT: advisory lock; FOR UPDATE on stores deadlocks against FK key-share locks.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"stocktake:{store_id}"},
        )

    async def open_stocktake(self, store_id: str) -> Stocktake | None:
        row = await self.session.scalar(
            select(StocktakeRow)
            .where(StocktakeRow.store_id == store_id, StocktakeRow.status == "counting")
            .execution_options(populate_existing=True)
        )
        return to_stocktake(row) if row else None

    async def category_name(self, store_id: str, category_id: str) -> str | None:
        return await self.session.scalar(
            select(CategoryRow.name_uz).where(
                CategoryRow.store_id == store_id, CategoryRow.id == category_id
            )
        )

    async def scope_products(self, store_id: str, category_id: str | None) -> list[str]:
        query = select(ProductRow.id).where(
            ProductRow.store_id == store_id, ProductRow.active.is_(True)
        )
        if category_id is not None:
            tree = (
                select(CategoryRow.id)
                .where(CategoryRow.store_id == store_id, CategoryRow.id == category_id)
                .cte("tree", recursive=True)
            )
            tree = tree.union_all(
                select(CategoryRow.id).where(
                    CategoryRow.store_id == store_id, CategoryRow.parent_id == tree.c.id
                )
            )
            query = query.where(ProductRow.category_id.in_(select(tree.c.id)))
        return list(await self.session.scalars(query.order_by(ProductRow.id)))

    async def next_number(self, store_id: str) -> int:
        current = await self.session.scalar(
            select(func.coalesce(func.max(StocktakeRow.number), 0)).where(
                StocktakeRow.store_id == store_id
            )
        )
        return int(current) + 1

    async def add(self, stocktake: Stocktake, lines: Sequence[StocktakeLine]) -> None:
        with stocktake_constraints():
            self.session.add(
                StocktakeRow(
                    id=stocktake.id,
                    store_id=stocktake.store_id,
                    number=stocktake.number,
                    scope=str(stocktake.scope),
                    category_id=stocktake.category_id,
                    category_name=stocktake.category_name,
                    status=str(stocktake.status),
                    note=stocktake.note,
                    started_at=stocktake.started_at,
                    started_by=stocktake.started_by,
                )
            )
            await self.session.flush()
            for line in lines:
                self.session.add(
                    StocktakeLineRow(
                        id=line.id,
                        store_id=line.store_id,
                        stocktake_id=line.stocktake_id,
                        product_id=line.product_id,
                        expected=line.expected,
                    )
                )
            await self.session.flush()

    async def get(self, store_id: str, stocktake_id: str, lock: bool = False) -> Stocktake | None:
        query = select(StocktakeRow).where(
            StocktakeRow.store_id == store_id, StocktakeRow.id == stocktake_id
        )
        if lock:
            query = query.with_for_update()
        row = await self.session.scalar(query.execution_options(populate_existing=True))
        return to_stocktake(row) if row else None

    async def save(self, stocktake: Stocktake) -> None:
        with stocktake_constraints():
            await self.session.execute(
                update(StocktakeRow)
                .where(StocktakeRow.store_id == stocktake.store_id, StocktakeRow.id == stocktake.id)
                .values(
                    status=str(stocktake.status),
                    posted_at=stocktake.posted_at,
                    posted_by=stocktake.posted_by,
                    updated_at=func.now(),
                )
                .execution_options(synchronize_session=False)
            )

    async def list_page(
        self, store_id: str, before_number: int | None, limit: int
    ) -> list[Stocktake]:
        query = select(StocktakeRow).where(StocktakeRow.store_id == store_id)
        if before_number is not None:
            query = query.where(StocktakeRow.number < before_number)
        rows = list(
            await self.session.scalars(query.order_by(StocktakeRow.number.desc()).limit(limit))
        )
        counts = await self.session.execute(
            select(
                StocktakeLineRow.stocktake_id,
                func.count(),
                func.count(StocktakeLineRow.counted),
            )
            .where(
                StocktakeLineRow.store_id == store_id,
                StocktakeLineRow.stocktake_id.in_([r.id for r in rows]),
            )
            .group_by(StocktakeLineRow.stocktake_id)
        )
        totals = {sid: (total, counted) for sid, total, counted in counts}
        page = []
        for row in rows:
            item = to_stocktake(row)
            item.total_lines, item.counted_lines = totals.get(row.id, (0, 0))
            page.append(item)
        return page

    async def lines(self, store_id: str, stocktake_id: str) -> list[StocktakeLine]:
        rows = await self.session.execute(
            select(StocktakeLineRow, ProductRow)
            .join(ProductRow, ProductRow.id == StocktakeLineRow.product_id)
            .where(
                StocktakeLineRow.store_id == store_id,
                StocktakeLineRow.stocktake_id == stocktake_id,
            )
            .order_by(ProductRow.name_uz, StocktakeLineRow.id)
            .execution_options(populate_existing=True)
        )
        return [to_line(line, product) for line, product in rows]

    async def line(
        self, store_id: str, stocktake_id: str, product_id: str, lock: bool = False
    ) -> StocktakeLine | None:
        query = select(StocktakeLineRow).where(
            StocktakeLineRow.store_id == store_id,
            StocktakeLineRow.stocktake_id == stocktake_id,
            StocktakeLineRow.product_id == product_id,
        )
        if lock:
            query = query.with_for_update()
        row = await self.session.scalar(query.execution_options(populate_existing=True))
        if row is None:
            return None
        product = await self.session.get(ProductRow, row.product_id)
        return to_line(row, product)

    async def save_line(self, line: StocktakeLine) -> None:
        with stocktake_constraints():
            await self.session.execute(
                update(StocktakeLineRow)
                .where(StocktakeLineRow.store_id == line.store_id, StocktakeLineRow.id == line.id)
                .values(
                    counted=line.counted,
                    counted_at=line.counted_at,
                    counted_by=line.counted_by,
                    on_hand_at_count=line.on_hand_at_count,
                    applied_difference=line.applied_difference,
                    applied_value=line.applied_value,
                    updated_at=func.now(),
                )
                .execution_options(synchronize_session=False)
            )
