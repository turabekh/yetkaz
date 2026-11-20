from collections.abc import Collection, Sequence
from dataclasses import replace

from app.core.catalog.entities import Category, Product, ProductAlias, ProductBarcode, ProductPhoto
from app.core.catalog.ports import ProcessedImage, ProductQuery


class InMemoryCategoryRepo:
    def __init__(self) -> None:
        self.rows: dict[str, Category] = {}
        self.products: dict[str, int] = {}

    async def find(self, store_id: str, parent_id: str | None, name_uz: str) -> Category | None:
        return next(
            (
                c
                for c in self.rows.values()
                if c.store_id == store_id and c.parent_id == parent_id and c.name_uz == name_uz
            ),
            None,
        )

    async def add(self, category: Category) -> None:
        self.rows[category.id] = category

    async def get(self, store_id: str, category_id: str) -> Category | None:
        found = self.rows.get(category_id)
        return found if found and found.store_id == store_id else None

    async def list_for_store(self, store_id: str) -> list[Category]:
        return [c for c in self.rows.values() if c.store_id == store_id]

    async def update(self, category: Category) -> None:
        self.rows[category.id] = category

    async def delete(self, store_id: str, category_id: str) -> None:
        self.rows.pop(category_id, None)

    async def count_products(self, store_id: str, category_id: str) -> int:
        return self.products.get(category_id, 0)

    async def count_children(self, store_id: str, category_id: str) -> int:
        return sum(1 for c in self.rows.values() if c.parent_id == category_id)

    async def product_counts(self, store_id: str) -> dict[str, int]:
        return dict(self.products)


class InMemoryProductRepo:
    def __init__(self) -> None:
        self.rows: dict[str, Product] = {}
        self.barcodes: InMemoryProductBarcodeRepo | None = None

    async def find_by_name(self, store_id: str, name_uz: str) -> Product | None:
        return next(
            (
                p
                for p in self.rows.values()
                if p.store_id == store_id and p.name_uz.lower() == name_uz.lower()
            ),
            None,
        )

    async def add(self, product: Product) -> None:
        self.rows[product.id] = product

    async def get(self, store_id: str, product_id: str) -> Product | None:
        found = self.rows.get(product_id)
        return found if found and found.store_id == store_id else None

    async def update(self, product: Product) -> None:
        self.rows[product.id] = product

    async def search(self, store_id: str, query: ProductQuery) -> tuple[list[Product], int]:
        coded = {
            b.product_id
            for b in (self.barcodes.rows.values() if self.barcodes else ())
            if b.store_id == store_id and b.code == query.barcode
        }
        found = [
            p
            for p in self.rows.values()
            if p.store_id == store_id
            and (all(word in p.search_text for word in query.words) or p.id in coded)
            and (query.category_ids is None or p.category_id in query.category_ids)
            and (query.status == "all" or p.active == (query.status == "active"))
        ]
        found.sort(key=lambda p: (p.name_uz, p.id))
        return found[query.offset : query.offset + query.limit], len(found)


class InMemoryProductAliasRepo:
    def __init__(self) -> None:
        self.rows: dict[str, ProductAlias] = {}

    async def lock(self, store_id: str) -> None:
        return None

    async def list_for_product(self, store_id: str, product_id: str) -> list[ProductAlias]:
        return [
            a for a in self.rows.values() if a.store_id == store_id and a.product_id == product_id
        ]

    async def add(self, alias: ProductAlias) -> None:
        self.rows[alias.id] = alias

    async def delete(self, store_id: str, alias_ids: Collection[str]) -> None:
        for alias_id in alias_ids:
            self.rows.pop(alias_id, None)


class InMemoryProductBarcodeRepo:
    def __init__(self) -> None:
        self.rows: dict[str, ProductBarcode] = {}

    async def list_for_product(self, store_id: str, product_id: str) -> list[ProductBarcode]:
        return [
            b for b in self.rows.values() if b.store_id == store_id and b.product_id == product_id
        ]

    async def find(self, store_id: str, code: str) -> ProductBarcode | None:
        return next(
            (b for b in self.rows.values() if b.store_id == store_id and b.code == code), None
        )

    async def add(self, barcode: ProductBarcode) -> None:
        self.rows[barcode.id] = barcode

    async def delete(self, store_id: str, barcode_ids: Collection[str]) -> None:
        for barcode_id in barcode_ids:
            self.rows.pop(barcode_id, None)


class InMemoryProductPhotoRepo:
    def __init__(self) -> None:
        self.rows: dict[str, ProductPhoto] = {}

    async def list_for_product(self, store_id: str, product_id: str) -> list[ProductPhoto]:
        found = [
            p for p in self.rows.values() if p.store_id == store_id and p.product_id == product_id
        ]
        return sorted(found, key=lambda p: (p.sort, p.id))

    async def primaries(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, ProductPhoto]:
        result: dict[str, ProductPhoto] = {}
        for product_id in product_ids:
            photos = await self.list_for_product(store_id, product_id)
            if photos:
                result[product_id] = photos[0]
        return result

    async def get(self, store_id: str, photo_id: str) -> ProductPhoto | None:
        found = self.rows.get(photo_id)
        return found if found and found.store_id == store_id else None

    async def find(self, photo_id: str) -> ProductPhoto | None:
        return self.rows.get(photo_id)

    async def add(self, photo: ProductPhoto) -> None:
        self.rows[photo.id] = photo

    async def delete(self, store_id: str, photo_id: str) -> None:
        if photo_id in self.rows and self.rows[photo_id].store_id == store_id:
            del self.rows[photo_id]

    async def set_order(self, store_id: str, photo_ids: Sequence[str]) -> None:
        for index, photo_id in enumerate(photo_ids):
            self.rows[photo_id] = replace(self.rows[photo_id], sort=index)


class FakeImageProcessor:
    def __init__(self) -> None:
        self.seen: list[bytes] = []

    async def process(self, data: bytes) -> ProcessedImage:
        self.seen.append(data)
        return ProcessedImage(full=b"full:" + data, thumb=b"thumb:" + data, width=10, height=8)
