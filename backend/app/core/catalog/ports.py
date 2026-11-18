from typing import Protocol

from app.core.catalog.entities import Category, Product


class CategoryRepo(Protocol):
    async def find(self, store_id: str, parent_id: str | None, name_uz: str) -> Category | None: ...

    async def add(self, category: Category) -> None: ...


class ProductRepo(Protocol):
    async def find_by_name(self, store_id: str, name_uz: str) -> Product | None: ...

    async def add(self, product: Product) -> None: ...
