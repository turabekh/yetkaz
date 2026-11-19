import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select, update

from app.infra.db.models import AuditLogRow, OrderRow, ProductRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f102_products_api import add_category
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f204_catalog_api import add_product, receive, set_setting
from tests.integration.test_f208_delivery_api import INSIDE, admin_zone, shop

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

ORDERS = "/api/orders"
FREQUENT = "/api/catalog/frequent"
STOCK_KEYS = {"on_hand", "reserved", "available", "threshold", "low_stock_threshold"}


def item(product_id: str) -> str:
    return f"/api/cart/items/{product_id}"


def reorder_url(order_id: str) -> str:
    return f"{ORDERS}/{order_id}/reorder"


async def customer(client):
    await admin_zone(client)
    await register(client)
    return (await client.post("/api/me/addresses", json=INSIDE)).json()


async def place(client, address, lines):
    for product_id, qty in lines.items():
        response = await client.put(item(product_id), json={"qty": qty})
        assert response.status_code == 200, response.text
    response = await client.post(
        ORDERS,
        json={
            "client_id": str(uuid.uuid4()),
            "address_id": address["id"],
            "payment_method": "cash",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_reorder_adds_requested_lines_to_an_empty_cart(client, shop):
    address = await customer(client)
    order = await place(client, address, {shop["olma"]: "1.5", shop["anor"]: "2"})
    response = await client.post(reorder_url(order["id"]))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["skipped"] == []
    assert {(a["product_id"], a["qty"]) for a in body["added"]} == {
        (shop["olma"], "1.500"),
        (shop["anor"], "2.000"),
    }
    lines = {line["product_id"]: line["qty"] for line in body["cart"]["lines"]}
    assert lines == {shop["olma"]: "1.500", shop["anor"]: "2.000"}
    assert response.headers["cache-control"] == "no-store"


async def test_reorder_sums_with_the_existing_cart_and_caps_at_max_line_qty(
    client, shop, db_session, store_id, application
):
    address = await customer(client)
    order = await place(client, address, {shop["olma"]: "3", shop["anor"]: "1"})
    await set_setting(application, db_session, store_id, "cart.max_line_qty", 4)
    await client.put(item(shop["olma"]), json={"qty": "2"})
    await client.put(item(shop["anor"]), json={"qty": "4"})
    body = (await client.post(reorder_url(order["id"]))).json()
    assert body["added"] == [{"product_id": shop["olma"], "qty": "2.000"}]
    assert body["skipped"] == [
        {"product_id": shop["anor"], "name_uz": "Anor", "name_ru": "Anor-ru", "reason": "limit"}
    ]
    lines = {line["product_id"]: line["qty"] for line in body["cart"]["lines"]}
    assert lines == {shop["olma"]: "4.000", shop["anor"]: "4.000"}


async def test_reorder_skips_inactive_and_out_of_stock_items_with_reasons(client, shop, db_session):
    address = await customer(client)
    order = await place(client, address, {shop["olma"]: "1", shop["anor"]: "10"})
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == shop["olma"]).values(active=False)
    )
    body = (await client.post(reorder_url(order["id"]))).json()
    assert body["added"] == []
    assert {(s["product_id"], s["reason"]) for s in body["skipped"]} == {
        (shop["olma"], "inactive"),
        (shop["anor"], "out_of_stock"),
    }
    assert body["cart"]["lines"] == []


async def test_reorder_floors_quantities_to_the_current_step(client, shop, db_session):
    address = await customer(client)
    order = await place(client, address, {shop["olma"]: "1.25"})
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == shop["olma"]).values(step=Decimal("0.5"))
    )
    body = (await client.post(reorder_url(order["id"]))).json()
    assert body["added"] == [{"product_id": shop["olma"], "qty": "1.000"}]


async def test_reorder_of_another_customers_order_is_404(client, shop):
    address = await customer(client)
    order = await place(client, address, {shop["olma"]: "1"})
    client.cookies.clear()
    await register(client, phone="+998 90 765 11 22")
    response = await client.post(reorder_url(order["id"]))
    assert (response.status_code, response.json()["code"]) == (404, "order.not_found")
    assert (await client.get("/api/cart")).json()["lines"] == []


async def test_reorder_by_staff_is_403_and_guest_is_401(client, shop):
    address = await customer(client)
    order = await place(client, address, {shop["olma"]: "1"})
    client.cookies.clear()
    guest = await client.post(reorder_url(order["id"]))
    assert guest.status_code == 401
    await f007.login(client)
    staff = await client.post(reorder_url(order["id"]))
    assert (staff.status_code, staff.json()["code"]) == (403, "order.customers_only")


async def test_reorder_rejects_a_malformed_order_id(client, shop):
    await customer(client)
    assert (await client.post(reorder_url("not-a-uuid"))).status_code == 422


async def test_frequent_ranks_by_distinct_orders_then_recency_with_last_qty(client, shop):
    address = await customer(client)
    await place(client, address, {shop["olma"]: "1"})
    await place(client, address, {shop["olma"]: "2", shop["anor"]: "1"})
    await place(client, address, {shop["anor"]: "0.75"})
    await place(client, address, {shop["olma"]: "0.5"})
    response = await client.get(FREQUENT)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [(i["id"], i["last_qty"]) for i in items] == [
        (shop["olma"], "0.500"),
        (shop["anor"], "0.750"),
    ]
    first = items[0]
    assert (first["name_uz"], first["unit"], first["step"], first["price"]) == (
        "Olma",
        "kg",
        "0.250",
        12000,
    )
    assert first["availability"] == "in"
    assert not STOCK_KEYS & set(first)
    assert response.headers["cache-control"] == "no-store"


async def test_frequent_ignores_cancelled_and_old_orders(client, shop, db_session, clock):
    address = await customer(client)
    old = await place(client, address, {shop["olma"]: "1"})
    cancelled = await place(client, address, {shop["anor"]: "1"})
    await client.post(f"{ORDERS}/{cancelled['id']}/cancel")
    await db_session.execute(
        update(OrderRow)
        .where(OrderRow.id == old["id"])
        .values(placed_at=clock.now() - timedelta(days=181))
    )
    assert (await client.get(FREQUENT)).json()["items"] == []
    await db_session.execute(
        update(OrderRow)
        .where(OrderRow.id == old["id"])
        .values(placed_at=clock.now() - timedelta(days=179))
    )
    assert [i["id"] for i in (await client.get(FREQUENT)).json()["items"]] == [shop["olma"]]


async def test_frequent_excludes_inactive_and_puts_out_of_stock_last(
    client, shop, db_session, store_id, application
):
    food = await add_category(db_session, store_id, "Ichimlik")
    suv = await add_product(db_session, store_id, "Suv", food)
    await receive(application, db_session, store_id, suv, "10")
    address = await customer(client)
    await place(client, address, {shop["olma"]: "1", shop["anor"]: "10", suv: "1"})
    await place(client, address, {shop["olma"]: "1"})
    await place(client, address, {shop["olma"]: "1"})
    await db_session.execute(update(ProductRow).where(ProductRow.id == suv).values(active=False))
    items = (await client.get(FREQUENT)).json()["items"]
    assert [(i["id"], i["availability"]) for i in items] == [
        (shop["olma"], "in"),
        (shop["anor"], "out"),
    ]


async def test_frequent_for_a_guest_is_empty_and_staff_is_403(client, shop):
    guest = await client.get(FREQUENT)
    assert (guest.status_code, guest.json()) == (200, {"items": []})
    await f007.login(client)
    staff = await client.get(FREQUENT)
    assert (staff.status_code, staff.json()["code"]) == (403, "order.customers_only")


async def test_frequent_with_an_invalid_session_cookie_is_session_expired(client, shop):
    client.cookies.set("access_token", "garbage")
    response = await client.get(FREQUENT)
    assert response.status_code == 401
    assert response.json()["code"] == "auth.session_expired"


async def test_frequent_limit_is_bounded(client, shop):
    await customer(client)
    assert (await client.get(FREQUENT, params={"limit": 0})).status_code == 422
    assert (await client.get(FREQUENT, params={"limit": 31})).status_code == 422
    assert (await client.get(FREQUENT, params={"limit": 1})).status_code == 200


async def test_reorder_of_a_qty_below_the_new_step_adds_one_step(client, shop, db_session):
    address = await customer(client)
    order = await place(client, address, {shop["olma"]: "0.25"})
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == shop["olma"]).values(step=Decimal("0.5"))
    )
    body = (await client.post(reorder_url(order["id"]))).json()
    assert body["added"] == [{"product_id": shop["olma"], "qty": "0.500"}]
    assert body["skipped"] == []


async def test_reorder_skips_a_new_product_with_limit_when_the_cart_is_full(
    client, shop, db_session, store_id, application
):
    address = await customer(client)
    order = await place(client, address, {shop["olma"]: "1", shop["anor"]: "1"})
    await set_setting(application, db_session, store_id, "cart.max_lines", 1)
    await client.put(item(shop["olma"]), json={"qty": "1"})
    body = (await client.post(reorder_url(order["id"]))).json()
    assert body["added"] == [{"product_id": shop["olma"], "qty": "1.000"}]
    assert body["skipped"] == [
        {"product_id": shop["anor"], "name_uz": "Anor", "name_ru": "Anor-ru", "reason": "limit"}
    ]
    assert [line["product_id"] for line in body["cart"]["lines"]] == [shop["olma"]]


async def test_reorder_while_impersonating_audits_each_added_line(
    client, shop, db_session, store_id
):
    await admin_zone(client)
    customer_id = (await register(client)).json()["id"]
    address = (await client.post("/api/me/addresses", json=INSIDE)).json()
    order = await place(client, address, {shop["olma"]: "1", shop["anor"]: "1"})
    client.cookies.clear()
    await f007.login(client)
    assert (await client.post(f"/api/admin/impersonate/{customer_id}")).status_code == 200
    body = (await client.post(reorder_url(order["id"]))).json()
    assert len(body["added"]) == 2
    rows = (
        await db_session.scalars(
            select(AuditLogRow).where(
                AuditLogRow.store_id == store_id, AuditLogRow.action == "cart.update"
            )
        )
    ).all()
    assert sorted(row.after["product_id"] for row in rows) == sorted([shop["olma"], shop["anor"]])
    assert all(row.after["impersonator"] for row in rows)


async def test_frequent_breaks_equal_counts_by_most_recent_order(client, shop, db_session, clock):
    address = await customer(client)
    first = await place(client, address, {shop["anor"]: "1"})
    second = await place(client, address, {shop["olma"]: "1"})

    async def placed(order, days):
        await db_session.execute(
            update(OrderRow)
            .where(OrderRow.id == order["id"])
            .values(placed_at=clock.now() - timedelta(days=days))
        )

    await placed(first, 2)
    await placed(second, 1)
    assert [i["id"] for i in (await client.get(FREQUENT)).json()["items"]] == [
        shop["olma"],
        shop["anor"],
    ]
    await placed(first, 1)
    await placed(second, 2)
    assert [i["id"] for i in (await client.get(FREQUENT)).json()["items"]] == [
        shop["anor"],
        shop["olma"],
    ]


async def test_frequent_drops_out_of_stock_items_when_show_out_of_stock_is_off(
    client, shop, db_session, store_id, application
):
    address = await customer(client)
    await place(client, address, {shop["olma"]: "1", shop["anor"]: "10"})
    await set_setting(application, db_session, store_id, "catalog.show_out_of_stock", False)
    items = (await client.get(FREQUENT)).json()["items"]
    assert [(i["id"], i["availability"]) for i in items] == [(shop["olma"], "in")]


async def test_frequent_last_qty_is_capped_at_the_line_limit(
    client, shop, db_session, store_id, application
):
    address = await customer(client)
    await place(client, address, {shop["olma"]: "3"})
    await set_setting(application, db_session, store_id, "cart.max_line_qty", Decimal("2.1"))
    items = (await client.get(FREQUENT)).json()["items"]
    assert [(i["id"], i["last_qty"]) for i in items] == [(shop["olma"], "2.000")]


async def test_frequent_window_and_count_come_from_settings(
    client, shop, db_session, store_id, application, clock
):
    address = await customer(client)
    old = await place(client, address, {shop["olma"]: "1"})
    await place(client, address, {shop["anor"]: "1"})
    await db_session.execute(
        update(OrderRow)
        .where(OrderRow.id == old["id"])
        .values(placed_at=clock.now() - timedelta(days=10))
    )
    await set_setting(application, db_session, store_id, "catalog.buy_again_days", 5)
    assert [i["id"] for i in (await client.get(FREQUENT)).json()["items"]] == [shop["anor"]]
    await set_setting(application, db_session, store_id, "catalog.buy_again_days", 30)
    await set_setting(application, db_session, store_id, "catalog.buy_again_count", 1)
    assert len((await client.get(FREQUENT)).json()["items"]) == 1
