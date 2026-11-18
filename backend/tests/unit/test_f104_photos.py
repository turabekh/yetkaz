import io

import pytest
from PIL import Image

from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.catalog.entities import PhotoSize
from app.core.catalog.errors import (
    ProductNotFound,
    ProductPhotoInvalid,
    ProductPhotoLimit,
    ProductPhotoNotFound,
    ProductPhotoReorderMismatch,
    ProductPhotoTooLarge,
)
from app.core.catalog.fakes import (
    FakeImageProcessor,
    InMemoryCategoryRepo,
    InMemoryProductAliasRepo,
    InMemoryProductBarcodeRepo,
    InMemoryProductPhotoRepo,
    InMemoryProductRepo,
)
from app.core.catalog.photos import MAX_PHOTO_BYTES, MAX_PHOTOS, PhotoService
from app.core.catalog.products import ProductService
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.storage.keys import InvalidStorageKey
from app.core.storage.memory import MemoryFileStorage
from app.infra.images.pillow import process_image
from app.infra.storage.local import LocalFileStorage

STORE = new_id()
OTHER_STORE = new_id()


def image_bytes(size=(200, 100), fmt="JPEG", orientation: int | None = None, mode="RGB") -> bytes:
    image = Image.new(mode, size, "red")
    for x in range(size[0] // 2):
        for y in range(size[1]):
            image.putpixel((x, y), (0, 0, 255) if mode == "RGB" else (0, 0, 255, 255))
    out = io.BytesIO()
    if orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = orientation
        exif[0x010F] = "SecretCam"
        image.save(out, format=fmt, exif=exif)
    else:
        image.save(out, format=fmt)
    return out.getvalue()


def decode(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return image


class World:
    def __init__(self) -> None:
        self.products = InMemoryProductRepo()
        self.photos = InMemoryProductPhotoRepo()
        self.storage = MemoryFileStorage()
        self.images = FakeImageProcessor()
        self.audit_repo = InMemoryAuditRepo()
        audit = AuditService(self.audit_repo, FixedClock())
        self.catalog = ProductService(
            self.products,
            InMemoryProductAliasRepo(),
            InMemoryCategoryRepo(),
            audit,
            InMemoryProductBarcodeRepo(),
            self.photos,
        )
        self.service = PhotoService(self.products, self.photos, self.storage, self.images, audit)

    async def product(self, store: str = STORE) -> str:
        data = {"name_uz": new_id(), "name_ru": "x", "unit": "piece", "price": 1}
        return (await self.catalog.create(store, data)).product.id

    def actions(self, action: str):
        return [e for e in self.audit_repo.rows if e.action == action]


@pytest.fixture
def world() -> World:
    return World()


async def test_upload_goes_through_the_storage_port_with_full_and_thumb(world):
    product_id = await world.product()
    photo = await world.service.add(STORE, product_id, b"img")
    assert world.storage.files[photo.full_key] == (b"full:img", "image/webp")
    assert world.storage.files[photo.thumb_key] == (b"thumb:img", "image/webp")
    assert photo.thumb_key == f"products/{STORE}/{photo.id}-thumb.webp"
    assert world.actions("product.photo_add")[0].after["photo_id"] == photo.id


async def test_product_detail_has_photos_and_list_has_primary(world):
    product_id = await world.product()
    bare_id = await world.product()
    first = await world.service.add(STORE, product_id, b"a")
    await world.service.add(STORE, product_id, b"b")
    detail = await world.catalog.get(STORE, product_id)
    assert detail.photos[0].id == first.id
    page = await world.catalog.list(STORE)
    assert page.photos[product_id].id == first.id
    assert bare_id not in page.photos


async def test_ninth_photo_is_refused(world):
    product_id = await world.product()
    for _ in range(MAX_PHOTOS):
        await world.service.add(STORE, product_id, b"x")
    with pytest.raises(ProductPhotoLimit):
        await world.service.add(STORE, product_id, b"x")


async def test_too_large_upload_is_refused_before_processing(world):
    product_id = await world.product()
    with pytest.raises(ProductPhotoTooLarge) as error:
        await world.service.add(STORE, product_id, b"0" * (MAX_PHOTO_BYTES + 1))
    assert error.value.status == 413
    assert world.images.seen == []


async def test_photo_of_another_store_product_is_not_found(world):
    product_id = await world.product(OTHER_STORE)
    with pytest.raises(ProductNotFound):
        await world.service.add(STORE, product_id, b"x")


async def test_remove_deletes_row_and_files(world):
    product_id = await world.product()
    photo = await world.service.add(STORE, product_id, b"x")
    await world.service.remove(STORE, product_id, photo.id)
    assert world.storage.files == {}
    assert world.photos.rows == {}
    assert world.actions("product.photo_remove")[0].before == {"photo_id": photo.id}
    with pytest.raises(ProductPhotoNotFound):
        await world.service.remove(STORE, product_id, photo.id)


async def test_reorder_changes_primary_and_requires_every_photo(world):
    product_id = await world.product()
    a = await world.service.add(STORE, product_id, b"a")
    b = await world.service.add(STORE, product_id, b"b")
    await world.service.reorder(STORE, product_id, [b.id, a.id])
    assert (await world.catalog.get(STORE, product_id)).photos[0].id == b.id
    assert world.actions("product.photo_reorder")[0].after == {"photo_ids": [b.id, a.id]}
    with pytest.raises(ProductPhotoReorderMismatch):
        await world.service.reorder(STORE, product_id, [b.id])
    with pytest.raises(ProductPhotoReorderMismatch):
        await world.service.reorder(STORE, product_id, [b.id, b.id])


async def test_missing_file_is_not_found(world):
    product_id = await world.product()
    photo = await world.service.add(STORE, product_id, b"x")
    assert await world.service.file(photo.id, PhotoSize.THUMB) == (b"thumb:x", "image/webp")
    await world.storage.delete(photo.thumb_key)
    with pytest.raises(ProductPhotoNotFound):
        await world.service.file(photo.id, PhotoSize.THUMB)
    with pytest.raises(ProductPhotoNotFound):
        await world.service.file(new_id(), PhotoSize.FULL)


def test_exif_orientation_6_is_applied_and_metadata_stripped():
    result = process_image(image_bytes((200, 100), orientation=6))
    full = decode(result.full)
    assert (full.format, full.size) == ("WEBP", (100, 200))
    assert (result.width, result.height) == (100, 200)
    assert not full.getexif()
    assert "exif" not in full.info


def test_full_is_capped_at_1280_and_thumb_is_a_320_square():
    result = process_image(image_bytes((3000, 1500), fmt="PNG"))
    assert decode(result.full).size == (1280, 640)
    assert decode(result.thumb).size == (320, 320)


def test_small_images_are_never_upscaled():
    result = process_image(image_bytes((120, 80), fmt="WEBP"))
    assert decode(result.full).size == (120, 80)
    assert decode(result.thumb).size == (80, 80)


def test_transparent_png_keeps_alpha():
    out = io.BytesIO()
    Image.new("RGBA", (50, 50), (255, 0, 0, 0)).save(out, format="PNG")
    result = process_image(out.getvalue())
    assert decode(result.full).mode == "RGBA"


@pytest.mark.parametrize(
    "data",
    [b"not an image", b"\x89PNG\r\n\x1a\n" + b"\x00" * 40, image_bytes(fmt="GIF", mode="RGB")],
)
def test_non_images_and_other_formats_are_invalid(data):
    with pytest.raises(ProductPhotoInvalid):
        process_image(data)


async def test_local_storage_round_trip(tmp_path):
    storage = LocalFileStorage(str(tmp_path))
    await storage.put("products/s/p-thumb.webp", b"abc", "image/webp")
    assert await storage.get("products/s/p-thumb.webp") == (b"abc", "image/webp")
    assert not [f for f in (tmp_path / "products" / "s").iterdir() if f.name.startswith(".tmp")]
    await storage.delete("products/s/p-thumb.webp")
    await storage.delete("products/s/p-thumb.webp")
    assert await storage.get("products/s/p-thumb.webp") is None


@pytest.mark.parametrize(
    "key", ["../etc/passwd", "products/../../x", "/abs/path", "a//b", "", "a/.hidden", "a\\b"]
)
async def test_local_storage_refuses_path_traversal(tmp_path, key):
    storage = LocalFileStorage(str(tmp_path / "root"))
    with pytest.raises(InvalidStorageKey):
        await storage.put(key, b"x", "image/webp")
    with pytest.raises(InvalidStorageKey):
        await MemoryFileStorage().get(key)


def test_images_over_50_megapixels_are_invalid_without_decoding():
    out = io.BytesIO()
    Image.new("1", (8000, 7000)).save(out, format="PNG")
    with pytest.raises(ProductPhotoInvalid):
        process_image(out.getvalue())


def test_large_jpeg_is_reduced_to_1280_with_orientation_applied():
    full = decode(process_image(image_bytes((3000, 1500), orientation=6)).full)
    assert full.size == (640, 1280)
