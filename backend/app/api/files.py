from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import DbSession, RequestStore
from app.core.branding.service import BrandService
from app.core.catalog.entities import PhotoSize
from app.core.catalog.photos import PhotoService

router = APIRouter(prefix="/api/files", tags=["files"])

IMMUTABLE = "public, max-age=31536000, immutable"
FILE_HEADERS = {"Cache-Control": IMMUTABLE, "X-Content-Type-Options": "nosniff"}


def get_public_photo_service(request: Request, session: DbSession) -> PhotoService:
    return request.app.state.photo_service(session)


PublicPhotos = Annotated[PhotoService, Depends(get_public_photo_service)]


@router.get("/products/{photo_id}/{size}")
async def product_photo_file(
    photo_id: UUID, size: PhotoSize, photos: PublicPhotos, store: RequestStore
) -> Response:
    data, content_type = await photos.file(str(photo_id), size, store_id=store)
    return Response(content=data, media_type=content_type, headers=FILE_HEADERS)


def get_public_brand_service(request: Request, session: DbSession) -> BrandService:
    return request.app.state.brand_service(session)


PublicBrand = Annotated[BrandService, Depends(get_public_brand_service)]


@router.get("/brand/{size}")
async def brand_logo_file(size: int, brand: PublicBrand, store: RequestStore) -> Response:
    data, content_type = await brand.logo_file(store, size)
    return Response(content=data, media_type=content_type, headers=FILE_HEADERS)
