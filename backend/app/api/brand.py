import json
from typing import Annotated

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import AuditCtx, DbSession, RequestStore, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.branding.service import MAX_LOGO_BYTES, Brand, BrandService, manifest

public_router = APIRouter(prefix="/api/public", tags=["brand"])
admin_router = APIRouter(prefix="/api/admin/brand", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
NO_CACHE = {"Cache-Control": "no-cache"}
MANIFEST_TYPE = "application/manifest+json"
MAX_INPUT = 500


class ColorsOut(BaseModel):
    primary: str
    primary_press: str
    primary_tint: str
    primary_dark: str
    primary_dark_press: str
    primary_dark_tint: str


class LogoOut(BaseModel):
    s64: str
    s192: str
    s512: str


class BrandOut(BaseModel):
    name: str
    short_name: str
    tagline_uz: str
    tagline_ru: str
    colors: ColorsOut
    logo: LogoOut | None
    version: str


class AdminBrandOut(BrandOut):
    logo_uploaded: bool


class BrandIn(BaseModel):
    name: str = Field(max_length=MAX_INPUT)
    short_name: str = Field(default="", max_length=MAX_INPUT)
    tagline_uz: str = Field(default="", max_length=MAX_INPUT)
    tagline_ru: str = Field(default="", max_length=MAX_INPUT)
    primary_color: str = Field(max_length=MAX_INPUT)


def get_public_brand(request: Request, session: DbSession) -> BrandService:
    return request.app.state.brand_service(session)


def get_admin_brand(request: Request, session: DbSession, context: AuditCtx) -> BrandService:
    return request.app.state.brand_service(session, context)


PublicBrand = Annotated[BrandService, Depends(get_public_brand)]
AdminBrand = Annotated[BrandService, Depends(get_admin_brand)]


def brand_fields(brand: Brand) -> dict[str, object]:
    c = brand.colors
    return {
        "name": brand.name,
        "short_name": brand.short_name,
        "tagline_uz": brand.tagline_uz,
        "tagline_ru": brand.tagline_ru,
        "colors": ColorsOut(
            primary=c.primary,
            primary_press=c.primary_press,
            primary_tint=c.primary_tint,
            primary_dark=c.primary_dark,
            primary_dark_press=c.primary_dark_press,
            primary_dark_tint=c.primary_dark_tint,
        ),
        "logo": LogoOut(s64=brand.logo[64], s192=brand.logo[192], s512=brand.logo[512])
        if brand.logo
        else None,
        "version": brand.version,
    }


def admin_out(brand: Brand) -> AdminBrandOut:
    return AdminBrandOut(**brand_fields(brand), logo_uploaded=brand.logo_uploaded)


@public_router.get("/brand", response_model=BrandOut)
async def public_brand(brand: PublicBrand, store: RequestStore, response: Response) -> BrandOut:
    response.headers["Cache-Control"] = NO_CACHE["Cache-Control"]
    return BrandOut(**brand_fields(await brand.get(store)))


@public_router.get("/manifest.webmanifest")
async def public_manifest(brand: PublicBrand, store: RequestStore) -> Response:
    body = json.dumps(manifest(await brand.get(store)), ensure_ascii=False)
    return Response(content=body, media_type=MANIFEST_TYPE, headers=NO_CACHE)


@admin_router.get("", response_model=AdminBrandOut)
async def read_brand(claims: AdminClaims, brand: AdminBrand) -> AdminBrandOut:
    return admin_out(await brand.get(claims.store_id))


@admin_router.put("", response_model=AdminBrandOut)
async def update_brand(body: BrandIn, claims: AdminClaims, brand: AdminBrand) -> AdminBrandOut:
    return admin_out(
        await brand.update(
            claims.store_id,
            body.name,
            body.short_name,
            body.tagline_uz,
            body.tagline_ru,
            body.primary_color,
        )
    )


@admin_router.post("/logo", response_model=AdminBrandOut)
async def upload_logo(
    claims: AdminClaims, brand: AdminBrand, file: Annotated[UploadFile, File()]
) -> AdminBrandOut:
    data = await file.read(MAX_LOGO_BYTES + 1)
    return admin_out(await brand.set_logo(claims.store_id, data))


@admin_router.delete("/logo", response_model=AdminBrandOut)
async def remove_logo(claims: AdminClaims, brand: AdminBrand) -> AdminBrandOut:
    return admin_out(await brand.remove_logo(claims.store_id))
