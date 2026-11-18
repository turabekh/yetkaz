from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import Products, require_roles
from app.core.accounts.entities import STAFF_ROLES, AccessClaims
from app.core.catalog.entities import PhotoSize, Product, ProductPhoto
from app.core.catalog.photos import photo_url

router = APIRouter(prefix="/api/staff/products", tags=["staff"])

StaffClaims = Annotated[AccessClaims, require_roles(STAFF_ROLES)]


class StaffPhotoOut(BaseModel):
    thumb_url: str


class StaffProductOut(BaseModel):
    id: str
    name_uz: str
    name_ru: str
    unit: str
    step: str
    is_weighed: bool
    price: int
    active: bool
    photo: StaffPhotoOut | None


class StaffProductListOut(BaseModel):
    items: list[StaffProductOut]


def staff_product_out(product: Product, photo: ProductPhoto | None) -> StaffProductOut:
    return StaffProductOut(
        id=product.id,
        name_uz=product.name_uz,
        name_ru=product.name_ru,
        unit=product.unit.value,
        step=str(product.step),
        is_weighed=product.is_weighed,
        price=product.price,
        active=product.active,
        photo=StaffPhotoOut(thumb_url=photo_url(photo.id, PhotoSize.THUMB)) if photo else None,
    )


@router.get("", response_model=StaffProductListOut)
async def search_products(
    claims: StaffClaims,
    products: Products,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> StaffProductListOut:
    page = await products.list(claims.store_id, query=q, status="active", limit=limit)
    return StaffProductListOut(
        items=[staff_product_out(p, page.photos.get(p.id)) for p in page.items]
    )
