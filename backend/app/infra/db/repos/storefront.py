from collections.abc import Collection
from decimal import Decimal

from sqlalchemy import Numeric, and_, case, cast, func, literal, select, tuple_
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.catalog.entities import Product, ProductPhoto
from app.core.catalog.storefront import ShelfCursor
from app.infra.db.models import ProductPhotoRow, ProductRow, StockLevelRow
from app.infra.db.repos.catalog import photo_from_row, product_from_row


class SqlStorefrontRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def active_counts(self, store_id: str) -> dict[str, int]:
        rows = await self.session.execute(
            select(ProductRow.category_id, func.count())
            .where(
                ProductRow.store_id == store_id,
                ProductRow.active.is_(True),
                ProductRow.category_id.is_not(None),
            )
            .group_by(ProductRow.category_id)
        )
        return {str(category_id): int(count) for category_id, count in rows.all()}

    async def category_photos(self, store_id: str) -> dict[str, ProductPhoto]:
        rows = await self.session.execute(
            select(ProductRow.category_id, ProductPhotoRow)
            .join(ProductRow, ProductRow.id == ProductPhotoRow.product_id)
            .where(
                ProductPhotoRow.store_id == store_id,
                ProductRow.store_id == store_id,
                ProductRow.active.is_(True),
                ProductRow.category_id.is_not(None),
            )
            .order_by(
                ProductRow.category_id,
                ProductRow.name_uz,
                ProductRow.id,
                ProductPhotoRow.sort,
                ProductPhotoRow.id,
            )
            .ext(distinct_on(ProductRow.category_id))
        )
        return {category_id: photo_from_row(row) for category_id, row in rows.all()}

    async def shelf(
        self,
        store_id: str,
        category_ids: Collection[str],
        low_default: Decimal,
        include_out: bool,
        after: ShelfCursor | None,
        limit: int,
    ) -> list[tuple[Product, int]]:
        available = func.coalesce(StockLevelRow.on_hand - StockLevelRow.reserved, 0)
        threshold = func.coalesce(
            ProductRow.low_stock_threshold, cast(literal(low_default), Numeric(12, 3))
        )
        rank = case((available <= 0, 2), (available <= threshold, 1), else_=0)
        query = (
            select(ProductRow, rank.label("rank"))
            .outerjoin(
                StockLevelRow,
                and_(
                    StockLevelRow.store_id == ProductRow.store_id,
                    StockLevelRow.product_id == ProductRow.id,
                ),
            )
            .where(
                ProductRow.store_id == store_id,
                ProductRow.active.is_(True),
                ProductRow.category_id.in_(list(category_ids)),
            )
        )
        if not include_out:
            query = query.where(rank < 2)
        if after is not None:
            query = query.where(
                tuple_(rank, ProductRow.name_uz, ProductRow.id)
                > tuple_(
                    literal(after.rank),
                    literal(after.name_uz, ProductRow.name_uz.type),
                    literal(after.id, ProductRow.id.type),
                )
            )
        query = query.order_by(rank, ProductRow.name_uz, ProductRow.id).limit(limit)
        rows = await self.session.execute(query)
        return [(product_from_row(row), int(r)) for row, r in rows.all()]
