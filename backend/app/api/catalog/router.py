from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel

from app.api.deps import ACCESS_COOKIE, BuyAgain, OptionalClaims, Search, Storefront
from app.core.accounts.entities import Role
from app.core.accounts.errors import SessionExpired
from app.core.catalog.customer_search import SEARCH_DEFAULT_LIMIT, SEARCH_MAX_LIMIT
from app.core.catalog.entities import Category, PhotoSize, ProductPhoto
from app.core.catalog.photos import photo_url
from app.core.catalog.storefront import (
    SHELF_DEFAULT_LIMIT,
    SHELF_MAX_LIMIT,
    CategoryTile,
    ProductCard,
)
from app.core.orders.buy_again import FREQUENT_MAX_LIMIT
from app.core.orders.cart import CartOwner
from app.core.orders.errors import OrderCustomersOnly

router = APIRouter(prefix="/api/catalog", tags=["catalog"])

CACHE_CONTROL = "private, max-age=30"


class TilePhotoOut(BaseModel):
    thumb_url: str


class PhotoOut(BaseModel):
    thumb_url: str
    full_url: str


class StoreOut(BaseModel):
    name: str


class CategoryTileOut(BaseModel):
    id: str
    name_uz: str
    name_ru: str
    photo: TilePhotoOut | None
    product_count: int


class CrumbOut(BaseModel):
    id: str
    name_uz: str
    name_ru: str


class CategoryOut(BaseModel):
    id: str
    name_uz: str
    name_ru: str
    parent_id: str | None


class ProductCardOut(BaseModel):
    id: str
    name_uz: str
    name_ru: str
    unit: str
    step: str
    is_weighed: bool
    price: int
    availability: str
    photo: PhotoOut | None


class ProductDetailOut(ProductCardOut):
    photos: list[PhotoOut]
    breadcrumbs: list[CrumbOut]


class HomeOut(BaseModel):
    store: StoreOut
    categories: list[CategoryTileOut]


class CategoryPageOut(BaseModel):
    category: CategoryOut
    children: list[CategoryTileOut]
    breadcrumbs: list[CrumbOut]


class ShelfOut(BaseModel):
    items: list[ProductCardOut]
    next_cursor: str | None


class ProductPageOut(BaseModel):
    product: ProductDetailOut


class SearchOut(BaseModel):
    items: list[ProductCardOut]
    query: str


class FrequentCardOut(ProductCardOut):
    last_qty: str


class FrequentOut(BaseModel):
    items: list[FrequentCardOut]


def photo_out(photo: ProductPhoto) -> PhotoOut:
    return PhotoOut(
        thumb_url=photo_url(photo.id, PhotoSize.THUMB), full_url=photo_url(photo.id, PhotoSize.FULL)
    )


def tile_out(tile: CategoryTile) -> CategoryTileOut:
    return CategoryTileOut(
        id=tile.category.id,
        name_uz=tile.category.name_uz,
        name_ru=tile.category.name_ru,
        photo=TilePhotoOut(thumb_url=photo_url(tile.photo.id, PhotoSize.THUMB))
        if tile.photo
        else None,
        product_count=tile.product_count,
    )


def crumb_out(category: Category) -> CrumbOut:
    return CrumbOut(id=category.id, name_uz=category.name_uz, name_ru=category.name_ru)


def card_fields(card: ProductCard) -> dict:
    product = card.product
    return {
        "id": product.id,
        "name_uz": product.name_uz,
        "name_ru": product.name_ru,
        "unit": product.unit.value,
        "step": str(product.step),
        "is_weighed": product.is_weighed,
        "price": product.price,
        "availability": card.availability.value,
        "photo": photo_out(card.photo) if card.photo else None,
    }


@router.get("/home", response_model=HomeOut)
async def home(storefront: Storefront, response: Response) -> HomeOut:
    found = await storefront.home()
    response.headers["Cache-Control"] = CACHE_CONTROL
    return HomeOut(
        store=StoreOut(name=found.store_name), categories=[tile_out(t) for t in found.categories]
    )


@router.get("/categories/{category_id}", response_model=CategoryPageOut)
async def category(
    category_id: UUID, storefront: Storefront, response: Response
) -> CategoryPageOut:
    page = await storefront.category(str(category_id))
    response.headers["Cache-Control"] = CACHE_CONTROL
    return CategoryPageOut(
        category=CategoryOut(
            id=page.category.id,
            name_uz=page.category.name_uz,
            name_ru=page.category.name_ru,
            parent_id=page.category.parent_id,
        ),
        children=[tile_out(t) for t in page.children],
        breadcrumbs=[crumb_out(c) for c in page.breadcrumbs],
    )


@router.get("/categories/{category_id}/products", response_model=ShelfOut)
async def shelf(
    category_id: UUID,
    storefront: Storefront,
    response: Response,
    cursor: Annotated[str | None, Query(max_length=1024)] = None,
    limit: Annotated[int, Query(ge=1, le=SHELF_MAX_LIMIT)] = SHELF_DEFAULT_LIMIT,
) -> ShelfOut:
    page = await storefront.shelf(str(category_id), cursor, limit)
    response.headers["Cache-Control"] = CACHE_CONTROL
    return ShelfOut(
        items=[ProductCardOut(**card_fields(c)) for c in page.items], next_cursor=page.next_cursor
    )


@router.get("/products/{product_id}", response_model=ProductPageOut)
async def product(product_id: UUID, storefront: Storefront, response: Response) -> ProductPageOut:
    page = await storefront.product(str(product_id))
    response.headers["Cache-Control"] = CACHE_CONTROL
    return ProductPageOut(
        product=ProductDetailOut(
            **card_fields(page.card),
            photos=[photo_out(p) for p in page.photos],
            breadcrumbs=[crumb_out(c) for c in page.breadcrumbs],
        )
    )


@router.get("/search", response_model=SearchOut)
async def search(
    search: Search,
    request: Request,
    response: Response,
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=SEARCH_MAX_LIMIT)] = SEARCH_DEFAULT_LIMIT,
) -> SearchOut:
    ip = request.client.host if request.client else None
    found = await search.search(q, limit, ip)
    response.headers["Cache-Control"] = CACHE_CONTROL
    items = [ProductCardOut(**card_fields(c)) for c in found.items]
    return SearchOut(items=items, query=found.query)


@router.get("/frequent", response_model=FrequentOut)
async def frequent(
    request: Request,
    response: Response,
    claims: OptionalClaims,
    buy_again: BuyAgain,
    limit: Annotated[int | None, Query(ge=1, le=FREQUENT_MAX_LIMIT)] = None,
) -> FrequentOut:
    response.headers["Cache-Control"] = "no-store"
    owner = None
    if claims is None:
        if request.cookies.get(ACCESS_COOKIE):
            raise SessionExpired()
    elif not claims.has_any(frozenset({Role.CUSTOMER})):
        raise OrderCustomersOnly()
    else:
        owner = CartOwner(user_id=claims.user_id, impersonator_id=claims.impersonator_id)
    found = await buy_again.frequent(owner, limit)
    return FrequentOut(
        items=[FrequentCardOut(**card_fields(i.card), last_qty=str(i.last_qty)) for i in found]
    )
