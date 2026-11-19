import uuid
from decimal import Decimal

from sqlalchemy import func, select, update

from app.core.accounts.entities import Role
from app.infra.db.models import (
    AuditLogRow,
    FeatureFlagRow,
    OrderEventRow,
    OrderRow,
    ProductRow,
    StockLevelRow,
    StockReservationRow,
)
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f204_catalog_api import set_setting
from tests.integration.test_f208_delivery_api import INSIDE, OUTSIDE, admin_zone, shop

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

ORDERS = "/api/orders"


def item(product_id: str) -> str:
    return f"/api/cart/items/{product_id}"


async def ready(client, shop, qty="1"):
    await admin_zone(client)
    await register(client)
    address = (await client.post("/api/me/addresses", json=INSIDE)).json()
    await client.put(item(shop["olma"]), json={"qty": qty})
    return address


def body(address, **extra):
    return {
        "client_id": str(uuid.uuid4()),
        "address_id": address["id"],
        "payment_method": "cash",
        **extra,
    }


async def level(db_session, product_id):
    return await db_session.scalar(
        select(StockLevelRow)
        .where(StockLevelRow.product_id == product_id)
        .execution_options(populate_existing=True)
    )


async def count(db_session, model):
    return await db_session.scalar(select(func.count()).select_from(model))


async def test_placing_snapshots_prices_and_address_reserves_stock_numbers_and_confirms(
    client, shop, db_session
):
    address = await ready(client, shop, "2")
    before = await level(db_session, shop["olma"])
    assert (before.on_hand, before.reserved) == (Decimal("10.000"), Decimal("0.000"))
    response = await client.post(ORDERS, json=body(address, substitution_policy="best_match"))
    assert response.status_code == 201, response.text
    order = response.json()
    assert order["number"] == 1001
    assert order["status"] == "confirmed"
    assert (order["subtotal"], order["delivery_fee"], order["total"]) == (24000, 8000, 32000)
    assert order["substitution_policy"] == "best_match"
    assert (order["payment_method"], order["payment_status"]) == ("cash", "unpaid")
    assert order["delivery_zone_name"] == "Markaz"
    assert order["address"]["landmark"] == INSIDE["landmark"]
    assert order["items"] == [
        {
            "id": order["items"][0]["id"],
            "product_id": shop["olma"],
            "name_uz": "Olma",
            "name_ru": "Olma-ru",
            "unit": "kg",
            "requested_qty": "2.000",
            "unit_price": 12000,
            "line_total": 24000,
            "status": "pending",
            "picked_qty": None,
            "weight_approval": None,
            "substitute_for": None,
            "request": None,
        }
    ]
    after = await level(db_session, shop["olma"])
    assert (after.on_hand, after.reserved) == (Decimal("10.000"), Decimal("2.000"))
    reservation = await db_session.scalar(select(StockReservationRow))
    assert (reservation.ref_type, reservation.ref_id) == ("order", order["id"])
    event = await db_session.scalar(select(OrderEventRow))
    assert (event.from_status, event.to_status, event.event) == (None, "confirmed", "place")
    assert (await client.get("/api/cart")).json()["lines"] == []
    actions = await db_session.scalars(select(AuditLogRow.action))
    assert "order.place" in list(actions)
    await db_session.execute(update(ProductRow).values(price=99000))
    again = await client.get(f"{ORDERS}/{order['id']}")
    assert again.json()["items"][0]["unit_price"] == 12000
    await client.put(item(shop["olma"]), json={"qty": "1"})
    second = await client.post(ORDERS, json=body(address))
    assert second.json()["number"] == 1002


async def test_replaying_the_same_client_id_returns_the_same_order_once(client, shop, db_session):
    address = await ready(client, shop)
    payload = body(address)
    first = await client.post(ORDERS, json=payload)
    replay = await client.post(ORDERS, json=payload)
    assert (first.status_code, replay.status_code) == (201, 200)
    assert replay.json()["id"] == first.json()["id"]
    assert await count(db_session, OrderRow) == 1
    assert (await level(db_session, shop["olma"])).reserved == Decimal("1.000")


async def test_empty_cart_is_refused(client, shop):
    await admin_zone(client)
    await register(client)
    address = (await client.post("/api/me/addresses", json=INSIDE)).json()
    response = await client.post(ORDERS, json=body(address))
    assert (response.status_code, response.json()["code"]) == (409, "order.cart_empty")


async def test_inactive_line_is_refused_with_the_product_flagged(client, shop, db_session):
    address = await ready(client, shop)
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == shop["olma"]).values(active=False)
    )
    response = await client.post(ORDERS, json=body(address))
    assert response.json()["code"] == "order.lines_unavailable"
    assert response.json()["fields"] == {shop["olma"]: "unavailable"}


async def test_outside_address_is_refused_after_server_requote(client, shop):
    await ready(client, shop)
    outside = (await client.post("/api/me/addresses", json=OUTSIDE)).json()
    response = await client.post(ORDERS, json=body(outside, expected_total=20000))
    assert response.json()["code"] == "order.outside_zones"


async def test_foreign_address_is_not_found(client, shop):
    mine = await ready(client, shop)
    client.cookies.clear()
    await register(client, phone="+998 90 111 22 33")
    await client.put(item(shop["olma"]), json={"qty": "1"})
    response = await client.post(ORDERS, json=body(mine))
    assert (response.status_code, response.json()["code"]) == (404, "address.not_found")


async def test_subtotal_below_minimum_is_refused_with_the_minimum(
    application, client, shop, db_session, store_id
):
    await set_setting(application, db_session, store_id, "order.min_total", 50000)
    address = await ready(client, shop)
    response = await client.post(ORDERS, json=body(address))
    assert response.json()["code"] == "order.below_minimum"
    assert response.json()["fields"] == {"min_total": "50000"}


async def test_changed_total_returns_409_with_new_totals_and_no_order(client, shop, db_session):
    address = await ready(client, shop)
    response = await client.post(ORDERS, json=body(address, expected_total=15000))
    assert response.status_code == 409
    assert response.json()["code"] == "order.total_changed"
    assert response.json()["fields"] == {
        "subtotal": "12000",
        "delivery_fee": "8000",
        "total": "20000",
    }
    assert await count(db_session, OrderRow) == 0
    ok = await client.post(ORDERS, json=body(address, expected_total=20000))
    assert ok.status_code == 201


async def test_insufficient_stock_refuses_with_the_product_flagged(client, shop, db_session):
    address = await ready(client, shop, "8")
    await db_session.execute(
        update(StockLevelRow).where(StockLevelRow.product_id == shop["olma"]).values(reserved=5)
    )
    response = await client.post(ORDERS, json=body(address))
    assert (response.status_code, response.json()["code"]) == (409, "order.insufficient_stock")
    assert response.json()["fields"] == {shop["olma"]: "insufficient"}


async def test_transfer_is_refused_until_a_card_is_set(
    application, client, shop, db_session, store_id
):
    address = await ready(client, shop)
    refused = await client.post(ORDERS, json=body(address, payment_method="transfer"))
    assert refused.json()["code"] == "order.payment_invalid"
    await set_setting(
        application, db_session, store_id, "payment.transfer_card", "8600 **** 1234 Ali"
    )
    options = (await client.get("/api/checkout/options")).json()
    assert options["payment_methods"] == ["cash", "transfer"]
    assert options["transfer_card"] == "8600 **** 1234 Ali"
    assert options["default_address"]["id"] == address["id"]
    placed = await client.post(ORDERS, json=body(address, payment_method="transfer"))
    assert placed.json()["payment_method"] == "transfer"


async def test_checkout_options_hide_transfer_and_show_min_total(client, shop):
    await ready(client, shop)
    options = (await client.get("/api/checkout/options")).json()
    assert options["payment_methods"] == ["cash"]
    assert options["transfer_card"] is None
    assert options["min_total"] == 0
    assert options["substitution_policies"] == ["call_me", "best_match", "no_substitute"]


async def test_placing_while_impersonating_is_refused(client, shop, db_session):
    address = await ready(client, shop)
    customer_id = (await client.get("/api/auth/me")).json()["id"]
    client.cookies.clear()
    await f007.login(client)
    assert (await client.post(f"/api/admin/impersonate/{customer_id}")).status_code == 200
    response = await client.post(ORDERS, json=body(address))
    assert (response.status_code, response.json()["code"]) == (403, "order.impersonation_blocked")
    assert await count(db_session, OrderRow) == 0


async def test_staff_get_403_on_order_routes(client, store_id, db_session):
    await f007.add_user(db_session, store_id, "sam", [Role.PICKER])
    await f007.login(client, "sam")
    assert (await client.get(ORDERS)).status_code == 403
    assert (await client.get("/api/checkout/options")).status_code == 403


async def test_customers_see_only_their_own_orders_newest_first(client, shop):
    address = await ready(client, shop)
    first = (await client.post(ORDERS, json=body(address))).json()
    await client.put(item(shop["olma"]), json={"qty": "1"})
    second = (await client.post(ORDERS, json=body(address))).json()
    page = (await client.get(ORDERS, params={"limit": 1})).json()
    assert [o["id"] for o in page["items"]] == [second["id"]]
    rest = (await client.get(ORDERS, params={"cursor": page["next_cursor"]})).json()
    assert [o["id"] for o in rest["items"]] == [first["id"]]
    assert rest["next_cursor"] is None
    client.cookies.clear()
    await register(client, phone="+998 90 111 22 33")
    assert (await client.get(ORDERS)).json()["items"] == []
    other = await client.get(f"{ORDERS}/{first['id']}")
    assert (other.status_code, other.json()["code"]) == (404, "order.not_found")
    assert (await client.get(f"{ORDERS}/nope")).status_code == 422


async def test_another_customer_reusing_a_client_id_gets_not_found_and_nothing_leaks(
    client, shop, db_session
):
    address = await ready(client, shop)
    payload = body(address)
    first = (await client.post(ORDERS, json=payload)).json()
    client.cookies.clear()
    await register(client, phone="+998 90 111 22 33")
    own = (await client.post("/api/me/addresses", json=INSIDE)).json()
    await client.put(item(shop["olma"]), json={"qty": "1"})
    response = await client.post(ORDERS, json={**payload, "address_id": own["id"]})
    assert (response.status_code, response.json()["code"]) == (404, "order.not_found")
    assert first["id"] not in response.text
    assert str(first["number"]) not in response.text
    assert await count(db_session, OrderRow) == 1
    assert len((await client.get("/api/cart")).json()["lines"]) == 1


async def test_retry_with_a_different_body_returns_the_original_order_unchanged(
    client, shop, db_session
):
    address = await ready(client, shop)
    payload = body(address)
    first = (await client.post(ORDERS, json=payload)).json()
    await client.put(item(shop["olma"]), json={"qty": "3"})
    changed = {
        **payload,
        "substitution_policy": "no_substitute",
        "note": "boshqa",
        "expected_total": 1,
    }
    replay = await client.post(ORDERS, json=changed)
    assert replay.status_code == 200
    assert replay.json() == first
    assert await count(db_session, OrderRow) == 1
    assert (await level(db_session, shop["olma"])).reserved == Decimal("1.000")


async def test_ordering_paused_flag_refuses_placement_with_503_and_options_report_it(
    client, shop, db_session, store_id
):
    address = await ready(client, shop)
    assert (await client.get("/api/checkout/options")).json()["ordering_enabled"] is True
    db_session.add(FeatureFlagRow(store_id=store_id, key="orders.enabled", enabled=False))
    await db_session.flush()
    response = await client.post(ORDERS, json=body(address))
    assert (response.status_code, response.json()["code"]) == (503, "order.ordering_paused")
    assert await count(db_session, OrderRow) == 0
    assert (await client.get("/api/checkout/options")).json()["ordering_enabled"] is False
    assert len((await client.get("/api/cart")).json()["lines"]) == 1
