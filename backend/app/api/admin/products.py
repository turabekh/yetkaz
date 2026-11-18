from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, File, Path, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from app.api.deps import Photos, Products, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.catalog.entities import PhotoSize, Product, ProductAlias, ProductPhoto, Unit
from app.core.catalog.photos import MAX_PHOTO_BYTES, MAX_PHOTOS, photo_url
from app.core.catalog.products import ProductDetail

router = APIRouter(prefix="/api/admin/products", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
Name = Annotated[str, Field(min_length=1, max_length=400)]
Price = Annotated[StrictInt, Field(ge=0, le=2**53 - 1)]
Quantity = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=3, allow_inf_nan=False)]
Shelf = Annotated[str, Field(max_length=200)]
Aliases = Annotated[list[Annotated[str, Field(max_length=400)]], Field(max_length=50)]
Code = Annotated[str, Field(min_length=1, max_length=128)]
Barcodes = Annotated[list[Code], Field(max_length=50)]
CodePath = Annotated[str, Path(min_length=1, max_length=128)]


class ProductPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name_uz: Name | None = None
    name_ru: Name | None = None
    unit: Unit | None = None
    step: Quantity | None = None
    is_weighed: StrictBool | None = None
    price: Price | None = None
    category_id: UUID | None = None
    shelf_location: Shelf | None = None
    track_expiry: StrictBool | None = None
    low_stock_threshold: Quantity | None = None
    active: StrictBool | None = None
    aliases: Aliases | None = None
    barcodes: Barcodes | None = None


class ProductCreateIn(ProductPatchIn):
    name_uz: Name
    name_ru: Name
    unit: Unit
    price: Price


class AliasOut(BaseModel):
    id: str
    text: str
    source: str
    hits: int


class PhotoOut(BaseModel):
    id: str
    thumb_url: str
    full_url: str
    width: int
    height: int


class ProductOut(BaseModel):
    id: str
    category_id: str | None
    name_uz: str
    name_ru: str
    unit: str
    step: str
    is_weighed: bool
    price: int
    last_cost: int | None
    shelf_location: str | None
    track_expiry: bool
    low_stock_threshold: str | None
    active: bool
    search_text: str
    photo: PhotoOut | None = None


class ProductDetailOut(ProductOut):
    aliases: list[AliasOut]
    barcodes: list[str]
    photos: list[PhotoOut]


class BarcodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code


class ProductPageOut(BaseModel):
    items: list[ProductOut]
    total: int
    limit: int
    offset: int


def product_fields(product: Product) -> dict[str, Any]:
    return {
        "id": product.id,
        "category_id": product.category_id,
        "name_uz": product.name_uz,
        "name_ru": product.name_ru,
        "unit": product.unit.value,
        "step": str(product.step),
        "is_weighed": product.is_weighed,
        "price": product.price,
        "last_cost": product.last_cost,
        "shelf_location": product.shelf_location,
        "track_expiry": product.track_expiry,
        "low_stock_threshold": (
            None if product.low_stock_threshold is None else str(product.low_stock_threshold)
        ),
        "active": product.active,
        "search_text": product.search_text,
    }


def photo_out(photo: ProductPhoto) -> PhotoOut:
    return PhotoOut(
        id=photo.id,
        thumb_url=photo_url(photo.id, PhotoSize.THUMB),
        full_url=photo_url(photo.id, PhotoSize.FULL),
        width=photo.width,
        height=photo.height,
    )


def alias_out(alias: ProductAlias) -> AliasOut:
    return AliasOut(id=alias.id, text=alias.text, source=alias.source.value, hits=alias.hits)


def detail_out(detail: ProductDetail) -> ProductDetailOut:
    return ProductDetailOut(
        **product_fields(detail.product),
        aliases=[alias_out(a) for a in detail.aliases],
        barcodes=detail.barcodes,
        photo=photo_out(detail.photos[0]) if detail.photos else None,
        photos=[photo_out(p) for p in detail.photos],
    )


def service_input(body: ProductPatchIn) -> dict[str, Any]:
    data = body.model_dump(exclude_unset=True)
    if "unit" in data and data["unit"] is not None:
        data["unit"] = data["unit"].value
    if data.get("category_id") is not None:
        data["category_id"] = str(data["category_id"])
    return data


@router.get("", response_model=ProductPageOut)
async def list_products(
    claims: AdminClaims,
    products: Products,
    q: Annotated[str | None, Query(max_length=200)] = None,
    category_id: UUID | None = None,
    status: Literal["active", "inactive", "all"] = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> ProductPageOut:
    page = await products.list(
        claims.store_id,
        query=q,
        category_id=str(category_id) if category_id else None,
        status=status,
        limit=limit,
        offset=offset,
    )
    return ProductPageOut(
        items=[
            ProductOut(
                **product_fields(p),
                photo=photo_out(page.photos[p.id]) if p.id in page.photos else None,
            )
            for p in page.items
        ],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.get("/{product_id}", response_model=ProductDetailOut)
async def get_product(
    product_id: UUID, claims: AdminClaims, products: Products
) -> ProductDetailOut:
    return detail_out(await products.get(claims.store_id, str(product_id)))


@router.post("", response_model=ProductDetailOut, status_code=201)
async def create_product(
    body: ProductCreateIn, claims: AdminClaims, products: Products
) -> ProductDetailOut:
    return detail_out(await products.create(claims.store_id, service_input(body)))


@router.patch("/{product_id}", response_model=ProductDetailOut)
async def update_product(
    product_id: UUID, body: ProductPatchIn, claims: AdminClaims, products: Products
) -> ProductDetailOut:
    updated = await products.update(claims.store_id, str(product_id), service_input(body))
    return detail_out(updated)


@router.post("/{product_id}/barcodes", response_model=ProductDetailOut, status_code=201)
async def attach_barcode(
    product_id: UUID, body: BarcodeIn, claims: AdminClaims, products: Products
) -> ProductDetailOut:
    return detail_out(await products.attach_barcode(claims.store_id, str(product_id), body.code))


@router.delete("/{product_id}/barcodes/{code:path}", response_model=ProductDetailOut)
async def remove_barcode(
    product_id: UUID, code: CodePath, claims: AdminClaims, products: Products
) -> ProductDetailOut:
    return detail_out(await products.remove_barcode(claims.store_id, str(product_id), code))


class PhotoOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: Annotated[list[UUID], Field(max_length=MAX_PHOTOS)]


@router.post("/{product_id}/photos", response_model=ProductDetailOut, status_code=201)
async def upload_photo(
    product_id: UUID,
    claims: AdminClaims,
    products: Products,
    photos: Photos,
    file: Annotated[UploadFile, File()],
) -> ProductDetailOut:
    data = await file.read(MAX_PHOTO_BYTES + 1)
    await photos.add(claims.store_id, str(product_id), data)
    return detail_out(await products.get(claims.store_id, str(product_id)))


@router.delete("/{product_id}/photos/{photo_id}", response_model=ProductDetailOut)
async def remove_photo(
    product_id: UUID, photo_id: UUID, claims: AdminClaims, products: Products, photos: Photos
) -> ProductDetailOut:
    await photos.remove(claims.store_id, str(product_id), str(photo_id))
    return detail_out(await products.get(claims.store_id, str(product_id)))


@router.put("/{product_id}/photos/order", response_model=ProductDetailOut)
async def reorder_photos(
    product_id: UUID, body: PhotoOrderIn, claims: AdminClaims, products: Products, photos: Photos
) -> ProductDetailOut:
    await photos.reorder(claims.store_id, str(product_id), [str(i) for i in body.ids])
    return detail_out(await products.get(claims.store_id, str(product_id)))
