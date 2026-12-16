import base64
import binascii
import json
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from app.core.accounts.errors import StoreNotConfigured
from app.core.accounts.ports import StoreRepo
from app.core.accounts.service import DEFAULT_STORE_SLUG
from app.core.catalog.categories import Tree
from app.core.catalog.entities import Category, Product, ProductPhoto
from app.core.catalog.errors import (
    CatalogCategoryNotFound,
    CatalogCursorInvalid,
    CatalogProductNotFound,
)
from app.core.catalog.ports import CategoryRepo, ProductPhotoRepo, ProductRepo
from app.core.inventory.entities import Availability
from app.core.inventory.ports import SettingsReader
from app.core.tenancy.context import forbid_default_store

SHELF_DEFAULT_LIMIT = 30
SHELF_MAX_LIMIT = 60
MAX_CURSOR_NAME = 200
AVAILABILITY_RANK = {Availability.IN: 0, Availability.LOW: 1, Availability.OUT: 2}


@dataclass(frozen=True)
class ShelfCursor:
    rank: int
    name_uz: str
    id: str


def encode_cursor(cursor: ShelfCursor) -> str:
    raw = json.dumps([cursor.rank, cursor.name_uz, cursor.id], ensure_ascii=False)
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(value: str) -> ShelfCursor:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        rank, name_uz, product_id = json.loads(raw.decode())
        valid = (
            type(rank) is int
            and rank in AVAILABILITY_RANK.values()
            and isinstance(name_uz, str)
            and len(name_uz) <= MAX_CURSOR_NAME
            and isinstance(product_id, str)
        )
        if not valid:
            raise ValueError
        return ShelfCursor(rank, name_uz, str(uuid.UUID(product_id)))
    except (binascii.Error, UnicodeDecodeError, ValueError, TypeError) as exc:
        raise CatalogCursorInvalid(fields={"cursor": "invalid"}) from exc


class StorefrontRepo(Protocol):
    async def active_counts(self, store_id: str) -> dict[str, int]: ...

    async def category_photos(self, store_id: str) -> dict[str, ProductPhoto]: ...

    async def shelf(
        self,
        store_id: str,
        category_ids: Collection[str],
        low_default: Decimal,
        include_out: bool,
        after: ShelfCursor | None,
        limit: int,
    ) -> list[tuple[Product, int]]: ...


class AvailabilitySource(Protocol):
    async def availability_for(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, Availability]: ...


@dataclass(frozen=True)
class CategoryTile:
    category: Category
    product_count: int
    photo: ProductPhoto | None


@dataclass(frozen=True)
class ProductCard:
    product: Product
    availability: Availability
    photo: ProductPhoto | None


@dataclass(frozen=True)
class StorefrontHome:
    store_name: str
    categories: list[CategoryTile]


@dataclass(frozen=True)
class CategoryPage:
    category: Category
    children: list[CategoryTile]
    breadcrumbs: list[Category]


@dataclass(frozen=True)
class ShelfPage:
    items: list[ProductCard]
    next_cursor: str | None


@dataclass(frozen=True)
class ProductPage:
    card: ProductCard
    photos: list[ProductPhoto]
    breadcrumbs: list[Category]


def subtree_ids(tree: Tree, root_id: str) -> list[str]:
    found = [root_id]
    for child in tree.children(root_id):
        found.extend(subtree_ids(tree, child.id))
    return found


def breadcrumbs(tree: Tree, category_id: str | None) -> list[Category]:
    trail: list[Category] = []
    while category_id is not None and category_id in tree.by_id:
        category = tree.by_id[category_id]
        trail.append(category)
        category_id = category.parent_id
    return list(reversed(trail))


def tile_photo(
    tree: Tree, category_id: str, photos: dict[str, ProductPhoto]
) -> ProductPhoto | None:
    for node in subtree_ids(tree, category_id):
        if node in photos:
            return photos[node]
    return None


def tiles(
    tree: Tree,
    parent_id: str | None,
    counts: dict[str, int],
    photos: dict[str, ProductPhoto],
) -> list[CategoryTile]:
    result = []
    for category in tree.children(parent_id):
        count = sum(counts.get(node, 0) for node in subtree_ids(tree, category.id))
        if count:
            result.append(CategoryTile(category, count, tile_photo(tree, category.id, photos)))
    return result


@dataclass
class StorefrontService:
    stores: StoreRepo
    categories: CategoryRepo
    products: ProductRepo
    photos: ProductPhotoRepo
    shelves: StorefrontRepo
    inventory: AvailabilitySource
    settings: SettingsReader
    store_slug: str = DEFAULT_STORE_SLUG
    request_store_id: str | None = None

    async def store_id(self) -> str:
        if self.request_store_id is not None:
            return self.request_store_id
        forbid_default_store("StorefrontService.store_id")
        store = await self.stores.get_by_slug(self.store_slug)
        if store is None:
            raise StoreNotConfigured()
        return store.id

    async def tree(self, store_id: str) -> Tree:
        return Tree(await self.categories.list_for_store(store_id))

    async def home(self) -> StorefrontHome:
        store_id = await self.store_id()
        tree = await self.tree(store_id)
        counts = await self.shelves.active_counts(store_id)
        photos = await self.shelves.category_photos(store_id)
        name = str(await self.settings.get("store.name", store_id))
        return StorefrontHome(name, tiles(tree, None, counts, photos))

    async def category(self, category_id: str) -> CategoryPage:
        store_id = await self.store_id()
        tree = await self.tree(store_id)
        category = tree.by_id.get(category_id)
        if category is None:
            raise CatalogCategoryNotFound()
        counts = await self.shelves.active_counts(store_id)
        photos = await self.shelves.category_photos(store_id)
        return CategoryPage(
            category, tiles(tree, category.id, counts, photos), breadcrumbs(tree, category.id)
        )

    async def shelf(
        self, category_id: str, cursor: str | None = None, limit: int = SHELF_DEFAULT_LIMIT
    ) -> ShelfPage:
        after = decode_cursor(cursor) if cursor else None
        limit = max(1, min(limit, SHELF_MAX_LIMIT))
        store_id = await self.store_id()
        tree = await self.tree(store_id)
        if category_id not in tree.by_id:
            raise CatalogCategoryNotFound()
        low_default = Decimal(await self.settings.get("inventory.low_default", store_id))
        include_out = bool(await self.settings.get("catalog.show_out_of_stock", store_id))
        rows = await self.shelves.shelf(
            store_id, subtree_ids(tree, category_id), low_default, include_out, after, limit + 1
        )
        page = rows[:limit]
        cards = await self.cards(store_id, [product for product, _ in page])
        next_cursor = None
        if len(rows) > limit:
            last, rank = page[-1]
            next_cursor = encode_cursor(ShelfCursor(rank, last.name_uz, last.id))
        return ShelfPage(cards, next_cursor)

    async def cards(self, store_id: str, products: Sequence[Product]) -> list[ProductCard]:
        ids = [p.id for p in products]
        states = await self.inventory.availability_for(store_id, ids)
        photos = await self.photos.primaries(store_id, ids)
        return [
            ProductCard(p, states.get(p.id, Availability.OUT), photos.get(p.id)) for p in products
        ]

    async def product(self, product_id: str) -> ProductPage:
        store_id = await self.store_id()
        product = await self.products.get(store_id, product_id)
        if product is None or not product.active:
            raise CatalogProductNotFound()
        (card,) = await self.cards(store_id, [product])
        photos = await self.photos.list_for_product(store_id, product_id)
        tree = await self.tree(store_id)
        return ProductPage(card, photos, breadcrumbs(tree, product.category_id))
