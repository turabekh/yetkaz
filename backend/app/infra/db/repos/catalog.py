from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.catalog.entities import Category, Product, Unit
from app.core.catalog.errors import CategoryHasChildren, CategoryHasProducts, CategoryNameTaken
from app.infra.db.models import CategoryRow, ProductRow

CONSTRAINT_ERRORS = {
    "uq_categories_store_id_parent_id_name_uz": lambda: CategoryNameTaken(
        fields={"name_uz": "taken"}
    ),
    "fk_products_category_id_categories": CategoryHasProducts,
    "fk_categories_parent_id_categories": CategoryHasChildren,
}


@contextmanager
def category_constraints() -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        for constraint, error in CONSTRAINT_ERRORS.items():
            if constraint in str(exc.orig):
                raise error() from exc
        raise


def category_from_row(row: CategoryRow) -> Category:
    return Category(
        id=row.id,
        store_id=row.store_id,
        name_uz=row.name_uz,
        name_ru=row.name_ru,
        parent_id=row.parent_id,
        sort=row.sort,
    )


def product_from_row(row: ProductRow) -> Product:
    return Product(
        id=row.id,
        store_id=row.store_id,
        name_uz=row.name_uz,
        name_ru=row.name_ru,
        unit=Unit(row.unit),
        step=row.step,
        is_weighed=row.is_weighed,
        price=row.price,
        search_text=row.search_text,
        category_id=row.category_id,
        last_cost=row.last_cost,
        shelf_location=row.shelf_location,
        track_expiry=row.track_expiry,
        low_stock_threshold=row.low_stock_threshold,
        active=row.active,
    )


class SqlCategoryRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find(self, store_id: str, parent_id: str | None, name_uz: str) -> Category | None:
        parent = (
            CategoryRow.parent_id.is_(None)
            if parent_id is None
            else CategoryRow.parent_id == parent_id
        )
        row = await self.session.scalar(
            select(CategoryRow).where(
                CategoryRow.store_id == store_id, parent, CategoryRow.name_uz == name_uz
            )
        )
        return category_from_row(row) if row else None

    async def add(self, category: Category) -> None:
        self.session.add(
            CategoryRow(
                id=category.id,
                store_id=category.store_id,
                parent_id=category.parent_id,
                name_uz=category.name_uz,
                name_ru=category.name_ru,
                sort=category.sort,
            )
        )
        with category_constraints():
            await self.session.flush()

    async def get(self, store_id: str, category_id: str) -> Category | None:
        row = await self.session.scalar(
            select(CategoryRow).where(
                CategoryRow.store_id == store_id, CategoryRow.id == category_id
            )
        )
        return category_from_row(row) if row else None

    async def list_for_store(self, store_id: str) -> list[Category]:
        rows = await self.session.scalars(
            select(CategoryRow)
            .where(CategoryRow.store_id == store_id)
            .order_by(CategoryRow.sort, CategoryRow.id)
        )
        return [category_from_row(row) for row in rows]

    async def update(self, category: Category) -> None:
        with category_constraints():
            await self.session.execute(
                update(CategoryRow)
                .where(CategoryRow.store_id == category.store_id, CategoryRow.id == category.id)
                .values(
                    parent_id=category.parent_id,
                    name_uz=category.name_uz,
                    name_ru=category.name_ru,
                    sort=category.sort,
                )
            )

    async def delete(self, store_id: str, category_id: str) -> None:
        with category_constraints():
            await self.session.execute(
                delete(CategoryRow).where(
                    CategoryRow.store_id == store_id, CategoryRow.id == category_id
                )
            )

    async def count_products(self, store_id: str, category_id: str) -> int:
        return await self.session.scalar(
            select(func.count())
            .select_from(ProductRow)
            .where(ProductRow.store_id == store_id, ProductRow.category_id == category_id)
        )

    async def count_children(self, store_id: str, category_id: str) -> int:
        return await self.session.scalar(
            select(func.count())
            .select_from(CategoryRow)
            .where(CategoryRow.store_id == store_id, CategoryRow.parent_id == category_id)
        )

    async def product_counts(self, store_id: str) -> dict[str, int]:
        rows = await self.session.execute(
            select(ProductRow.category_id, func.count())
            .where(ProductRow.store_id == store_id, ProductRow.category_id.is_not(None))
            .group_by(ProductRow.category_id)
        )
        return {str(row[0]): int(row[1]) for row in rows.all()}


class SqlProductRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find_by_name(self, store_id: str, name_uz: str) -> Product | None:
        row = await self.session.scalar(
            select(ProductRow).where(ProductRow.store_id == store_id, ProductRow.name_uz == name_uz)
        )
        return product_from_row(row) if row else None

    async def add(self, product: Product) -> None:
        self.session.add(
            ProductRow(
                id=product.id,
                store_id=product.store_id,
                category_id=product.category_id,
                name_uz=product.name_uz,
                name_ru=product.name_ru,
                unit=product.unit.value,
                step=product.step,
                is_weighed=product.is_weighed,
                price=product.price,
                last_cost=product.last_cost,
                shelf_location=product.shelf_location,
                track_expiry=product.track_expiry,
                low_stock_threshold=product.low_stock_threshold,
                active=product.active,
                search_text=product.search_text,
            )
        )
        await self.session.flush()
