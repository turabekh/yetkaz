import io

import pytest
from PIL import Image
from sqlalchemy import select, update

from app.api.upload_limit import LOGO_UPLOAD_LIMIT
from app.core.accounts.entities import Role
from app.infra.db.models import AuditLogRow, StoreBrandRow, StoreRow
from tests.integration import test_f007_auth_api as f007
from tests.integration import test_f104_photos_api as f104
from tests.integration.test_f007_auth_api import add_user, login
from tests.unit.test_f104_photos import image_bytes

clock = f007.clock
store_id = f007.store_id
application = f104.application
client = f104.client

ADMIN = "/api/admin/brand"
PUBLIC = "/api/public/brand"
MANIFEST = "/api/public/manifest.webmanifest"
STOCK_ICONS = [
    "/icons/icon-192x192.png",
    "/icons/icon-512x512.png",
    "/icons/icon-maskable-512x512.png",
]
DEFAULT_COLORS = {
    "primary": "#0B6E4F",
    "primary_press": "#0A6146",
    "primary_tint": "#E7F0ED",
    "primary_dark": "#43C29A",
    "primary_dark_press": "#38AC88",
    "primary_dark_tint": "#19392F",
}


def body(**changes):
    base = {
        "name": "Ali Market",
        "short_name": "Ali",
        "tagline_uz": "Tez yetkazamiz",
        "tagline_ru": "Доставим быстро",
        "primary_color": "#1D4ED8",
    }
    return {**base, **changes}


async def upload(http, data: bytes | None = None, kind: str = "image/png"):
    payload = image_bytes((300, 100), fmt="PNG") if data is None else data
    return await http.post(f"{ADMIN}/logo", files={"file": ("logo.png", payload, kind)})


async def audit_actions(db_session, store: str) -> list[str]:
    rows = await db_session.scalars(
        select(AuditLogRow.action).where(
            AuditLogRow.store_id == store, AuditLogRow.action.like("brand.%")
        )
    )
    return sorted(rows)


async def test_fresh_shop_has_default_brand_no_logo_and_stock_manifest_icons(client, store_id):
    response = await client.get(PUBLIC)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-cache"
    brand = response.json()
    assert brand["name"] == "Yetkaz"
    assert brand["short_name"] == "Yetkaz"
    assert (brand["tagline_uz"], brand["tagline_ru"]) == ("", "")
    assert brand["colors"] == DEFAULT_COLORS
    assert brand["logo"] is None
    assert brand["version"]
    manifest = await client.get(MANIFEST)
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    assert manifest.headers["cache-control"] == "no-cache"
    data = manifest.json()
    assert [icon["src"] for icon in data["icons"]] == STOCK_ICONS
    assert data["name"] == "Yetkaz"
    assert data["theme_color"] == "#0B6E4F"
    assert data["background_color"] == "#F3F5F2"
    assert (data["start_url"], data["scope"], data["id"]) == ("/", "/", "/")
    assert (data["display"], data["lang"]) == ("standalone", "uz")
    assert (await client.get("/api/files/brand/192")).status_code == 404


async def test_update_is_read_back_on_admin_public_and_manifest_and_changes_version(
    client, store_id, db_session
):
    await login(client)
    before = (await client.get(ADMIN)).json()
    assert before["logo_uploaded"] is False
    response = await client.put(ADMIN, json=body(primary_color="#1d4ed8"))
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["name"] == "Ali Market"
    assert updated["short_name"] == "Ali"
    assert updated["tagline_uz"] == "Tez yetkazamiz"
    assert updated["tagline_ru"] == "Доставим быстро"
    assert updated["colors"]["primary"] == "#1D4ED8"
    assert updated["version"] != before["version"]
    assert (await client.get(ADMIN)).json() == updated
    public = (await client.get(PUBLIC)).json()
    assert public == {k: v for k, v in updated.items() if k != "logo_uploaded"}
    manifest = (await client.get(MANIFEST)).json()
    assert manifest["name"] == "Ali Market"
    assert manifest["short_name"] == "Ali"
    assert manifest["description"] == "Tez yetkazamiz"
    assert manifest["theme_color"] == "#1D4ED8"
    assert await audit_actions(db_session, store_id) == ["brand.update"]


async def test_empty_short_name_falls_back_to_the_name_cut_to_twelve(client, store_id):
    await login(client)
    response = await client.put(ADMIN, json=body(name="Ali Market Andijon", short_name=""))
    assert response.json()["short_name"] == "Ali Market A"


@pytest.mark.parametrize(
    ("changes", "fields"),
    [
        ({"primary_color": "#FFFFFF"}, {"primary_color": "too_light"}),
        ({"primary_color": "#43C295"}, {"primary_color": "too_light"}),
        ({"primary_color": "blue"}, {"primary_color": "invalid"}),
        ({"primary_color": "#12345"}, {"primary_color": "invalid"}),
        ({"short_name": "x" * 13}, {"short_name": "too_long"}),
        ({"tagline_uz": "x" * 81}, {"tagline_uz": "too_long"}),
        ({"tagline_ru": "x" * 81}, {"tagline_ru": "too_long"}),
        ({"name": "  "}, {"name": "required"}),
        (
            {"name": "", "primary_color": "nope"},
            {"name": "required", "primary_color": "invalid"},
        ),
    ],
)
async def test_invalid_brand_values_are_refused_per_field_and_nothing_changes(
    client, store_id, db_session, changes, fields
):
    await login(client)
    response = await client.put(ADMIN, json=body(**changes))
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "brand.invalid"
    assert response.json()["fields"] == fields
    assert (await client.get(PUBLIC)).json()["name"] == "Yetkaz"
    assert await audit_actions(db_session, store_id) == []


async def test_logo_upload_makes_three_square_pngs_with_versioned_urls(
    client, store_id, db_session
):
    await login(client)
    response = await upload(client)
    assert response.status_code == 200, response.text
    brand = response.json()
    assert brand["logo_uploaded"] is True
    assert brand["logo"] == {
        "s64": "/api/files/brand/64?v=1",
        "s192": "/api/files/brand/192?v=1",
        "s512": "/api/files/brand/512?v=1",
    }
    public = (await client.get(PUBLIC)).json()
    assert public["logo"] == brand["logo"]
    for size in (64, 192, 512):
        served = await client.get(f"/api/files/brand/{size}?v=1")
        assert served.status_code == 200
        assert served.headers["content-type"] == "image/png"
        assert "max-age=31536000" in served.headers["cache-control"]
        with Image.open(io.BytesIO(served.content)) as image:
            assert image.format == "PNG"
            assert image.size == (size, size)
            assert image.getpixel((size // 2, 0))[3] == 0
            assert image.getpixel((size // 2, size // 2))[3] == 255
    manifest = (await client.get(MANIFEST)).json()
    assert manifest["icons"] == [
        {
            "src": "/api/files/brand/192?v=1",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/api/files/brand/512?v=1",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "any",
        },
    ]
    assert (await client.get("/api/files/brand/100")).status_code == 404
    assert await audit_actions(db_session, store_id) == ["brand.logo_set"]


async def test_second_upload_bumps_the_version_and_delete_removes_the_logo(
    client, store_id, db_session, application
):
    await login(client)
    first = (await upload(client)).json()
    second = (await upload(client, image_bytes((50, 80), fmt="WEBP"), "image/webp")).json()
    assert second["logo"]["s64"] == "/api/files/brand/64?v=2"
    assert second["version"] != first["version"]
    removed = await client.delete(f"{ADMIN}/logo")
    assert removed.status_code == 200, removed.text
    assert removed.json()["logo"] is None
    assert removed.json()["logo_uploaded"] is False
    assert removed.json()["version"] not in (first["version"], second["version"])
    assert (await client.get(PUBLIC)).json()["logo"] is None
    assert (await client.get("/api/files/brand/64")).status_code == 404
    assert await application.state.file_storage.get(f"brand/{store_id}/logo-64.png") is None
    row = await db_session.get(StoreBrandRow, store_id, populate_existing=True)
    assert (row.logo_key, row.logo_version) == (None, 3)
    assert await audit_actions(db_session, store_id) == [
        "brand.logo_remove",
        "brand.logo_set",
        "brand.logo_set",
    ]
    again = await client.delete(f"{ADMIN}/logo")
    assert again.status_code == 200
    assert len(await audit_actions(db_session, store_id)) == 3


async def test_logo_that_is_not_an_image_or_too_large_is_refused(client, store_id):
    await login(client)
    bad = await upload(client, b"GIF89a not an image")
    assert bad.status_code == 422
    assert bad.json()["code"] == "brand.logo_invalid"
    empty = await upload(client, b"")
    assert empty.status_code == 422
    large = await upload(client, b"x" * (LOGO_UPLOAD_LIMIT + 1))
    assert large.status_code == 413
    assert large.json()["code"] == "brand.logo_too_large"
    over = await upload(client, b"x" * (2 * 1024 * 1024 + 1))
    assert over.status_code == 413
    assert (await client.get(PUBLIC)).json()["logo"] is None


async def test_two_shops_have_their_own_brand_manifest_and_logo(
    client, client_b, store_id, store_b
):
    await login(client)
    await client.put(ADMIN, json=body(name="Ali Market", primary_color="#1D4ED8"))
    await upload(client)
    theirs = (await client_b.get(PUBLIC)).json()
    assert theirs["colors"] == DEFAULT_COLORS
    assert theirs["name"] != "Ali Market"
    assert theirs["logo"] is None
    assert (await client_b.get("/api/files/brand/192?v=1")).status_code == 404
    assert [i["src"] for i in (await client_b.get(MANIFEST)).json()["icons"]] == STOCK_ICONS
    await login(client_b, "sam")
    response = await client_b.put(ADMIN, json=body(name="Sam Shop", primary_color="#B91C1C"))
    assert response.status_code == 200, response.text
    assert (await upload(client_b, image_bytes((40, 40), fmt="PNG"))).status_code == 200
    mine = (await client.get(PUBLIC)).json()
    assert (mine["name"], mine["colors"]["primary"]) == ("Ali Market", "#1D4ED8")
    theirs = (await client_b.get(PUBLIC)).json()
    assert (theirs["name"], theirs["colors"]["primary"]) == ("Sam Shop", "#B91C1C")
    assert (await client_b.get(MANIFEST)).json()["name"] == "Sam Shop"
    a = await client.get("/api/files/brand/64")
    b = await client_b.get("/api/files/brand/64")
    assert a.status_code == b.status_code == 200
    assert a.content != b.content


async def test_unknown_host_gets_tenant_unknown_host_on_public_brand_routes(
    db_session, client_b, store_b
):
    await db_session.execute(update(StoreRow).where(StoreRow.id == store_b).values(active=False))
    for path in (PUBLIC, MANIFEST, "/api/files/brand/64"):
        response = await client_b.get(path)
        assert response.status_code == 404, path
        assert response.json()["code"] == "tenant.unknown_host"


@pytest.mark.parametrize("role", [Role.OPERATOR, Role.PICKER, Role.COURIER, Role.CASHIER])
async def test_non_admin_roles_are_refused_on_admin_brand_routes(
    client, store_id, db_session, role
):
    await add_user(db_session, store_id, "ali", [role])
    await login(client, "ali")
    assert (await client.get(ADMIN)).status_code == 403
    assert (await client.put(ADMIN, json=body())).status_code == 403
    assert (await upload(client)).status_code == 403
    assert (await client.delete(f"{ADMIN}/logo")).status_code == 403


async def test_admin_brand_routes_need_a_session(client, store_id):
    assert (await client.get(ADMIN)).status_code == 401


async def test_brand_settings_are_listed_under_their_own_group(client, store_id):
    await login(client)
    items = (await client.get("/api/admin/settings")).json()["items"]
    groups = {i["key"]: i["group"] for i in items if i["key"].startswith("brand.")}
    assert groups == {
        "brand.short_name": "brand",
        "brand.tagline_uz": "brand",
        "brand.tagline_ru": "brand",
        "brand.primary_color": "brand",
    }
