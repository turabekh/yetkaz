from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, exists, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.inventory.entities import ZERO
from app.core.inventory.overview import (
    HistoryProduct,
    HistoryRow,
    MovementUser,
    StockFilter,
    StockQuery,
    StockRow,
    StockStatus,
    StockSummary,
)
from app.infra.db.models import (
    ProductBarcodeRow,
    ProductRow,
    ReceiptRow,
    StockLevelRow,
    StockMovementRow,
    StocktakeRow,
    UserRow,
)
from app.infra.db.repos.catalog import escape_like


def stock_columns(low_default: Decimal) -> tuple[Any, Any, Any]:
    on_hand = func.coalesce(StockLevelRow.on_hand, ZERO)
    reserved = func.coalesce(StockLevelRow.reserved, ZERO)
    available = on_hand - reserved
    threshold = func.coalesce(ProductRow.low_stock_threshold, literal(low_default))
    status = case(
        (on_hand < 0, StockStatus.NEGATIVE.value),
        (available <= 0, StockStatus.OUT.value),
        (available <= threshold, StockStatus.LOW.value),
        else_=StockStatus.IN.value,
    )
    return on_hand, reserved, status


def level_join(store_id: str) -> Any:
    return and_(
        StockLevelRow.store_id == store_id,
        StockLevelRow.product_id == ProductRow.id,
    )


class SqlStockOverviewRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def summary(self, store_id: str, low_default: Decimal) -> StockSummary:
        on_hand, _, status = stock_columns(low_default)
        value = func.round(func.greatest(on_hand, 0) * ProductRow.last_cost)
        row = (
            await self.session.execute(
                select(
                    func.count(),
                    func.count().filter(status == StockStatus.LOW.value),
                    func.count().filter(status == StockStatus.OUT.value),
                    func.count().filter(status == StockStatus.NEGATIVE.value),
                    func.coalesce(func.sum(value), 0),
                    func.count().filter(ProductRow.last_cost.is_(None)),
                )
                .select_from(ProductRow)
                .outerjoin(StockLevelRow, level_join(store_id))
                .where(ProductRow.store_id == store_id, ProductRow.active.is_(True))
            )
        ).one()
        return StockSummary(
            int(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4]), int(row[5])
        )

    async def page(
        self,
        store_id: str,
        query: StockQuery,
        low_default: Decimal,
        after: tuple[str, str] | None,
        limit: int,
    ) -> list[StockRow]:
        on_hand, reserved, status = stock_columns(low_default)
        statement = (
            select(
                ProductRow.id,
                ProductRow.name_uz,
                ProductRow.name_ru,
                ProductRow.unit,
                ProductRow.shelf_location,
                on_hand.label("on_hand"),
                reserved.label("reserved"),
                ProductRow.low_stock_threshold,
                ProductRow.last_cost,
            )
            .select_from(ProductRow)
            .outerjoin(StockLevelRow, level_join(store_id))
            .where(ProductRow.store_id == store_id, ProductRow.active.is_(True))
        )
        if query.filter != StockFilter.ALL:
            statement = statement.where(status == query.filter.value)
        words = [
            ProductRow.search_text.ilike(f"%{escape_like(word)}%", escape="\\")
            for word in query.words
        ]
        if query.barcode is not None and words:
            coded = exists().where(
                ProductBarcodeRow.store_id == store_id,
                ProductBarcodeRow.product_id == ProductRow.id,
                ProductBarcodeRow.code == query.barcode,
            )
            statement = statement.where(or_(and_(*words), coded))
        else:
            statement = statement.where(*words)
        if query.category_id is not None:
            statement = statement.where(ProductRow.category_id == query.category_id)
        if after is not None:
            statement = statement.where(
                or_(
                    ProductRow.name_uz > after[0],
                    and_(ProductRow.name_uz == after[0], ProductRow.id > after[1]),
                )
            )
        rows = await self.session.execute(
            statement.order_by(ProductRow.name_uz, ProductRow.id).limit(limit)
        )
        return [
            StockRow(
                product_id=r.id,
                name_uz=r.name_uz,
                name_ru=r.name_ru,
                unit=r.unit,
                shelf_location=r.shelf_location,
                on_hand=Decimal(r.on_hand),
                reserved=Decimal(r.reserved),
                threshold=r.low_stock_threshold,
                last_cost=r.last_cost,
            )
            for r in rows
        ]

    async def history_product(self, store_id: str, product_id: str) -> HistoryProduct | None:
        row = (
            await self.session.execute(
                select(
                    ProductRow.id,
                    ProductRow.name_uz,
                    ProductRow.name_ru,
                    ProductRow.unit,
                    func.coalesce(StockLevelRow.on_hand, ZERO).label("on_hand"),
                )
                .select_from(ProductRow)
                .outerjoin(StockLevelRow, level_join(store_id))
                .where(ProductRow.store_id == store_id, ProductRow.id == product_id)
            )
        ).first()
        if row is None:
            return None
        return HistoryProduct(row.id, row.name_uz, row.name_ru, row.unit, Decimal(row.on_hand))

    async def history(
        self, store_id: str, product_id: str, before_seq: int | None, limit: int
    ) -> list[HistoryRow]:
        m = StockMovementRow
        ledger = (
            select(
                m.id,
                m.seq,
                m.created_at,
                m.type,
                m.qty,
                m.unit_cost,
                m.expiry_date,
                m.note,
                m.user_id,
                m.ref_type,
                m.ref_id,
                func.sum(m.qty).over(order_by=m.seq).label("balance_after"),
            )
            .where(m.store_id == store_id, m.product_id == product_id)
            .subquery()
        )
        receipt_number = (
            select(ReceiptRow.number)
            .where(ReceiptRow.store_id == store_id, ReceiptRow.id == ledger.c.ref_id)
            .scalar_subquery()
        )
        stocktake_number = (
            select(StocktakeRow.number)
            .where(StocktakeRow.store_id == store_id, StocktakeRow.id == ledger.c.ref_id)
            .scalar_subquery()
        )
        number = case(
            (ledger.c.ref_type.in_(["receipt", "receipt_reversal"]), receipt_number),
            (ledger.c.ref_type == "stocktake", stocktake_number),
            else_=None,
        )
        statement = (
            select(ledger, UserRow.username, number.label("ref_number"))
            .outerjoin(UserRow, UserRow.id == ledger.c.user_id)
            .order_by(ledger.c.seq.desc())
            .limit(limit)
        )
        if before_seq is not None:
            statement = statement.where(ledger.c.seq < before_seq)
        rows = await self.session.execute(statement)
        return [
            HistoryRow(
                id=r.id,
                seq=r.seq,
                created_at=r.created_at,
                type=r.type,
                qty=r.qty,
                balance_after=Decimal(r.balance_after),
                unit_cost=r.unit_cost,
                expiry_date=r.expiry_date,
                note=r.note,
                user=MovementUser(r.user_id, r.username) if r.user_id and r.username else None,
                ref_type=r.ref_type,
                ref_id=r.ref_id,
                ref_number=r.ref_number,
            )
            for r in rows
        ]
