import hashlib
import json
from dataclasses import dataclass
from typing import Any

from app.core.audit.service import AuditService
from app.core.branding.colors import BrandColors, derive_colors, primary_color_problem
from app.core.branding.errors import (
    BrandInvalid,
    BrandLogoInvalid,
    BrandLogoNotFound,
    BrandLogoTooLarge,
)
from app.core.branding.ports import BrandRepo, LogoProcessor, StoreBrand
from app.core.clock import Clock
from app.core.settings.service import SettingsService
from app.core.storage.ports import FileStorage

LOGO_SIZES = (64, 192, 512)
MANIFEST_LOGO_SIZES = (192, 512)
MAX_LOGO_BYTES = 2 * 1024 * 1024
MAX_NAME = 200
MAX_SHORT_NAME = 12
MAX_TAGLINE = 80
LOGO_CONTENT_TYPE = "image/png"
MANIFEST_BACKGROUND = "#F3F5F2"
STOCK_ICONS: tuple[dict[str, str], ...] = (
    {"src": "/icons/icon-192x192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
    {"src": "/icons/icon-512x512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
    {
        "src": "/icons/icon-maskable-512x512.png",
        "sizes": "512x512",
        "type": "image/png",
        "purpose": "maskable",
    },
)


def logo_prefix(store_id: str) -> str:
    return f"brand/{store_id}/logo"


def logo_key(store_id: str, size: int) -> str:
    return f"{logo_prefix(store_id)}-{size}.png"


def logo_url(size: int, version: int) -> str:
    return f"/api/files/brand/{size}?v={version}"


@dataclass(frozen=True)
class Brand:
    name: str
    short_name: str
    tagline_uz: str
    tagline_ru: str
    colors: BrandColors
    logo: dict[int, str] | None
    logo_version: int
    version: str

    @property
    def logo_uploaded(self) -> bool:
        return self.logo is not None


def brand_version(values: dict[str, Any]) -> str:
    encoded = json.dumps(values, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()[:12]


def manifest(brand: Brand) -> dict[str, Any]:
    icons: list[dict[str, str]] = [dict(icon) for icon in STOCK_ICONS]
    if brand.logo is not None:
        icons = [
            {
                "src": brand.logo[size],
                "sizes": f"{size}x{size}",
                "type": LOGO_CONTENT_TYPE,
                "purpose": "any",
            }
            for size in MANIFEST_LOGO_SIZES
        ]
    return {
        "id": "/",
        "name": brand.name,
        "short_name": brand.short_name,
        "description": brand.tagline_uz,
        "lang": "uz",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": MANIFEST_BACKGROUND,
        "theme_color": brand.colors.primary,
        "icons": icons,
    }


def clean_text(fields: dict[str, str], name: str, raw: str, limit: int, required: bool) -> str:
    value = raw.strip()
    if required and not value:
        fields[name] = "required"
    elif len(value) > limit:
        fields[name] = "too_long"
    elif "<" in value or ">" in value or not value.isprintable():
        fields[name] = "invalid"
    return value


@dataclass
class BrandService:
    repo: BrandRepo
    settings: SettingsService
    storage: FileStorage
    logos: LogoProcessor
    clock: Clock
    audit: AuditService

    async def values(self, store_id: str) -> dict[str, str]:
        return {
            "name": str(await self.settings.get("store.name", store_id) or ""),
            "short_name": str(await self.settings.get("brand.short_name", store_id) or ""),
            "tagline_uz": str(await self.settings.get("brand.tagline_uz", store_id) or ""),
            "tagline_ru": str(await self.settings.get("brand.tagline_ru", store_id) or ""),
            "primary_color": str(await self.settings.get("brand.primary_color", store_id)),
        }

    async def get(self, store_id: str) -> Brand:
        values = await self.values(store_id)
        stored = await self.repo.get(store_id)
        version = stored.logo_version if stored else 0
        has_logo = stored is not None and stored.logo_key is not None
        colors = derive_colors(values["primary_color"])
        return Brand(
            name=values["name"],
            short_name=values["short_name"] or values["name"][:MAX_SHORT_NAME].strip(),
            tagline_uz=values["tagline_uz"],
            tagline_ru=values["tagline_ru"],
            colors=colors,
            logo={size: logo_url(size, version) for size in LOGO_SIZES} if has_logo else None,
            logo_version=version,
            version=brand_version({**values, "logo": version if has_logo else None}),
        )

    async def update(
        self,
        store_id: str,
        name: str,
        short_name: str,
        tagline_uz: str,
        tagline_ru: str,
        primary_color: str,
    ) -> Brand:
        fields: dict[str, str] = {}
        wanted = {
            "name": clean_text(fields, "name", name, MAX_NAME, True),
            "short_name": clean_text(fields, "short_name", short_name, MAX_SHORT_NAME, False),
            "tagline_uz": clean_text(fields, "tagline_uz", tagline_uz, MAX_TAGLINE, False),
            "tagline_ru": clean_text(fields, "tagline_ru", tagline_ru, MAX_TAGLINE, False),
            "primary_color": primary_color.strip().upper(),
        }
        problem = primary_color_problem(wanted["primary_color"])
        if problem is not None:
            fields["primary_color"] = problem
        if fields:
            raise BrandInvalid(fields=fields)
        before = await self.values(store_id)
        if before == wanted:
            return await self.get(store_id)
        if wanted["name"] != before["name"]:
            await self.settings.set("store.name", wanted["name"], store_id)
        if wanted["short_name"] != before["short_name"]:
            await self.settings.set("brand.short_name", wanted["short_name"], store_id)
        if wanted["tagline_uz"] != before["tagline_uz"]:
            await self.settings.set("brand.tagline_uz", wanted["tagline_uz"], store_id)
        if wanted["tagline_ru"] != before["tagline_ru"]:
            await self.settings.set("brand.tagline_ru", wanted["tagline_ru"], store_id)
        if wanted["primary_color"] != before["primary_color"]:
            await self.settings.set("brand.primary_color", wanted["primary_color"], store_id)
        await self.audit.record(
            "brand.update", "brand", store_id, before=before, after=wanted, store_id=store_id
        )
        return await self.get(store_id)

    async def set_logo(self, store_id: str, data: bytes) -> Brand:
        if len(data) > MAX_LOGO_BYTES:
            raise BrandLogoTooLarge()
        if not data:
            raise BrandLogoInvalid()
        rendered = await self.logos.render(data, LOGO_SIZES)
        stored = await self.repo.get(store_id)
        version = (stored.logo_version if stored else 0) + 1
        for size in LOGO_SIZES:
            await self.storage.put(logo_key(store_id, size), rendered[size], LOGO_CONTENT_TYPE)
        await self.repo.save(StoreBrand(store_id, logo_prefix(store_id), version, self.clock.now()))
        await self.audit.record(
            "brand.logo_set",
            "brand",
            store_id,
            before={"logo_version": stored.logo_version if stored else 0},
            after={"logo_version": version},
            store_id=store_id,
        )
        return await self.get(store_id)

    async def remove_logo(self, store_id: str) -> Brand:
        stored = await self.repo.get(store_id)
        if stored is None or stored.logo_key is None:
            return await self.get(store_id)
        version = stored.logo_version + 1
        await self.repo.save(StoreBrand(store_id, None, version, self.clock.now()))
        await self.audit.record(
            "brand.logo_remove",
            "brand",
            store_id,
            before={"logo_version": stored.logo_version},
            after={"logo_version": version},
            store_id=store_id,
        )
        for size in LOGO_SIZES:
            await self.storage.delete(logo_key(store_id, size))
        return await self.get(store_id)

    async def logo_file(self, store_id: str, size: int) -> tuple[bytes, str]:
        stored = await self.repo.get(store_id)
        if size not in LOGO_SIZES or stored is None or stored.logo_key is None:
            raise BrandLogoNotFound()
        found = await self.storage.get(logo_key(store_id, size))
        if found is None:
            raise BrandLogoNotFound()
        return found[0], LOGO_CONTENT_TYPE
