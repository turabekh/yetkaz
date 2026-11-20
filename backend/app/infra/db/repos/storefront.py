from collections.abc import Collection
from decimal import Decimal
from typing import Any

from sqlalchemy import Float, Numeric, Text, and_, case, cast, func, literal, or_, select, tuple_
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.catalog.customer_search import SearchTerms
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


def like_pattern(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def word_start_pattern(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"% {escaped}%"


def trigram_similarity(terms: SearchTerms) -> Any:
    return func.greatest(
        func.word_similarity(literal(terms.text, Text), ProductRow.search_text),
        func.word_similarity(literal(terms.plain, Text), ProductRow.search_plain),
    )


def trigram_match(terms: SearchTerms) -> Any:
    return or_(
        *word_hits(terms),
        literal(terms.plain, Text).op("<%")(ProductRow.search_plain),
        literal(terms.text, Text).op("<%")(ProductRow.search_text),
    )


def word_hits(terms: SearchTerms) -> list[Any]:
    return [ProductRow.search_plain.ilike(like_pattern(word), escape="\\") for word in terms.words]


async def set_word_similarity_threshold(session: AsyncSession, min_similarity: Decimal) -> None:
    await session.execute(
        select(func.set_config("pg_trgm.word_similarity_threshold", str(min_similarity), True))
    )


class SqlSearchRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def search(
        self,
        store_id: str,
        terms: SearchTerms,
        min_similarity: Decimal,
        low_default: Decimal,
        include_out: bool,
        limit: int,
    ) -> list[Product]:
        await set_word_similarity_threshold(self.session, min_similarity)
        haystack = func.concat(" ", ProductRow.search_plain)
        similarity = trigram_similarity(terms)
        hits = word_hits(terms)
        boost = (
            case((haystack.ilike(word_start_pattern(terms.plain), escape="\\"), 1.0), else_=0.0)
            + case(
                (ProductRow.search_plain.ilike(like_pattern(terms.plain), escape="\\"), 0.5),
                else_=0.0,
            )
            + sum((case((hit, 0.1), else_=0.0) for hit in hits), literal(0.0, Float))
        )
        score = cast(similarity, Float) + boost
        available = func.coalesce(StockLevelRow.on_hand - StockLevelRow.reserved, 0)
        threshold = func.coalesce(
            ProductRow.low_stock_threshold, cast(literal(low_default), Numeric(12, 3))
        )
        rank = case((available <= 0, 2), (available <= threshold, 1), else_=0)
        query = (
            select(ProductRow)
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
                trigram_match(terms),
            )
        )
        if not include_out:
            query = query.where(rank < 2)
        query = query.order_by(score.desc(), rank, ProductRow.name_uz, ProductRow.id).limit(limit)
        rows = await self.session.scalars(query)
        return [product_from_row(row) for row in rows.all()]
