import asyncio
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.catalog.errors import ProductPhotoInvalid
from app.core.catalog.ports import ProcessedImage

ALLOWED_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})
FULL_SIDE = 1280
THUMB_SIDE = 320
MAX_PIXELS = 50_000_000
WEBP_QUALITY = 82


def encode(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="WEBP", quality=WEBP_QUALITY, method=4)
    return out.getvalue()


def process_image(data: bytes) -> ProcessedImage:
    try:
        with Image.open(io.BytesIO(data), formats=sorted(ALLOWED_FORMATS)) as opened:
            if opened.format not in ALLOWED_FORMATS:
                raise ProductPhotoInvalid()
            width, height = opened.size
            if width < 1 or height < 1 or width * height > MAX_PIXELS:
                raise ProductPhotoInvalid()
            if opened.format == "JPEG":
                opened.draft("RGB", (FULL_SIDE * 2, FULL_SIDE * 2))
            opened.load()
            upright = ImageOps.exif_transpose(opened)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ProductPhotoInvalid() from exc
    has_alpha = upright.mode in ("RGBA", "LA", "PA") or "transparency" in upright.info
    full = upright.convert("RGBA" if has_alpha else "RGB")
    full.thumbnail((FULL_SIDE, FULL_SIDE), Image.Resampling.LANCZOS)
    side = min(THUMB_SIDE, *full.size)
    thumb = ImageOps.fit(full, (side, side), Image.Resampling.LANCZOS)
    return ProcessedImage(
        full=encode(full), thumb=encode(thumb), width=full.width, height=full.height
    )


class PillowImageProcessor:
    async def process(self, data: bytes) -> ProcessedImage:
        return await asyncio.to_thread(process_image, data)
