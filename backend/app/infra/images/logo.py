import asyncio
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.branding.errors import BrandLogoInvalid
from app.infra.images.pillow import ALLOWED_FORMATS, MAX_PIXELS

TRANSPARENT = (0, 0, 0, 0)


def render_logo(data: bytes, sizes: tuple[int, ...]) -> dict[int, bytes]:
    try:
        with Image.open(io.BytesIO(data), formats=sorted(ALLOWED_FORMATS)) as opened:
            if opened.format not in ALLOWED_FORMATS:
                raise BrandLogoInvalid()
            width, height = opened.size
            if width < 1 or height < 1 or width * height > MAX_PIXELS:
                raise BrandLogoInvalid()
            opened.load()
            upright = ImageOps.exif_transpose(opened).convert("RGBA")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise BrandLogoInvalid() from exc
    rendered: dict[int, bytes] = {}
    for size in sizes:
        fitted = ImageOps.contain(upright, (size, size), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (size, size), TRANSPARENT)
        canvas.paste(fitted, ((size - fitted.width) // 2, (size - fitted.height) // 2))
        out = io.BytesIO()
        canvas.save(out, format="PNG", optimize=True)
        rendered[size] = out.getvalue()
    return rendered


class PillowLogoProcessor:
    async def render(self, data: bytes, sizes: tuple[int, ...]) -> dict[int, bytes]:
        return await asyncio.to_thread(render_logo, data, sizes)
