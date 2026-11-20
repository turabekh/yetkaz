from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager

from sqlalchemy import and_, delete, exists, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.catalog.entities import (
    AliasSource,
    Category,
    Product,
    ProductAlias,
    ProductBarcode,
    ProductImport,
    ProductPhoto,
    Unit,
)
from app.core.catalog.errors import (
    CategoryHasChildren,
    CategoryHasProducts,
    CategoryNameTaken,
    ProductAliasInvalid,
    ProductBarcodeTaken,
    ProductCategoryNotFound,
    ProductNameTaken,
)
from app.core.catalog.ports import ProductQuery
from app.infra.db.models import (
    CategoryRow,
    ProductAliasRow,
    ProductBarcodeRow,
    ProductImportRow,
    ProductPhotoRow,
    ProductRow,
)

PRODUCT_CONSTRAINT_ERRORS = {
    "uq_products_store_id_name_uz": lambda: ProductNameTaken(fields={"name_uz": "taken"}),
    "fk_products_category_id_categories": lambda: ProductCategoryNotFound(
        fields={"category_id": "not_found"}
    ),
    "uq_product_aliases_store_id_product_id_lower_text": lambda: ProductAliasInvalid(
        fields={"aliases": "duplicate"}
    ),
    "uq_product_barcodes_store_id_code": lambda: ProductBarcodeTaken(fields={"code": "taken"}),
}


@contextmanager
def product_constraints() -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        for constraint, error in PRODUCT_CONSTRAINT_ERRORS.items():
            if constraint in str(exc.orig):
                raise error() from exc
        raise


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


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
            select(ProductRow).where(
                ProductRow.store_id == store_id,
                func.lower(ProductRow.name_uz) == name_uz.lower(),
            )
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
        with product_constraints():
            await self.session.flush()

    async def get(self, store_id: str, product_id: str) -> Product | None:
        row = await self.session.scalar(
            select(ProductRow).where(ProductRow.store_id == store_id, ProductRow.id == product_id)
        )
        return product_from_row(row) if row else None

    async def update(self, product: Product) -> None:
        with product_constraints():
            await self.session.execute(
                update(ProductRow)
                .where(ProductRow.store_id == product.store_id, ProductRow.id == product.id)
                .values(
                    category_id=product.category_id,
                    name_uz=product.name_uz,
                    name_ru=product.name_ru,
                    unit=product.unit.value,
                    step=product.step,
                    is_weighed=product.is_weighed,
                    price=product.price,
                    shelf_location=product.shelf_location,
                    track_expiry=product.track_expiry,
                    low_stock_threshold=product.low_stock_threshold,
                    active=product.active,
                    search_text=product.search_text,
                )
            )

    async def search(self, store_id: str, query: ProductQuery) -> tuple[list[Product], int]:
        filters = [ProductRow.store_id == store_id]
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
            filters.append(or_(and_(*words), coded))
        else:
            filters.extend(words)
        if query.category_ids is not None:
            filters.append(ProductRow.category_id.in_(list(query.category_ids)))
        if query.status != "all":
            filters.append(ProductRow.active.is_(query.status == "active"))
        total = await self.session.scalar(
            select(func.count()).select_from(ProductRow).where(*filters)
        )
        rows = await self.session.scalars(
            select(ProductRow)
            .where(*filters)
            .order_by(ProductRow.name_uz, ProductRow.id)
            .limit(query.limit)
            .offset(query.offset)
        )
        return [product_from_row(row) for row in rows], int(total or 0)


def alias_from_row(row: ProductAliasRow) -> ProductAlias:
    return ProductAlias(
        id=row.id,
        store_id=row.store_id,
        product_id=row.product_id,
        text=row.text,
        source=AliasSource(row.source),
        hits=row.hits,
        last_used_at=row.last_used_at,
        created_at=row.created_at,
    )


class SqlProductAliasRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock(self, store_id: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"product_aliases:{store_id}"},
        )

    async def list_for_product(self, store_id: str, product_id: str) -> list[ProductAlias]:
        rows = await self.session.scalars(
            select(ProductAliasRow)
            .where(ProductAliasRow.store_id == store_id, ProductAliasRow.product_id == product_id)
            .order_by(ProductAliasRow.created_at, ProductAliasRow.id)
        )
        return [alias_from_row(row) for row in rows]

    async def add(self, alias: ProductAlias) -> None:
        self.session.add(
            ProductAliasRow(
                id=alias.id,
                store_id=alias.store_id,
                product_id=alias.product_id,
                text=alias.text,
                source=alias.source.value,
                hits=alias.hits,
            )
        )
        with product_constraints():
            await self.session.flush()

    async def delete(self, store_id: str, alias_ids: Collection[str]) -> None:
        await self.session.execute(
            delete(ProductAliasRow).where(
                ProductAliasRow.store_id == store_id, ProductAliasRow.id.in_(list(alias_ids))
            )
        )


def barcode_from_row(row: ProductBarcodeRow) -> ProductBarcode:
    return ProductBarcode(
        id=row.id, store_id=row.store_id, product_id=row.product_id, code=row.code
    )


class SqlProductBarcodeRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_product(self, store_id: str, product_id: str) -> list[ProductBarcode]:
        rows = await self.session.scalars(
            select(ProductBarcodeRow)
            .where(
                ProductBarcodeRow.store_id == store_id, ProductBarcodeRow.product_id == product_id
            )
            .order_by(ProductBarcodeRow.code)
        )
        return [barcode_from_row(row) for row in rows]

    async def find(self, store_id: str, code: str) -> ProductBarcode | None:
        row = await self.session.scalar(
            select(ProductBarcodeRow).where(
                ProductBarcodeRow.store_id == store_id, ProductBarcodeRow.code == code
            )
        )
        return barcode_from_row(row) if row else None

    async def add(self, barcode: ProductBarcode) -> None:
        self.session.add(
            ProductBarcodeRow(
                id=barcode.id,
                store_id=barcode.store_id,
                product_id=barcode.product_id,
                code=barcode.code,
            )
        )
        with product_constraints():
            await self.session.flush()

    async def delete(self, store_id: str, barcode_ids: Collection[str]) -> None:
        await self.session.execute(
            delete(ProductBarcodeRow).where(
                ProductBarcodeRow.store_id == store_id,
                ProductBarcodeRow.id.in_(list(barcode_ids)),
            )
        )


def photo_from_row(row: ProductPhotoRow) -> ProductPhoto:
    return ProductPhoto(
        id=row.id,
        store_id=row.store_id,
        product_id=row.product_id,
        full_key=row.full_key,
        thumb_key=row.thumb_key,
        width=row.width,
        height=row.height,
        sort=row.sort,
    )


class SqlProductPhotoRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_product(self, store_id: str, product_id: str) -> list[ProductPhoto]:
        rows = await self.session.scalars(
            select(ProductPhotoRow)
            .where(ProductPhotoRow.store_id == store_id, ProductPhotoRow.product_id == product_id)
            .order_by(ProductPhotoRow.sort, ProductPhotoRow.id)
        )
        return [photo_from_row(row) for row in rows]

    async def primaries(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, ProductPhoto]:
        if not product_ids:
            return {}
        rows = await self.session.scalars(
            select(ProductPhotoRow)
            .where(
                ProductPhotoRow.store_id == store_id,
                ProductPhotoRow.product_id.in_(list(product_ids)),
            )
            .order_by(ProductPhotoRow.product_id, ProductPhotoRow.sort, ProductPhotoRow.id)
            .ext(distinct_on(ProductPhotoRow.product_id))
        )
        return {row.product_id: photo_from_row(row) for row in rows}

    async def get(self, store_id: str, photo_id: str) -> ProductPhoto | None:
        row = await self.session.scalar(
            select(ProductPhotoRow).where(
                ProductPhotoRow.store_id == store_id, ProductPhotoRow.id == photo_id
            )
        )
        return photo_from_row(row) if row else None

    async def find(self, photo_id: str) -> ProductPhoto | None:
        row = await self.session.get(ProductPhotoRow, photo_id)
        return photo_from_row(row) if row else None

    async def add(self, photo: ProductPhoto) -> None:
        self.session.add(
            ProductPhotoRow(
                id=photo.id,
                store_id=photo.store_id,
                product_id=photo.product_id,
                full_key=photo.full_key,
                thumb_key=photo.thumb_key,
                width=photo.width,
                height=photo.height,
                sort=photo.sort,
            )
        )
        await self.session.flush()

    async def delete(self, store_id: str, photo_id: str) -> None:
        await self.session.execute(
            delete(ProductPhotoRow).where(
                ProductPhotoRow.store_id == store_id, ProductPhotoRow.id == photo_id
            )
        )

    async def set_order(self, store_id: str, photo_ids: Sequence[str]) -> None:
        for index, photo_id in enumerate(photo_ids):
            await self.session.execute(
                update(ProductPhotoRow)
                .where(ProductPhotoRow.store_id == store_id, ProductPhotoRow.id == photo_id)
                .values(sort=index)
            )


class SqlProductImportRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, record: ProductImport) -> None:
        self.session.add(
            ProductImportRow(
                id=record.id,
                store_id=record.store_id,
                user_id=record.user_id,
                filename=record.filename,
                rows=record.rows,
                created=record.created,
                updated=record.updated,
                opening_lines=record.opening_lines,
            )
        )
        await self.session.flush()
