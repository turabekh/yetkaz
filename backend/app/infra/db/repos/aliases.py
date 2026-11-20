from collections.abc import AsyncIterator, Collection, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.catalog.aliases import AliasListing, AliasQuery, AliasTaken
from app.core.catalog.entities import AliasSource, ProductAlias
from app.core.catalog.search import APOSTROPHE_CODEPOINTS, UZ_APOSTROPHE, normalise_search_text
from app.infra.db.models import ProductAliasRow, ProductRow
from app.infra.db.repos.catalog import alias_from_row, escape_like

ALIAS_UNIQUE = "uq_product_aliases_store_id_product_id_lower_text"
APOSTROPHES = "".join(chr(code) for code in APOSTROPHE_CODEPOINTS)


def normalised(column: Any) -> Any:
    return func.translate(func.lower(column), APOSTROPHES, UZ_APOSTROPHE * len(APOSTROPHES))


@contextmanager
def alias_constraints() -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        if ALIAS_UNIQUE in str(exc.orig):
            raise AliasTaken(fields={"text": "taken"}) from exc
        raise


class SqlAliasRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock(self, store_id: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"product_aliases:{store_id}"},
        )

    async def get(self, store_id: str, alias_id: str) -> ProductAlias | None:
        row = await self.session.scalar(
            select(ProductAliasRow).where(
                ProductAliasRow.store_id == store_id, ProductAliasRow.id == alias_id
            )
        )
        return alias_from_row(row) if row else None

    async def by_text(self, store_id: str, value: str) -> list[ProductAlias]:
        rows = await self.session.scalars(
            select(ProductAliasRow)
            .where(
                ProductAliasRow.store_id == store_id,
                normalised(ProductAliasRow.text) == normalise_search_text(value),
            )
            .order_by(ProductAliasRow.created_at, ProductAliasRow.id)
        )
        return [alias_from_row(row) for row in rows]

    async def learned_beyond(self, store_id: str, product_id: str, keep: int) -> list[str]:
        rows = await self.session.scalars(
            select(ProductAliasRow.id)
            .where(
                ProductAliasRow.store_id == store_id,
                ProductAliasRow.product_id == product_id,
                ProductAliasRow.source == AliasSource.LEARNED.value,
            )
            .order_by(
                ProductAliasRow.hits.desc(),
                ProductAliasRow.created_at.desc(),
                ProductAliasRow.id.desc(),
            )
            .offset(keep)
        )
        return list(rows)

    @asynccontextmanager
    async def savepoint(self) -> AsyncIterator[None]:
        try:
            async with self.session.begin_nested():
                yield
        except IntegrityError as exc:
            raise AliasTaken(fields={"text": "taken"}) from exc

    async def texts_for_product(self, store_id: str, product_id: str) -> list[str]:
        rows = await self.session.scalars(
            select(ProductAliasRow.text)
            .where(ProductAliasRow.store_id == store_id, ProductAliasRow.product_id == product_id)
            .order_by(ProductAliasRow.created_at, ProductAliasRow.id)
        )
        return list(rows)

    async def add(self, alias: ProductAlias) -> None:
        self.session.add(
            ProductAliasRow(
                id=alias.id,
                store_id=alias.store_id,
                product_id=alias.product_id,
                text=alias.text,
                source=alias.source.value,
                hits=alias.hits,
                last_used_at=alias.last_used_at,
            )
        )
        with alias_constraints():
            await self.session.flush()

    async def update(self, alias: ProductAlias) -> None:
        with alias_constraints():
            await self.session.execute(
                update(ProductAliasRow)
                .where(ProductAliasRow.store_id == alias.store_id, ProductAliasRow.id == alias.id)
                .values(
                    product_id=alias.product_id,
                    text=alias.text,
                    source=alias.source.value,
                    hits=alias.hits,
                    last_used_at=alias.last_used_at,
                )
            )

    async def delete(self, store_id: str, alias_ids: Collection[str]) -> None:
        await self.session.execute(
            delete(ProductAliasRow).where(
                ProductAliasRow.store_id == store_id, ProductAliasRow.id.in_(list(alias_ids))
            )
        )

    async def set_search_text(self, store_id: str, product_id: str, search_text: str) -> None:
        await self.session.execute(
            update(ProductRow)
            .where(ProductRow.store_id == store_id, ProductRow.id == product_id)
            .values(search_text=search_text)
        )

    async def page(self, store_id: str, query: AliasQuery) -> tuple[list[AliasListing], int]:
        filters = [ProductAliasRow.store_id == store_id]
        if query.source:
            filters.append(ProductAliasRow.source == query.source)
        if query.product_id:
            filters.append(ProductAliasRow.product_id == query.product_id)
        if query.q:
            pattern = f"%{escape_like(normalise_search_text(query.q))}%"
            filters.append(
                or_(
                    normalised(ProductAliasRow.text).like(pattern, escape="\\"),
                    normalised(ProductRow.name_uz).like(pattern, escape="\\"),
                    normalised(ProductRow.name_ru).like(pattern, escape="\\"),
                )
            )
        base = (
            select(ProductAliasRow, ProductRow.name_uz, ProductRow.name_ru)
            .join(
                ProductRow,
                (ProductRow.id == ProductAliasRow.product_id) & (ProductRow.store_id == store_id),
            )
            .where(*filters)
        )
        total = await self.session.scalar(select(func.count()).select_from(base.subquery()))
        rows = await self.session.execute(
            base.order_by(
                ProductAliasRow.last_used_at.desc().nulls_last(),
                ProductAliasRow.created_at.desc(),
                ProductAliasRow.id,
            )
            .limit(query.limit)
            .offset(query.offset)
        )
        return [
            AliasListing(alias_from_row(row), name_uz, name_ru) for row, name_uz, name_ru in rows
        ], int(total or 0)
