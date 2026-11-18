import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role
from app.core.catalog.entities import ProductBarcode
from app.core.catalog.errors import ProductBarcodeTaken
from app.core.ids import new_id
from app.infra.db.models import (
    AuditLogRow,
    ProductBarcodeRow,
    ProductRow,
    RefreshTokenRow,
    StoreRow,
    UserRow,
)
from app.infra.db.repos.catalog import SqlProductBarcodeRepo
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import PASSWORD, SECRET, add_user, login
from tests.integration.test_f102_products_api import URL, audit_rows, body, create

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

LOOKUP = "/api/staff/barcodes"


async def test_product_keeps_several_barcodes_sorted_in_detail(client, store_id, db_session):
    await login(client)
    created = await create(client, barcodes=["4780000000024", " 0012345678905 "])
    assert created["barcodes"] == ["0012345678905", "4780000000024"]
    fetched = (await client.get(f"{URL}/{created['id']}")).json()
    assert fetched["barcodes"] == ["0012345678905", "4780000000024"]
    codes = await db_session.scalars(
        select(ProductBarcodeRow.code).where(ProductBarcodeRow.product_id == created["id"])
    )
    assert sorted(codes) == ["0012345678905", "4780000000024"]


async def test_barcode_is_unique_within_the_store(client, store_id):
    await login(client)
    await create(client, "Non", barcodes=["111"])
    response = await client.post(URL, json=body("Sut", barcodes=["111"]))
    assert (response.status_code, response.json()["code"]) == (409, "product.barcode_taken")
    other = await create(client, "Sut")
    attached = await client.post(f"{URL}/{other['id']}/barcodes", json={"code": "111"})
    assert (attached.status_code, attached.json()["code"]) == (409, "product.barcode_taken")
    assert attached.json()["fields"] == {"code": "taken"}


async def test_unique_constraint_maps_to_barcode_taken(client, store_id, db_session):
    await login(client)
    first = await create(client, "Non")
    second = await create(client, "Sut")
    db_session.add(
        ProductBarcodeRow(id=new_id(), store_id=store_id, product_id=first["id"], code="9")
    )
    await db_session.flush()
    with pytest.raises(ProductBarcodeTaken) as error:
        await SqlProductBarcodeRepo(db_session).add(
            ProductBarcode(new_id(), store_id, second["id"], "9")
        )
    assert error.value.fields == {"code": "taken"}


async def test_another_store_may_use_the_same_code(client, store_id, db_session):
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
    db_session.add(
        ProductBarcodeRow(id=new_id(), store_id=other.id, product_id=foreign.id, code="777")
    )
    await db_session.flush()
    await login(client)
    assert (await client.get(f"{LOOKUP}/777")).status_code == 404
    created = await create(client, barcodes=["777"])
    found = (await client.get(f"{LOOKUP}/777")).json()
    assert found["product"]["id"] == created["id"]


async def test_picker_looks_up_a_known_code_and_gets_404_for_unknown(client, store_id, db_session):
    await login(client)
    created = await create(client, "Non", barcodes=["0042", "ABC/1"])
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    response = await client.get(f"{LOOKUP}/0042")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "product": {
            "id": created["id"],
            "name_uz": "Non",
            "name_ru": "Non-ru",
            "unit": "piece",
            "step": "1.000",
            "is_weighed": False,
            "price": 4000,
            "active": True,
            "barcodes": ["0042", "ABC/1"],
        }
    }
    assert (await client.get(f"{LOOKUP}/ABC/1")).json()["product"]["id"] == created["id"]
    missing = await client.get(f"{LOOKUP}/42")
    assert (missing.status_code, missing.json()["code"]) == (404, "barcode.not_found")
    assert (
        await client.post(f"{URL}/{created['id']}/barcodes", json={"code": "1"})
    ).status_code == 403


async def test_lookup_requires_sign_in(client, store_id):
    assert (await client.get(f"{LOOKUP}/0042")).status_code == 401


async def test_attach_and_remove_write_audit_rows(client, store_id, db_session):
    await login(client)
    created = await create(client)
    attached = await client.post(f"{URL}/{created['id']}/barcodes", json={"code": " 0042 "})
    assert (attached.status_code, attached.json()["barcodes"]) == (201, ["0042"])
    again = await client.post(f"{URL}/{created['id']}/barcodes", json={"code": "0042"})
    assert again.status_code == 201
    removed = await client.delete(f"{URL}/{created['id']}/barcodes/0042")
    assert (removed.status_code, removed.json()["barcodes"]) == (200, [])
    gone = await client.delete(f"{URL}/{created['id']}/barcodes/0042")
    assert (gone.status_code, gone.json()["code"]) == (404, "barcode.not_found")
    assert [r.after for r in await audit_rows(db_session, "product.barcode_add")] == [
        {"code": "0042"}
    ]
    assert [r.before for r in await audit_rows(db_session, "product.barcode_remove")] == [
        {"code": "0042"}
    ]


async def test_invalid_barcode_is_rejected_with_its_code(client, store_id):
    await login(client)
    created = await create(client)
    bad = await client.post(f"{URL}/{created['id']}/barcodes", json={"code": "12 34"})
    assert (bad.status_code, bad.json()["code"]) == (422, "product.barcode_invalid")
    patched = await client.patch(f"{URL}/{created['id']}", json={"barcodes": ["ok", "kod é"]})
    assert patched.json()["code"] == "product.barcode_invalid"


async def test_patch_barcodes_audits_the_set_change(client, store_id, db_session):
    await login(client)
    created = await create(client, barcodes=["111"])
    await client.patch(f"{URL}/{created['id']}", json={"barcodes": ["222", "111"]})
    await client.patch(f"{URL}/{created['id']}", json={"barcodes": ["111", "222"]})
    rows = await audit_rows(db_session, "product.update")
    assert [(r.before, r.after) for r in rows] == [
        ({"barcodes": ["111"]}, {"barcodes": ["111", "222"]})
    ]


async def test_list_q_matches_an_exact_barcode(client, store_id):
    await login(client)
    created = await create(client, "Non", barcodes=["4780000000017"])
    await create(client, "Sut")
    found = (await client.get(URL, params={"q": " 4780000000017 "})).json()
    assert [i["id"] for i in found["items"]] == [created["id"]]
    assert (await client.get(URL, params={"q": "478000"})).json()["items"] == []


async def test_attached_barcode_is_committed_by_the_real_unit_of_work(migrated_database: str):
    settings = AppSettings(app_env="test", seed_on_startup=False)
    app = create_app(migrated_database, secret_key=SECRET, settings=settings)
    engine = app.state.engine
    try:
        async with app.state.unit_of_work() as session:
            await app.state.auth_service(session).ensure_store_and_owner("zara", PASSWORD)
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            await login(http)
            created = (await http.post(URL, json=body())).json()
            await http.post(f"{URL}/{created['id']}/barcodes", json={"code": "0042"})
            looked = await http.get(f"{LOOKUP}/0042")
            assert looked.json()["product"]["id"] == created["id"]
        async with AsyncSession(engine) as fresh:
            codes = await fresh.scalars(select(ProductBarcodeRow.code))
            assert list(codes) == ["0042"]
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(AuditLogRow))
            await cleanup.execute(delete(ProductBarcodeRow))
            await cleanup.execute(delete(ProductRow))
            await cleanup.execute(delete(RefreshTokenRow))
            await cleanup.execute(delete(UserRow))
            await cleanup.execute(delete(StoreRow))
            await cleanup.commit()
        await engine.dispose()
