from dataclasses import dataclass, field
from decimal import Decimal

from app.core.catalog.entities import Category, Product, Unit, quantity
from app.core.catalog.ports import CategoryRepo, ProductRepo
from app.core.catalog.search import normalise_search_text
from app.core.ids import new_id


@dataclass(frozen=True)
class DemoProduct:
    name_uz: str
    name_ru: str
    unit: Unit
    price: int
    step: Decimal = field(default_factory=lambda: quantity(1))
    track_expiry: bool = False

    @property
    def is_weighed(self) -> bool:
        return self.unit is Unit.KG


@dataclass(frozen=True)
class DemoCategory:
    name_uz: str
    name_ru: str
    products: tuple[DemoProduct, ...] = ()
    children: tuple["DemoCategory", ...] = ()


@dataclass
class SeedResult:
    categories_created: int = 0
    products_created: int = 0


def demo_product_from_dict(data: dict) -> DemoProduct:
    price = data["price"]
    if not isinstance(price, int) or isinstance(price, bool) or price <= 0:
        raise ValueError(f"price must be a positive integer: {data['name_uz']}")
    return DemoProduct(
        name_uz=data["name_uz"],
        name_ru=data["name_ru"],
        unit=Unit(data["unit"]),
        price=price,
        step=quantity(data.get("step", "1")),
        track_expiry=bool(data.get("track_expiry", False)),
    )


def demo_category_from_dict(data: dict) -> DemoCategory:
    return DemoCategory(
        name_uz=data["name_uz"],
        name_ru=data["name_ru"],
        products=tuple(demo_product_from_dict(p) for p in data.get("products", [])),
        children=tuple(demo_category_from_dict(c) for c in data.get("children", [])),
    )


def demo_catalog_from_dict(data: dict) -> tuple[DemoCategory, ...]:
    return tuple(demo_category_from_dict(c) for c in data["categories"])


def all_demo_products(categories: tuple[DemoCategory, ...]) -> list[DemoProduct]:
    found: list[DemoProduct] = []
    for category in categories:
        found.extend(category.products)
        found.extend(all_demo_products(category.children))
    return found


@dataclass
class CatalogSeeder:
    categories: CategoryRepo
    products: ProductRepo

    async def seed(self, store_id: str, catalog: tuple[DemoCategory, ...]) -> SeedResult:
        result = SeedResult()
        for sort, category in enumerate(catalog):
            await self.seed_category(store_id, None, sort, category, result)
        return result

    async def seed_category(
        self,
        store_id: str,
        parent_id: str | None,
        sort: int,
        demo: DemoCategory,
        result: SeedResult,
    ) -> None:
        category = await self.categories.find(store_id, parent_id, demo.name_uz)
        if category is None:
            category = Category(
                id=new_id(),
                store_id=store_id,
                name_uz=demo.name_uz,
                name_ru=demo.name_ru,
                parent_id=parent_id,
                sort=sort,
            )
            await self.categories.add(category)
            result.categories_created += 1
        for product in demo.products:
            await self.seed_product(store_id, category.id, product, result)
        for child_sort, child in enumerate(demo.children):
            await self.seed_category(store_id, category.id, child_sort, child, result)

    async def seed_product(
        self, store_id: str, category_id: str, demo: DemoProduct, result: SeedResult
    ) -> None:
        if await self.products.find_by_name(store_id, demo.name_uz) is not None:
            return
        await self.products.add(
            Product(
                id=new_id(),
                store_id=store_id,
                category_id=category_id,
                name_uz=demo.name_uz,
                name_ru=demo.name_ru,
                unit=demo.unit,
                step=demo.step,
                is_weighed=demo.is_weighed,
                price=demo.price,
                track_expiry=demo.track_expiry,
                search_text=normalise_search_text(demo.name_uz, demo.name_ru),
            )
        )
        result.products_created += 1
