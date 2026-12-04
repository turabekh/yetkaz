import pytest
from sqlalchemy import select, update

from app.core.accounts.entities import Role
from app.infra.db.models import AuditLogRow, ProductRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f102_products_api import add_category
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f204_catalog_api import add_product, receive, set_setting

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

ZONES = "/api/admin/delivery-zones"
ZONE = {
    "name": "Markaz",
    "centre_lat": "40.782100",
    "centre_lng": "72.344200",
    "radius_km": "3",
    "fee": 8000,
}
INSIDE = {"lat": "40.790000", "lng": "72.344200", "landmark": "Eski bozor yonida"}
OUTSIDE = {"lat": "41.300000", "lng": "69.240000", "landmark": "Toshkent markazi"}


async def audit_actions(db_session) -> list[str]:
    rows = await db_session.scalars(
        select(AuditLogRow.action).where(AuditLogRow.action.like("delivery_zone.%"))
    )
    return sorted(rows)


async def admin_zone(client, **extra):
    await f007.login(client)
    response = await client.post(ZONES, json={**ZONE, **extra})
    client.cookies.clear()
    return response


@pytest.fixture
async def shop(application, db_session, store_id):
    food = await add_category(db_session, store_id, "Oziq")
    olma = await add_product(db_session, store_id, "Olma", food)
    anor = await add_product(db_session, store_id, "Anor", food)
    await receive(application, db_session, store_id, olma, "10")
    await receive(application, db_session, store_id, anor, "10")
    return {"olma": olma, "anor": anor}


async def test_admin_creates_lists_updates_and_deletes_zones_with_audit(
    client, store_id, db_session
):
    await f007.login(client)
    created = await client.post(ZONES, json={**ZONE, "free_from": 150000})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body == {
        "id": body["id"],
        "name": "Markaz",
        "centre_lat": "40.782100",
        "centre_lng": "72.344200",
        "radius_km": "3.00",
        "fee": 8000,
        "free_from": 150000,
        "active": True,
        "yandex_only": False,
    }
    patched = await client.patch(f"{ZONES}/{body['id']}", json={"fee": 9000, "free_from": None})
    assert patched.status_code == 200
    assert (patched.json()["fee"], patched.json()["free_from"]) == (9000, None)
    items = (await client.get(ZONES)).json()["items"]
    assert [i["id"] for i in items] == [body["id"]]
    assert (await client.delete(f"{ZONES}/{body['id']}")).status_code == 204
    assert (await client.get(ZONES)).json()["items"] == []
    assert await audit_actions(db_session) == [
        "delivery_zone.create",
        "delivery_zone.delete",
        "delivery_zone.update",
    ]


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({**ZONE, "radius_km": "0"}, 422, None),
        ({**ZONE, "radius_km": "51"}, 422, None),
        ({**ZONE, "radius_km": "NaN"}, 422, None),
        ({**ZONE, "fee": -1}, 422, None),
        ({**ZONE, "fee": 2**53}, 422, None),
        ({**ZONE, "fee": "8000"}, 422, None),
        ({**ZONE, "centre_lat": "91"}, 422, None),
        ({**ZONE, "name": "   "}, 422, "delivery.zone_invalid"),
        ({**ZONE, "colour": "red"}, 422, None),
    ],
)
async def test_create_rejects_bad_input(client, store_id, body, status, code):
    await f007.login(client)
    response = await client.post(ZONES, json=body)
    assert response.status_code == status, response.text
    if code:
        assert response.json()["code"] == code


async def test_duplicate_name_is_409_case_insensitive(client, store_id):
    await f007.login(client)
    assert (await client.post(ZONES, json=ZONE)).status_code == 201
    response = await client.post(ZONES, json={**ZONE, "name": "MARKAZ"})
    assert response.status_code == 409
    assert response.json()["code"] == "delivery.zone_name_taken"


async def test_unknown_zone_is_404_and_bad_id_422(client, store_id):
    await f007.login(client)
    missing = "018f0000-0000-7000-8000-000000000000"
    response = await client.patch(f"{ZONES}/{missing}", json={"fee": 1})
    assert response.status_code == 404
    assert response.json()["code"] == "delivery.zone_not_found"
    assert (await client.delete(f"{ZONES}/not-a-uuid")).status_code == 422


async def test_picker_and_customer_get_403_on_admin_zone_routes(client, store_id, db_session):
    await f007.add_user(db_session, store_id, "sam", [Role.PICKER])
    await f007.login(client, "sam")
    assert (await client.get(ZONES)).status_code == 403
    assert (await client.post(ZONES, json=ZONE)).status_code == 403
    client.cookies.clear()
    await register(client)
    assert (await client.get(ZONES)).status_code == 403


async def test_public_zones_list_only_active_with_effective_free_from(
    application, client, store_id, db_session
):
    await set_setting(application, db_session, store_id, "delivery.free_from", 200000)
    await admin_zone(client)
    await admin_zone(client, name="Yopiq", active=False)
    response = await client.get("/api/public/delivery-zones")
    assert response.status_code == 200
    items = response.json()["items"]
    assert [(i["name"], i["fee"], i["free_from"], i["radius_km"]) for i in items] == [
        ("Markaz", 8000, 200000, "3.00")
    ]


async def test_cart_delivery_quotes_default_address_with_unflagged_subtotal(
    client, shop, db_session
):
    zone = (await admin_zone(client, free_from=100000)).json()
    await register(client)
    await client.post("/api/me/addresses", json=INSIDE)
    await client.put(f"/api/cart/items/{shop['olma']}", json={"qty": 1})
    await client.put(f"/api/cart/items/{shop['anor']}", json={"qty": 2})
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == shop["anor"]).values(active=False)
    )
    response = await client.get("/api/cart/delivery")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["deliverable"] is True
    assert body["zone"] == {"id": zone["id"], "name": "Markaz"}
    assert (body["subtotal"], body["fee"], body["total"]) == (12000, 8000, 20000)
    assert (body["free"], body["free_from"]) == (False, 100000)
    assert body["distance_km"] == "0.88"
    assert response.headers["cache-control"] == "no-store"


async def test_cart_delivery_is_free_from_the_zone_amount(client, shop):
    await admin_zone(client, free_from=10000)
    await register(client)
    await client.post("/api/me/addresses", json=INSIDE)
    await client.put(f"/api/cart/items/{shop['olma']}", json={"qty": 1})
    body = (await client.get("/api/cart/delivery")).json()
    assert (body["fee"], body["free"], body["total"]) == (0, True, 12000)


async def test_address_outside_every_zone_is_200_not_deliverable(client, shop):
    await admin_zone(client)
    await register(client)
    inside = (await client.post("/api/me/addresses", json=INSIDE)).json()
    outside = (await client.post("/api/me/addresses", json=OUTSIDE)).json()
    response = await client.get("/api/cart/delivery", params={"address_id": outside["id"]})
    assert response.status_code == 200
    assert response.json() == {
        "deliverable": False,
        "address_id": outside["id"],
        "subtotal": 0,
        "code": "delivery.outside_zones",
        "zone": None,
        "fee": None,
        "free_from": None,
        "free": None,
        "distance_km": None,
        "total": None,
        "requires_prepayment": None,
    }
    chosen = await client.get("/api/cart/delivery", params={"address_id": inside["id"]})
    assert chosen.json()["deliverable"] is True


async def test_no_address_is_409_and_foreign_address_is_404(client, shop):
    await admin_zone(client)
    await register(client)
    mine = (await client.post("/api/me/addresses", json=INSIDE)).json()
    client.cookies.clear()
    await register(client, phone="+998 90 111 22 33")
    response = await client.get("/api/cart/delivery")
    assert response.status_code == 409
    assert response.json()["code"] == "delivery.no_address"
    foreign = await client.get("/api/cart/delivery", params={"address_id": mine["id"]})
    assert foreign.status_code == 404
    assert foreign.json()["code"] == "address.not_found"
    bad = await client.get("/api/cart/delivery", params={"address_id": "nope"})
    assert bad.status_code == 422


async def test_staff_get_403_and_anonymous_401_on_cart_delivery(client, store_id):
    assert (await client.get("/api/cart/delivery")).status_code == 401
    await f007.login(client)
    response = await client.get("/api/cart/delivery")
    assert response.status_code == 403
    assert response.json()["code"] == "delivery.customers_only"


async def test_admin_marks_zone_yandex_only_and_it_is_audited(client, store_id, db_session):
    await f007.login(client)
    created = (await client.post(ZONES, json={**ZONE, "yandex_only": True})).json()
    assert created["yandex_only"] is True
    patched = await client.patch(f"{ZONES}/{created['id']}", json={"yandex_only": False})
    assert patched.json()["yandex_only"] is False
    rows = (
        await db_session.scalars(
            select(AuditLogRow).where(
                AuditLogRow.store_id == store_id,
                AuditLogRow.entity_id == created["id"],
                AuditLogRow.action == "delivery_zone.update",
            )
        )
    ).all()
    assert [(r.before["yandex_only"], r.after["yandex_only"]) for r in rows] == [(True, False)]
    assert (await client.delete(f"{ZONES}/{created['id']}")).status_code == 204
