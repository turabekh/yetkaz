import uuid

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role
from app.core.catalog.entities import AliasSource, Category, ProductAlias
from app.core.ids import new_id
from app.infra.db.models import (
    AuditLogRow,
    ProductAliasRow,
    ProductRow,
    RefreshTokenRow,
    StoreRow,
    UserRow,
)
from app.infra.db.repos.catalog import SqlCategoryRepo, SqlProductAliasRepo
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import PASSWORD, SECRET, add_user, login

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

URL = "/api/admin/products"


def body(name: str = "Non", **extra) -> dict:
    return {"name_uz": name, "name_ru": f"{name}-ru", "unit": "piece", "price": 4000, **extra}


async def create(client, name: str = "Non", **extra) -> dict:
    response = await client.post(URL, json=body(name, **extra))
    assert response.status_code == 201, response.text
    return response.json()


async def add_category(db_session, store_id: str, name: str, parent_id: str | None = None) -> str:
    category = Category(new_id(), store_id, name, f"{name}-ru", parent_id)
    await SqlCategoryRepo(db_session).add(category)
    return category.id


async def audit_rows(db_session: AsyncSession, action: str) -> list[AuditLogRow]:
    rows = await db_session.scalars(
        select(AuditLogRow).where(AuditLogRow.action == action).order_by(AuditLogRow.created_at)
    )
    return list(rows)


async def test_create_with_every_field_returns_201_and_detail(client, store_id, db_session):
    await login(client)
    category_id = await add_category(db_session, store_id, "Sut")
    created = await create(
        client,
        "Pishloq",
        unit="kg",
        step="0.25",
        is_weighed=True,
        price=85000,
        category_id=category_id,
        shelf_location="A-3",
        track_expiry=True,
        low_stock_threshold=2.5,
        active=False,
        aliases=["syr"],
    )
    assert {k: created[k] for k in ("unit", "step", "is_weighed", "price", "category_id")} == {
        "unit": "kg",
        "step": "0.250",
        "is_weighed": True,
        "price": 85000,
        "category_id": category_id,
    }
    assert (created["shelf_location"], created["low_stock_threshold"]) == ("A-3", "2.500")
    assert (created["track_expiry"], created["active"]) == (True, False)
    assert [(a["text"], a["source"], a["hits"]) for a in created["aliases"]] == [
        ("syr", "manual", 0)
    ]
    fetched = await client.get(f"{URL}/{created['id']}")
    assert fetched.json() == created
    assert len(await audit_rows(db_session, "product.create")) == 1


async def test_patch_edits_every_field(client, store_id, db_session):
    await login(client)
    created = await create(client)
    category_id = await add_category(db_session, store_id, "Ichimlik")
    changes = {
        "name_uz": "Suv",
        "name_ru": "Вода",
        "unit": "l",
        "step": "0.5",
        "is_weighed": True,
        "price": 3000,
        "category_id": category_id,
        "shelf_location": "B-1",
        "track_expiry": True,
        "low_stock_threshold": "3",
        "active": False,
    }
    response = await client.patch(f"{URL}/{created['id']}", json=changes)
    assert response.status_code == 200, response.text
    updated = response.json()
    assert {k: updated[k] for k in changes} == {
        **changes,
        "step": "0.500",
        "low_stock_threshold": "3.000",
    }
    row = await db_session.get(ProductRow, created["id"])
    assert (row.name_uz, row.price, row.unit) == ("Suv", 3000, "l")


async def test_price_change_is_audit_logged_as_product_price(client, store_id, db_session):
    await login(client)
    created = await create(client, price=4000)
    await client.patch(f"{URL}/{created['id']}", json={"price": 4500})
    await client.patch(f"{URL}/{created['id']}", json={"shelf_location": "C-2"})
    price_rows = await audit_rows(db_session, "product.price")
    assert [(r.entity, r.entity_id, r.before, r.after) for r in price_rows] == [
        ("product", created["id"], {"price": 4000}, {"price": 4500})
    ]
    filtered = await client.get("/api/admin/audit", params={"action": "product.price"})
    assert filtered.status_code == 200
    assert [i["after"] for i in filtered.json()["items"]] == [{"price": 4500}]


async def test_price_must_be_a_strict_integer(client, store_id):
    await login(client)
    for price in (10.5, "4000", -1, 2**53, True):
        response = await client.post(URL, json=body(price=price))
        assert response.status_code == 422, price


async def test_rule_errors_map_to_codes(client, store_id):
    await login(client)
    created = await create(client)
    cases = [
        (body("Guruch", is_weighed=True), "product.weighed_unit"),
        (body("Guruch", step="0"), "product.step_invalid"),
        (body("Guruch", category_id=new_id()), "product.category_not_found"),
        (body("Non"), "product.name_taken"),
        (body("   "), "product.name_invalid"),
    ]
    for payload, code in cases:
        response = await client.post(URL, json=payload)
        assert response.json()["code"] == code, (payload, response.text)
    missing = await client.patch(f"{URL}/{new_id()}", json={"price": 1})
    assert (missing.status_code, missing.json()["code"]) == (404, "product.not_found")
    bad = await client.patch(f"{URL}/{created['id']}", json={"step": "NaN"})
    assert bad.status_code == 422
    assert (await client.get(f"{URL}/not-a-uuid")).status_code == 422


async def test_list_search_category_status_filters_and_paging(client, store_id, db_session):
    await login(client)
    drinks = await add_category(db_session, store_id, "Ichimlik")
    water = await add_category(db_session, store_id, "Suv", drinks)
    bread = await add_category(db_session, store_id, "Non")
    await create(client, "Coca-Cola", category_id=drinks)
    await create(client, "Nestle suv", category_id=water)
    await create(client, "O\u2018rik", category_id=bread, active=False)

    async def names(**params) -> list[str]:
        response = await client.get(URL, params=params)
        assert response.status_code == 200, response.text
        return [i["name_uz"] for i in response.json()["items"]]

    assert await names() == ["Coca-Cola", "Nestle suv", "O\u2018rik"]
    assert await names(category_id=drinks) == ["Coca-Cola", "Nestle suv"]
    assert await names(category_id=water) == ["Nestle suv"]
    assert await names(status="inactive") == ["O\u2018rik"]
    assert await names(status="active") == ["Coca-Cola", "Nestle suv"]
    for variant in ("o'rik", "O`RIK", "o\u02bbr", "o\u2019rik"):
        assert await names(q=variant) == ["O\u2018rik"], variant
    assert await names(q="suv nestle") == ["Nestle suv"]
    assert await names(q="100%") == []
    page = (await client.get(URL, params={"limit": 1, "offset": 1})).json()
    assert ([i["name_uz"] for i in page["items"]], page["total"]) == (["Nestle suv"], 3)
    assert (await client.get(URL, params={"limit": 101})).status_code == 422
    assert (await client.get(URL, params={"status": "gone"})).status_code == 422


async def test_search_text_follows_alias_changes_and_keeps_learned(client, store_id, db_session):
    await login(client)
    created = await create(client, aliases=["bulka"])
    await SqlProductAliasRepo(db_session).add(
        ProductAlias(new_id(), store_id, created["id"], "nonchik", AliasSource.LEARNED, 2)
    )
    response = await client.patch(f"{URL}/{created['id']}", json={"aliases": ["Patir"]})
    assert response.status_code == 200, response.text
    row = await db_session.get(ProductRow, created["id"])
    await db_session.refresh(row)
    assert row.search_text == "non non-ru patir nonchik"
    texts = await db_session.scalars(
        select(ProductAliasRow.text).where(ProductAliasRow.product_id == created["id"])
    )
    assert sorted(texts) == ["Patir", "nonchik"]
    found = (await client.get(URL, params={"q": "patir"})).json()["items"]
    assert [i["id"] for i in found] == [created["id"]]


async def test_picker_gets_403_on_products(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    assert (await client.get(URL)).status_code == 403
    assert (await client.post(URL, json=body())).status_code == 403


async def test_other_store_products_are_invisible_and_404(client, store_id, db_session):
    other = StoreRow(id=new_id(), name="Boshqa", slug=f"other-{uuid.uuid4().hex[:8]}")
    db_session.add(other)
    await db_session.flush()
    foreign = ProductRow(
        id=new_id(),
        store_id=other.id,
        name_uz="Begona",
        name_ru="Чужой",
        unit="piece",
        step=1,
        is_weighed=False,
        price=1,
        track_expiry=False,
        active=True,
        search_text="begona",
    )
    db_session.add(foreign)
    await db_session.flush()
    foreign_category = await add_category(db_session, other.id, "Begona")
    await login(client)
    assert (await client.get(URL, params={"q": "begona"})).json()["items"] == []
    assert (await client.get(f"{URL}/{foreign.id}")).status_code == 404
    patched = await client.patch(f"{URL}/{foreign.id}", json={"price": 2})
    assert patched.status_code == 404
    response = await client.post(URL, json=body(category_id=foreign_category))
    assert response.json()["code"] == "product.category_not_found"


async def test_product_edit_is_committed_by_the_real_unit_of_work(migrated_database: str):
    settings = AppSettings(app_env="test", seed_on_startup=False)
    app = create_app(migrated_database, secret_key=SECRET, settings=settings)
    engine = app.state.engine
    try:
        async with app.state.unit_of_work() as session:
            await app.state.auth_service(session).ensure_store_and_owner("zara", PASSWORD)
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            await login(http)
            created = (await http.post(URL, json=body(aliases=["bulka"]))).json()
            await http.patch(f"{URL}/{created['id']}", json={"price": 5000, "aliases": ["patir"]})
        async with AsyncSession(engine) as fresh:
            row = await fresh.get(ProductRow, created["id"])
            price_rows = await fresh.scalars(
                select(AuditLogRow.after).where(AuditLogRow.action == "product.price")
            )
            assert (row.price, row.search_text) == (5000, "non non-ru patir")
            assert list(price_rows) == [{"price": 5000}]
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(AuditLogRow))
            await cleanup.execute(delete(ProductAliasRow))
            await cleanup.execute(delete(ProductRow))
            await cleanup.execute(delete(RefreshTokenRow))
            await cleanup.execute(delete(UserRow))
            await cleanup.execute(delete(StoreRow))
            await cleanup.commit()
        await engine.dispose()
