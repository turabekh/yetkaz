from collections.abc import Sequence
from dataclasses import dataclass

from app.core.audit.service import AuditService
from app.core.catalog.entities import PhotoSize, ProductPhoto
from app.core.catalog.errors import (
    ProductNotFound,
    ProductPhotoInvalid,
    ProductPhotoLimit,
    ProductPhotoNotFound,
    ProductPhotoReorderMismatch,
    ProductPhotoTooLarge,
)
from app.core.catalog.ports import ImageProcessor, ProductPhotoRepo, ProductRepo
from app.core.ids import new_id
from app.core.storage.ports import FileStorage

MAX_PHOTOS = 8
MAX_PHOTO_BYTES = 10 * 1024 * 1024


def photo_key(store_id: str, photo_id: str, size: PhotoSize) -> str:
    return f"products/{store_id}/{photo_id}-{size.value}.webp"


def photo_url(photo_id: str, size: PhotoSize) -> str:
    return f"/api/files/products/{photo_id}/{size.value}"


@dataclass
class PhotoService:
    products: ProductRepo
    photos: ProductPhotoRepo
    storage: FileStorage
    images: ImageProcessor
    audit: AuditService

    async def require_product(self, store_id: str, product_id: str) -> None:
        if await self.products.get(store_id, product_id) is None:
            raise ProductNotFound()

    async def add(self, store_id: str, product_id: str, data: bytes) -> ProductPhoto:
        await self.require_product(store_id, product_id)
        if len(data) > MAX_PHOTO_BYTES:
            raise ProductPhotoTooLarge()
        if not data:
            raise ProductPhotoInvalid()
        existing = await self.photos.list_for_product(store_id, product_id)
        if len(existing) >= MAX_PHOTOS:
            raise ProductPhotoLimit()
        image = await self.images.process(data)
        photo_id = new_id()
        photo = ProductPhoto(
            id=photo_id,
            store_id=store_id,
            product_id=product_id,
            full_key=photo_key(store_id, photo_id, PhotoSize.FULL),
            thumb_key=photo_key(store_id, photo_id, PhotoSize.THUMB),
            width=image.width,
            height=image.height,
            sort=max((p.sort for p in existing), default=-1) + 1,
        )
        await self.storage.put(photo.full_key, image.full, image.content_type)
        await self.storage.put(photo.thumb_key, image.thumb, image.content_type)
        await self.photos.add(photo)
        await self.audit.record(
            "product.photo_add",
            "product",
            product_id,
            after={"photo_id": photo_id, "width": image.width, "height": image.height},
            store_id=store_id,
        )
        return photo

    async def remove(self, store_id: str, product_id: str, photo_id: str) -> None:
        await self.require_product(store_id, product_id)
        photo = await self.photos.get(store_id, photo_id)
        if photo is None or photo.product_id != product_id:
            raise ProductPhotoNotFound()
        await self.photos.delete(store_id, photo_id)
        await self.audit.record(
            "product.photo_remove",
            "product",
            product_id,
            before={"photo_id": photo_id},
            store_id=store_id,
        )
        for key in (photo.full_key, photo.thumb_key):
            await self.storage.delete(key)

    async def reorder(self, store_id: str, product_id: str, photo_ids: Sequence[str]) -> None:
        await self.require_product(store_id, product_id)
        current = await self.photos.list_for_product(store_id, product_id)
        wanted = list(photo_ids)
        if len(wanted) != len(set(wanted)) or set(wanted) != {p.id for p in current}:
            raise ProductPhotoReorderMismatch(fields={"ids": "mismatch"})
        before = [p.id for p in current]
        if before == wanted:
            return
        await self.photos.set_order(store_id, wanted)
        await self.audit.record(
            "product.photo_reorder",
            "product",
            product_id,
            before={"photo_ids": before},
            after={"photo_ids": wanted},
            store_id=store_id,
        )

    async def file(
        self, photo_id: str, size: PhotoSize, store_id: str | None = None
    ) -> tuple[bytes, str]:
        photo = await self.photos.find(photo_id)
        if photo is not None and store_id is not None and photo.store_id != store_id:
            photo = None
        found = await self.storage.get(photo.key(size)) if photo else None
        if found is None:
            raise ProductPhotoNotFound()
        return found
