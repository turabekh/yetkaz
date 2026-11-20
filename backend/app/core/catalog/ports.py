from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from app.core.catalog.entities import (
    Category,
    Product,
    ProductAlias,
    ProductBarcode,
    ProductImport,
    ProductPhoto,
)

ProductStatus = Literal["active", "inactive", "all"]


@dataclass(frozen=True)
class ProductQuery:
    words: Sequence[str] = ()
    category_ids: Collection[str] | None = None
    status: ProductStatus = "all"
    barcode: str | None = None
    limit: int = 50
    offset: int = 0


class CategoryRepo(Protocol):
    async def find(self, store_id: str, parent_id: str | None, name_uz: str) -> Category | None: ...

    async def add(self, category: Category) -> None: ...

    async def get(self, store_id: str, category_id: str) -> Category | None: ...

    async def list_for_store(self, store_id: str) -> list[Category]: ...

    async def update(self, category: Category) -> None: ...

    async def delete(self, store_id: str, category_id: str) -> None: ...

    async def count_products(self, store_id: str, category_id: str) -> int: ...

    async def count_children(self, store_id: str, category_id: str) -> int: ...

    async def product_counts(self, store_id: str) -> dict[str, int]: ...


class ProductRepo(Protocol):
    async def find_by_name(self, store_id: str, name_uz: str) -> Product | None: ...

    async def add(self, product: Product) -> None: ...

    async def get(self, store_id: str, product_id: str) -> Product | None: ...

    async def update(self, product: Product) -> None: ...

    async def search(self, store_id: str, query: ProductQuery) -> tuple[list[Product], int]: ...


class ProductAliasRepo(Protocol):
    async def lock(self, store_id: str) -> None: ...

    async def list_for_product(self, store_id: str, product_id: str) -> list[ProductAlias]: ...

    async def add(self, alias: ProductAlias) -> None: ...

    async def delete(self, store_id: str, alias_ids: Collection[str]) -> None: ...


class ProductBarcodeRepo(Protocol):
    async def list_for_product(self, store_id: str, product_id: str) -> list[ProductBarcode]: ...

    async def find(self, store_id: str, code: str) -> ProductBarcode | None: ...

    async def add(self, barcode: ProductBarcode) -> None: ...

    async def delete(self, store_id: str, barcode_ids: Collection[str]) -> None: ...


class ProductPhotoRepo(Protocol):
    async def list_for_product(self, store_id: str, product_id: str) -> list[ProductPhoto]: ...

    async def primaries(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, ProductPhoto]: ...

    async def get(self, store_id: str, photo_id: str) -> ProductPhoto | None: ...

    async def find(self, photo_id: str) -> ProductPhoto | None: ...

    async def add(self, photo: ProductPhoto) -> None: ...

    async def delete(self, store_id: str, photo_id: str) -> None: ...

    async def set_order(self, store_id: str, photo_ids: Sequence[str]) -> None: ...


@dataclass(frozen=True)
class ProcessedImage:
    full: bytes
    thumb: bytes
    width: int
    height: int
    content_type: str = "image/webp"


class ImageProcessor(Protocol):
    async def process(self, data: bytes) -> ProcessedImage: ...


class ProductImportRepo(Protocol):
    async def add(self, record: ProductImport) -> None: ...
