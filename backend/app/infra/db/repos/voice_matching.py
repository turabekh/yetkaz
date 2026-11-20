from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Float, cast, func, or_, select

from app.core.catalog.customer_search import SearchTerms
from app.core.catalog.entities import AliasSource
from app.core.voice.matching import AliasHit, TrigramHit
from app.infra.db.models import OrderItemRow, OrderRow, ProductAliasRow, ProductRow
from app.infra.db.repos.catalog import product_from_row
from app.infra.db.repos.storefront import (
    like_pattern,
    set_word_similarity_threshold,
    trigram_match,
    trigram_similarity,
)

SIMILARITY_PLACES = Decimal("0.001")


class SqlCandidateRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def alias_hits(
        self, store_id: str, phrase: str, words: Sequence[str], limit: int
    ) -> list[AliasHit]:
        found: dict[Any, AliasHit] = {}
        filters = []
        if phrase:
            filters.append(func.lower(ProductAliasRow.text) == phrase.lower())
        if words:
            filters.append(
                or_(*(ProductAliasRow.text.ilike(like_pattern(w), escape="\\") for w in words))
            )
        for condition in filters:
            rows = await self.session.execute(
                select(ProductAliasRow, ProductRow)
                .join(ProductRow, ProductRow.id == ProductAliasRow.product_id)
                .where(
                    ProductAliasRow.store_id == store_id,
                    ProductRow.store_id == store_id,
                    ProductRow.active.is_(True),
                    condition,
                )
                .order_by(ProductAliasRow.hits.desc(), ProductAliasRow.id)
                .limit(limit)
            )
            for alias, product in rows.all():
                found.setdefault(
                    alias.id,
                    AliasHit(
                        product_from_row(product), alias.text, AliasSource(alias.source), alias.hits
                    ),
                )
        return list(found.values())

    async def trigram_hits(
        self, store_id: str, terms: SearchTerms, min_similarity: Decimal, limit: int
    ) -> list[TrigramHit]:
        if not terms.plain:
            return []
        await set_word_similarity_threshold(self.session, min_similarity)
        similarity = cast(trigram_similarity(terms), Float).label("similarity")
        rows = await self.session.execute(
            select(ProductRow, similarity)
            .where(
                ProductRow.store_id == store_id,
                ProductRow.active.is_(True),
                trigram_match(terms),
            )
            .order_by(similarity.desc(), ProductRow.name_uz, ProductRow.id)
            .limit(limit)
        )
        return [
            TrigramHit(
                product_from_row(row),
                Decimal(str(value)).quantize(SIMILARITY_PLACES),
            )
            for row, value in rows.all()
        ]

    async def purchase_counts(
        self,
        store_id: str,
        customer_id: str,
        since: datetime,
        excluded_status: str,
        product_ids: Collection[str],
    ) -> dict[str, int]:
        if not product_ids:
            return {}
        orders = func.count(func.distinct(OrderRow.id))
        rows = await self.session.execute(
            select(OrderItemRow.product_id, orders)
            .join(OrderRow, OrderRow.id == OrderItemRow.order_id)
            .where(
                OrderItemRow.store_id == store_id,
                OrderRow.store_id == store_id,
                OrderRow.customer_id == customer_id,
                OrderRow.status != excluded_status,
                OrderRow.placed_at >= since,
                OrderItemRow.substitute_for.is_(None),
                OrderItemRow.product_id.in_(list(product_ids)),
            )
            .group_by(OrderItemRow.product_id)
        )
        return {str(product_id): int(count) for product_id, count in rows.all()}
