from app.core.catalog.entities import Category, Product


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

    async def find_by_name(self, store_id: str, name_uz: str) -> Product | None:
        return next(
            (p for p in self.rows.values() if p.store_id == store_id and p.name_uz == name_uz),
            None,
        )

    async def add(self, product: Product) -> None:
        self.rows[product.id] = product
