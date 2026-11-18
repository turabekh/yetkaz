from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.inventory.entities import ZERO
from app.core.reports.entities import (
    CategoryRow,
    ProductInfo,
    ProductSalesRow,
    SalesAggregate,
    SlowFact,
    TopOrder,
    ValuationFact,
)
from app.core.timezone import STORE_TIME_ZONE
from app.infra.db.models import CategoryRow as CategoryModel
from app.infra.db.models import ProductRow, SaleLineRow, SaleRow, StockLevelRow

COMPLETED = "completed"


def aggregate_columns() -> list[Any]:
    line_cost = func.round(SaleLineRow.qty * SaleLineRow.unit_cost)
    return [
        func.coalesce(func.sum(SaleLineRow.line_total), 0).label("revenue"),
        func.coalesce(func.sum(line_cost).filter(SaleLineRow.unit_cost.is_not(None)), 0).label(
            "cost"
        ),
        func.count(SaleLineRow.id).label("lines"),
        func.count(SaleLineRow.id).filter(SaleLineRow.unit_cost.is_(None)).label("missing"),
        func.coalesce(func.sum(SaleLineRow.qty), ZERO).label("qty"),
        func.count(func.distinct(SaleLineRow.sale_id)).label("sales_count"),
    ]


def aggregate(row: Any) -> SalesAggregate:
    return SalesAggregate(
        int(row.revenue),
        int(row.cost),
        int(row.lines),
        int(row.missing),
        Decimal(row.qty),
        int(row.sales_count),
    )


def facts(store_id: str, start_at: datetime, end_at: datetime) -> Any:
    return (
        select()
        .select_from(SaleLineRow)
        .join(
            SaleRow,
            and_(SaleRow.id == SaleLineRow.sale_id, SaleRow.store_id == store_id),
        )
        .where(
            SaleLineRow.store_id == store_id,
            SaleRow.status == COMPLETED,
            SaleRow.completed_at >= start_at,
            SaleRow.completed_at < end_at,
        )
    )


def product_info(r: Any) -> ProductInfo:
    return ProductInfo(r.id, r.name_uz, r.name_ru, r.unit)


class SqlReportsRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def by_day(
        self, store_id: str, start_at: datetime, end_at: datetime
    ) -> dict[date, SalesAggregate]:
        day = func.date(func.timezone(STORE_TIME_ZONE.key, SaleRow.completed_at)).label("day")
        statement = (
            facts(store_id, start_at, end_at).add_columns(day, *aggregate_columns()).group_by(day)
        )
        rows = await self.session.execute(statement)
        return {r.day: aggregate(r) for r in rows}

    async def by_category(
        self, store_id: str, start_at: datetime, end_at: datetime
    ) -> list[CategoryRow]:
        c = CategoryModel
        roots = (
            select(c.id.label("id"), c.id.label("root_id"))
            .where(c.store_id == store_id, c.parent_id.is_(None))
            .cte("category_roots", recursive=True)
        )
        child = aliased(CategoryModel)
        roots = roots.union_all(
            select(child.id, roots.c.root_id).where(
                child.store_id == store_id, child.parent_id == roots.c.id
            )
        )
        root = aliased(CategoryModel)
        revenue = func.coalesce(func.sum(SaleLineRow.line_total), 0)
        statement = (
            facts(store_id, start_at, end_at)
            .add_columns(root.id, root.name_uz, root.name_ru, *aggregate_columns())
            .join(
                ProductRow,
                and_(ProductRow.id == SaleLineRow.product_id, ProductRow.store_id == store_id),
            )
            .outerjoin(roots, roots.c.id == ProductRow.category_id)
            .outerjoin(root, root.id == roots.c.root_id)
            .group_by(root.id, root.name_uz, root.name_ru)
            .order_by(revenue.desc(), root.name_uz.asc().nulls_last())
        )
        rows = await self.session.execute(statement)
        return [CategoryRow(r.id, r.name_uz, r.name_ru, aggregate(r)) for r in rows]

    async def by_product(
        self,
        store_id: str,
        start_at: datetime,
        end_at: datetime,
        order: TopOrder,
        offset: int,
        limit: int | None,
    ) -> list[ProductSalesRow]:
        revenue = func.coalesce(func.sum(SaleLineRow.line_total), 0)
        qty = func.coalesce(func.sum(SaleLineRow.qty), ZERO)
        keys = (
            [revenue.desc(), qty.desc()]
            if order == TopOrder.REVENUE
            else [qty.desc(), revenue.desc()]
        )
        statement = (
            facts(store_id, start_at, end_at)
            .add_columns(
                ProductRow.id,
                ProductRow.name_uz,
                ProductRow.name_ru,
                ProductRow.unit,
                *aggregate_columns(),
            )
            .join(
                ProductRow,
                and_(ProductRow.id == SaleLineRow.product_id, ProductRow.store_id == store_id),
            )
            .group_by(ProductRow.id, ProductRow.name_uz, ProductRow.name_ru, ProductRow.unit)
            .order_by(*keys, ProductRow.name_uz, ProductRow.id)
            .offset(offset)
        )
        if limit is not None:
            statement = statement.limit(limit)
        rows = await self.session.execute(statement)
        return [ProductSalesRow(product_info(r), aggregate(r)) for r in rows]

    async def totals(self, store_id: str, start_at: datetime, end_at: datetime) -> SalesAggregate:
        row = (
            await self.session.execute(
                facts(store_id, start_at, end_at).add_columns(*aggregate_columns())
            )
        ).one()
        return aggregate(row)

    async def slow_movers(
        self, store_id: str, start_at: datetime, end_at: datetime, limit: int
    ) -> list[SlowFact]:
        sold = (
            facts(store_id, start_at, end_at)
            .add_columns(
                SaleLineRow.product_id.label("product_id"),
                func.sum(SaleLineRow.qty).label("sold_qty"),
            )
            .group_by(SaleLineRow.product_id)
            .subquery()
        )
        last = (
            select(
                SaleLineRow.product_id.label("product_id"),
                func.max(SaleRow.completed_at).label("last_sold_at"),
            )
            .join(SaleRow, and_(SaleRow.id == SaleLineRow.sale_id, SaleRow.store_id == store_id))
            .where(SaleLineRow.store_id == store_id, SaleRow.status == COMPLETED)
            .group_by(SaleLineRow.product_id)
            .subquery()
        )
        sold_qty = func.coalesce(sold.c.sold_qty, ZERO)
        statement = (
            select(
                ProductRow.id,
                ProductRow.name_uz,
                ProductRow.name_ru,
                ProductRow.unit,
                StockLevelRow.on_hand,
                sold_qty.label("sold_qty"),
                last.c.last_sold_at,
            )
            .select_from(ProductRow)
            .join(
                StockLevelRow,
                and_(
                    StockLevelRow.store_id == store_id,
                    StockLevelRow.product_id == ProductRow.id,
                ),
            )
            .outerjoin(sold, sold.c.product_id == ProductRow.id)
            .outerjoin(last, last.c.product_id == ProductRow.id)
            .where(
                ProductRow.store_id == store_id,
                ProductRow.active.is_(True),
                StockLevelRow.on_hand > 0,
            )
            .order_by(
                sold_qty.asc(),
                last.c.last_sold_at.asc().nulls_first(),
                ProductRow.name_uz,
                ProductRow.id,
            )
            .limit(limit)
        )
        rows = await self.session.execute(statement)
        return [
            SlowFact(product_info(r), Decimal(r.on_hand), Decimal(r.sold_qty), r.last_sold_at)
            for r in rows
        ]

    async def valuation(self, store_id: str) -> list[ValuationFact]:
        c = CategoryModel
        statement = (
            select(
                ProductRow.id,
                ProductRow.name_uz,
                ProductRow.name_ru,
                ProductRow.unit,
                ProductRow.last_cost,
                StockLevelRow.on_hand,
                c.id.label("category_id"),
                c.name_uz.label("category_name_uz"),
                c.name_ru.label("category_name_ru"),
            )
            .select_from(ProductRow)
            .join(
                StockLevelRow,
                and_(
                    StockLevelRow.store_id == store_id,
                    StockLevelRow.product_id == ProductRow.id,
                ),
            )
            .outerjoin(c, and_(c.id == ProductRow.category_id, c.store_id == store_id))
            .where(
                ProductRow.store_id == store_id,
                ProductRow.active.is_(True),
                StockLevelRow.on_hand != 0,
            )
            .order_by(ProductRow.name_uz, ProductRow.id)
        )
        rows = await self.session.execute(statement)
        return [
            ValuationFact(
                product_info(r),
                r.category_id,
                r.category_name_uz,
                r.category_name_ru,
                Decimal(r.on_hand),
                r.last_cost,
            )
            for r in rows
        ]
