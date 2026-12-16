import uuid
from decimal import Decimal

from sqlalchemy import select

from app.core.accounts.entities import Role
from app.infra.db.models import OrderRow, StockLevelRow, UserRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f102_products_api import add_category
from tests.integration.test_f204_catalog_api import add_photo, add_product, receive, set_setting
from tests.integration.test_f208_delivery_api import INSIDE, ZONE, ZONES

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

PHONE = "+998901234567"
CUSTOMER = {"phone": PHONE, "password": "ali-pass-123", "full_name": "Ali"}
OWNERS = {"a": "zara", "b": "sam"}
ZONE_OF = {"a": ("Markaz", 8000), "b": ("Yangi shahar", 5000)}


async def build_shop(application, db_session, http, store, key):
    category = await add_category(db_session, store, f"Meva-{key}")
    product = await add_product(db_session, store, f"Olma-{key}", category)
    await receive(application, db_session, store, product, "10")
    name, fee = ZONE_OF[key]
    assert (await login(http, OWNERS[key])).status_code == 200
    zone = await http.post(ZONES, json={**ZONE, "name": name, "fee": fee})
    assert zone.status_code == 201, zone.text
    http.cookies.clear()
    return {"store": store, "product": product, "zone": zone.json()["id"], "http": http}


async def two_shops(application, db_session, client, client_b, store_id, store_b):
    a = await build_shop(application, db_session, client, store_id, "a")
    b = await build_shop(application, db_session, client_b, store_b, "b")
    return a, b


async def customer_with_cart(shop, qty="1", **overrides):
    http = shop["http"]
    registered = await http.post("/api/auth/customer/register", json={**CUSTOMER, **overrides})
    assert registered.status_code == 201, registered.text
    address = (await http.post("/api/me/addresses", json=INSIDE)).json()
    put = await http.put(f"/api/cart/items/{shop['product']}", json={"qty": qty})
    assert put.status_code == 200, put.text
    return address


async def place(shop, address):
    placed = await shop["http"].post(
        "/api/orders",
        json={
            "client_id": str(uuid.uuid4()),
            "address_id": address["id"],
            "payment_method": "cash",
        },
    )
    assert placed.status_code == 201, placed.text
    return placed.json()


async def reserved(db_session, product_id):
    level = await db_session.scalar(
        select(StockLevelRow)
        .where(StockLevelRow.product_id == product_id)
        .execution_options(populate_existing=True)
    )
    return level.reserved


def copy_cookies(source, target):
    target.cookies.clear()
    for name, value in source.cookies.items():
        target.cookies.set(name, value)


async def test_public_delivery_zones_list_only_the_zones_of_the_shop_on_that_host(
    application, db_session, client, client_b, store_id, store_b
):
    await two_shops(application, db_session, client, client_b, store_id, store_b)
    on_a = (await client.get("/api/public/delivery-zones")).json()["items"]
    on_b = (await client_b.get("/api/public/delivery-zones")).json()["items"]
    assert [(i["name"], i["fee"]) for i in on_a] == [("Markaz", 8000)]
    assert [(i["name"], i["fee"]) for i in on_b] == [("Yangi shahar", 5000)]


async def test_cart_delivery_quote_uses_the_zone_and_fee_of_the_shop_on_that_host(
    application, db_session, client, client_b, store_id, store_b
):
    a, b = await two_shops(application, db_session, client, client_b, store_id, store_b)
    await customer_with_cart(a)
    await customer_with_cart(b)
    quote_a = (await client.get("/api/cart/delivery")).json()
    quote_b = (await client_b.get("/api/cart/delivery")).json()
    assert (quote_a["zone"], quote_a["fee"]) == ({"id": a["zone"], "name": "Markaz"}, 8000)
    assert (quote_b["zone"], quote_b["fee"]) == ({"id": b["zone"], "name": "Yangi shahar"}, 5000)


async def test_checkout_options_reflect_the_settings_of_the_shop_on_that_host(
    application, db_session, client, client_b, store_id, store_b
):
    a, b = await two_shops(application, db_session, client, client_b, store_id, store_b)
    await set_setting(application, db_session, store_id, "order.min_total", 20000)
    await set_setting(application, db_session, store_b, "order.min_total", 70000)
    await customer_with_cart(a)
    await customer_with_cart(b)
    options_a = (await client.get("/api/checkout/options")).json()
    options_b = (await client_b.get("/api/checkout/options")).json()
    assert (options_a["min_total"], options_b["min_total"]) == (20000, 70000)
    assert options_a["default_address"]["id"] != options_b["default_address"]["id"]


async def test_order_placed_on_host_b_belongs_to_b_reserves_b_stock_and_is_hidden_from_a(
    application, db_session, client, client_b, store_id, store_b
):
    a, b = await two_shops(application, db_session, client, client_b, store_id, store_b)
    first_a = await place(a, await customer_with_cart(a, phone="+998901110001"))
    client.cookies.clear()
    order = await place(b, await customer_with_cart(b))
    row = await db_session.get(OrderRow, order["id"], populate_existing=True)
    assert row.store_id == store_b
    assert order["number"] == first_a["number"] == row.number
    assert await reserved(db_session, b["product"]) == Decimal("1")
    assert await reserved(db_session, a["product"]) == Decimal("1")
    second_b = await place(b, await put_again(b))
    assert second_b["number"] == order["number"] + 1
    assert await reserved(db_session, a["product"]) == Decimal("1")
    assert (await login(client)).status_code == 200
    listed = await client.get("/api/admin/orders")
    assert listed.status_code == 200, listed.text
    assert [i["id"] for i in listed.json()["items"]] == [first_a["id"]]
    assert (await client.get(f"/api/admin/orders/{order['id']}")).status_code == 404
    client_b.cookies.clear()
    assert (await login(client_b, "sam")).status_code == 200
    listed_b = (await client_b.get("/api/admin/orders")).json()["items"]
    assert sorted(i["id"] for i in listed_b) == sorted([order["id"], second_b["id"]])
    assert (await client_b.get(f"/api/admin/orders/{first_a['id']}")).status_code == 404


async def put_again(shop):
    put = await shop["http"].put(f"/api/cart/items/{shop['product']}", json={"qty": "1"})
    assert put.status_code == 200, put.text
    addresses = (await shop["http"].get("/api/me/addresses")).json()
    items = addresses["items"] if isinstance(addresses, dict) else addresses
    return items[0]


async def test_customer_cookie_of_b_is_401_on_a_and_admin_cookie_of_a_is_401_on_b(
    application, db_session, client, client_b, store_id, store_b
):
    _a, b = await two_shops(application, db_session, client, client_b, store_id, store_b)
    await customer_with_cart(b)
    assert (await client_b.get("/api/orders")).status_code == 200
    copy_cookies(client_b, client)
    assert (await client.get("/api/orders")).status_code == 401
    client.cookies.clear()
    client_b.cookies.clear()
    assert (await login(client)).status_code == 200
    assert (await client.get("/api/admin/orders")).status_code == 200
    copy_cookies(client, client_b)
    assert (await client_b.get("/api/admin/orders")).status_code == 401


async def test_impersonation_started_by_owner_of_a_is_not_valid_on_host_b(
    db_session, client, client_b, store_id, store_b
):
    await add_user(db_session, store_id, "ali", [Role.PICKER])
    ali = await db_session.scalar(
        select(UserRow.id).where(UserRow.username == "ali", UserRow.store_id == store_id)
    )
    assert (await login(client)).status_code == 200
    started = await client.post(f"/api/admin/impersonate/{ali}")
    assert started.status_code == 200, started.text
    assert (await client.get("/api/auth/me")).json()["username"] == "ali"
    assert "impersonation" in client.cookies
    copy_cookies(client, client_b)
    assert (await client_b.get("/api/auth/me")).status_code == 401
    assert (await client_b.get("/api/admin/orders")).status_code == 401
    client_b.cookies.clear()
    assert (await login(client_b, "sam")).status_code == 200
    client_b.cookies.set("impersonation", client.cookies["impersonation"])
    me = await client_b.get("/api/auth/me")
    assert (me.status_code, me.json()["code"]) == (409, "impersonation.ended"), me.text
    client_b.cookies.delete("impersonation")
    assert (await client_b.get("/api/auth/me")).json()["username"] == "sam"
    foreign = await client_b.post(f"/api/admin/impersonate/{ali}")
    assert foreign.status_code == 404


async def test_same_phone_is_a_separate_customer_in_each_shop_and_sees_only_own_orders(
    application, db_session, client, client_b, store_id, store_b
):
    a, b = await two_shops(application, db_session, client, client_b, store_id, store_b)
    order_a = await place(a, await customer_with_cart(a))
    order_b = await place(b, await customer_with_cart(b))
    users = await db_session.execute(
        select(UserRow.store_id, UserRow.id).where(UserRow.phone == PHONE)
    )
    found = dict(users.all())
    assert set(found) == {store_id, store_b}
    assert found[store_id] != found[store_b]
    mine_a = (await client.get("/api/orders")).json()["items"]
    mine_b = (await client_b.get("/api/orders")).json()["items"]
    assert [i["id"] for i in mine_a] == [order_a["id"]]
    assert [i["id"] for i in mine_b] == [order_b["id"]]
    assert (await client.get(f"/api/orders/{order_b['id']}")).status_code == 404
    assert (await client_b.get(f"/api/orders/{order_a['id']}")).status_code == 404


async def test_product_and_photo_ids_of_a_are_404_on_the_catalog_of_b(
    application, db_session, client, client_b, store_id, store_b
):
    a, _b = await two_shops(application, db_session, client, client_b, store_id, store_b)
    photo = await add_photo(db_session, store_id, a["product"])
    await application.state.file_storage.put(f"{photo}-thumb", b"img", "image/webp")
    await application.state.file_storage.put(f"{photo}-full", b"img", "image/webp")
    assert (await client.get(f"/api/catalog/products/{a['product']}")).status_code == 200
    assert (await client_b.get(f"/api/catalog/products/{a['product']}")).status_code == 404
    assert (await client.get(f"/api/files/products/{photo}/thumb")).status_code == 200
    assert (await client_b.get(f"/api/files/products/{photo}/thumb")).status_code == 404
    assert (await client_b.get(f"/api/files/products/{photo}/full")).status_code == 404
    refused = await client_b.put(f"/api/cart/items/{a['product']}", json={"qty": "1"})
    assert refused.status_code in (404, 422), refused.text
    assert (await client_b.get("/api/cart")).json()["lines"] == []
