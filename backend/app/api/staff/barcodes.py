from typing import Annotated

from fastapi import APIRouter, Path
from pydantic import BaseModel

from app.api.deps import Products, require_roles
from app.core.accounts.entities import STAFF_ROLES, AccessClaims

router = APIRouter(prefix="/api/staff/barcodes", tags=["staff"])

StaffClaims = Annotated[AccessClaims, require_roles(STAFF_ROLES)]
CodePath = Annotated[str, Path(min_length=1, max_length=128)]


class ScannedProductOut(BaseModel):
    id: str
    name_uz: str
    name_ru: str
    unit: str
    step: str
    is_weighed: bool
    price: int
    active: bool
    barcodes: list[str]


class BarcodeLookupOut(BaseModel):
    product: ScannedProductOut


@router.get("/{code:path}", response_model=BarcodeLookupOut)
async def lookup_barcode(
    code: CodePath, claims: StaffClaims, products: Products
) -> BarcodeLookupOut:
    detail = await products.lookup_barcode(claims.store_id, code)
    product = detail.product
    return BarcodeLookupOut(
        product=ScannedProductOut(
            id=product.id,
            name_uz=product.name_uz,
            name_ru=product.name_ru,
            unit=product.unit.value,
            step=str(product.step),
            is_weighed=product.is_weighed,
            price=product.price,
            active=product.active,
            barcodes=detail.barcodes,
        )
    )
