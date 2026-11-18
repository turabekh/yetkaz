import asyncio
from dataclasses import replace
from decimal import Decimal

import pytest
from sqlalchemy import select, text, update

from app.core.ids import new_id
from app.core.orders.cart import CartOwner
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import CartRow, ProductRow
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f102_products_api import add_category
from tests.integration.test_f201_customer_accounts_api import REGISTER, register
from tests.integration.test_f204_catalog_api import add_product, receive, set_setting

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
set_cookie_headers = f007.set_cookie_headers

STOCK_KEYS = {"on_hand", "reserved", "available", "threshold", "low_stock_threshold"}


def item(product_id: str) -> str:
    return f"/api/cart/items/{product_id}"


@pytest.fixture
async def shop(application, db_session, store_id):
    food = await add_category(db_session, store_id, "Oziq")
    olma = await add_product(db_session, store_id, "Olma", food)
    anor = await add_product(db_session, store_id, "Anor", food)
    empty = await add_product(db_session, store_id, "Banan", food)
    await receive(application, db_session, store_id, olma, "10")
    await receive(application, db_session, store_id, anor, "10")
    return {"olma": olma, "anor": anor, "banan": empty}


async def test_get_without_cookie_returns_empty_cart_and_sets_no_cookie(client, shop):
    response = await client.get("/api/cart")
    assert response.status_code == 200
    assert response.json() == {"lines": [], "count": 0, "subtotal": 0, "unavailable_count": 0}
    assert "cart_guest" not in set_cookie_headers(response)


async def test_first_guest_write_sets_httponly_lax_cookie_and_cart_persists(client, shop):
    response = await client.put(item(shop["olma"]), json={"qty": "0.5"})
    assert response.status_code == 200, response.text
    cookie = set_cookie_headers(response)["cart_guest"]
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/api;" in cookie
    assert "max-age=2592000" in cookie
    body = (await client.get("/api/cart")).json()
    line = body["lines"][0]
    assert line["qty"] == "0.500"
    assert line["price"] == 12000
    assert line["line_total"] == 6000
    assert line["flag"] is None
    assert line["availability"] == "in"
    assert body["subtotal"] == 6000
    assert body["count"] == 1
    second = await client.put(item(shop["anor"]), json={"qty": "0.25"})
    assert "cart_guest" not in set_cookie_headers(second)


async def test_cart_lines_never_expose_stock_numbers(client, shop):
    body = (await client.put(item(shop["olma"]), json={"qty": 1})).json()
    assert not STOCK_KEYS & set(body)
    assert not STOCK_KEYS & set(body["lines"][0])


@pytest.mark.parametrize(
    ("qty", "code"),
    [("0.3", "cart.qty_step"), ("0.2501", "cart.qty_step"), ("100.25", "cart.qty_too_large")],
)
async def test_quantity_must_follow_step_and_line_limit(client, shop, qty, code):
    response = await client.put(item(shop["olma"]), json={"qty": qty})
    assert response.status_code == 422
    assert response.json()["code"] == code


@pytest.mark.parametrize("qty", ["NaN", "Infinity", "-1"])
async def test_quantity_rejects_nan_infinity_and_negative(client, shop, qty):
    assert (await client.put(item(shop["olma"]), json={"qty": qty})).status_code == 422


async def test_bad_product_id_is_422_and_unknown_product_is_unavailable(client, shop):
    assert (await client.put("/api/cart/items/nope", json={"qty": 1})).status_code == 422
    missing = await client.put(item(new_id()), json={"qty": 1})
    assert missing.json()["code"] == "cart.product_unavailable"


async def test_adding_an_out_of_stock_product_is_refused(client, shop):
    response = await client.put(item(shop["banan"]), json={"qty": 1})
    assert response.status_code == 422
    assert response.json()["code"] == "cart.product_out_of_stock"


async def test_line_that_goes_out_or_inactive_is_flagged_and_left_out_of_subtotal(
    client, shop, db_session
):
    await client.put(item(shop["olma"]), json={"qty": 1})
    await client.put(item(shop["anor"]), json={"qty": 2})
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == shop["anor"]).values(active=False)
    )
    body = (await client.get("/api/cart")).json()
    flags = {line["product_id"]: line["flag"] for line in body["lines"]}
    assert flags == {shop["olma"]: None, shop["anor"]: "unavailable"}
    assert body["subtotal"] == 12000
    assert body["unavailable_count"] == 1


async def test_prices_are_current_after_a_price_change(client, shop, db_session):
    await client.put(item(shop["olma"]), json={"qty": 2})
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == shop["olma"]).values(price=15000)
    )
    body = (await client.get("/api/cart")).json()
    assert body["lines"][0]["price"] == 15000
    assert body["subtotal"] == 30000


async def test_qty_zero_and_delete_remove_lines_and_clear_empties(client, shop):
    await client.put(item(shop["olma"]), json={"qty": 1})
    await client.put(item(shop["anor"]), json={"qty": 1})
    assert (await client.put(item(shop["olma"]), json={"qty": 0})).json()["count"] == 1
    assert (await client.delete(item(shop["anor"]))).json()["count"] == 0
    await client.put(item(shop["olma"]), json={"qty": 1})
    assert (await client.delete("/api/cart")).json()["count"] == 0
    assert (await client.get("/api/cart")).json()["count"] == 0


async def test_too_many_lines_is_refused(application, client, shop, db_session, store_id):
    await set_setting(application, db_session, store_id, "cart.max_lines", 1)
    await client.put(item(shop["olma"]), json={"qty": 1})
    response = await client.put(item(shop["anor"]), json={"qty": 1})
    assert response.json()["code"] == "cart.too_many_lines"
    assert (await client.put(item(shop["olma"]), json={"qty": 2})).status_code == 200


async def test_guest_writes_are_rate_limited_per_ip(
    application, client, shop, db_session, store_id
):
    await set_setting(application, db_session, store_id, "cart.guest_writes_per_minute", 2)
    assert (await client.put(item(shop["olma"]), json={"qty": 1})).status_code == 200
    assert (await client.put(item(shop["olma"]), json={"qty": 2})).status_code == 200
    blocked = await client.put(item(shop["olma"]), json={"qty": 3})
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "cart.too_many_writes"


async def test_staff_get_403_customers_only(client, shop):
    await f007.login(client)
    response = await client.get("/api/cart")
    assert response.status_code == 403
    assert response.json()["code"] == "cart.customers_only"


async def test_customer_cart_is_server_side_and_survives_new_session(client, shop):
    await register(client)
    await client.put(item(shop["olma"]), json={"qty": 1})
    client.cookies.clear()
    assert (await client.get("/api/cart")).json()["count"] == 0
    await client.post(
        "/api/auth/customer/login",
        json={"phone": REGISTER["phone"], "password": REGISTER["password"]},
    )
    assert (await client.get("/api/cart")).json()["count"] == 1


async def test_impersonating_admin_reads_and_writes_the_customers_cart(client, shop):
    customer_id = (await register(client)).json()["id"]
    await client.put(item(shop["olma"]), json={"qty": 1})
    client.cookies.clear()
    await f007.login(client)
    assert (await client.post(f"/api/admin/impersonate/{customer_id}")).status_code == 200
    assert (await client.get("/api/cart")).json()["count"] == 1
    assert (await client.put(item(shop["anor"]), json={"qty": 1})).json()["count"] == 2


async def test_guest_cart_merges_on_register_summing_and_capping_then_cookie_cleared(
    application, client, shop, db_session, store_id
):
    await set_setting(application, db_session, store_id, "cart.max_line_qty", "3")
    await client.put(item(shop["olma"]), json={"qty": "2"})
    await client.put(item(shop["anor"]), json={"qty": "0.5"})
    guest_cookie = client.cookies.get("cart_guest")
    await register(client)
    await client.put(item(shop["olma"]), json={"qty": "2"})
    client.cookies.clear()
    await client.put(item(shop["olma"]), json={"qty": "2"})
    response = await client.post(
        "/api/auth/customer/login",
        json={"phone": REGISTER["phone"], "password": REGISTER["password"]},
    )
    assert "max-age=0" in set_cookie_headers(response)["cart_guest"]
    body = (await client.get("/api/cart")).json()
    qty = {line["product_id"]: line["qty"] for line in body["lines"]}
    assert qty == {shop["olma"]: "3.000", shop["anor"]: "0.500"}
    assert guest_cookie
    guests = await db_session.scalar(
        select(text("count(*)")).select_from(CartRow).where(CartRow.guest_token_hash.is_not(None))
    )
    assert guests == 0


@pytest.fixture
async def committed(migrated_database, db_engine):
    application = create_app(
        migrated_database,
        secret_key=f007.SECRET,
        settings=AppSettings(app_env="test", seed_on_startup=False),
    )
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    slug = f"f206-{new_id()}"

    def auth(session):
        return replace(application.state.auth_service(session), store_slug=slug)

    def cart(session):
        service = application.state.cart_service(session)
        return replace(service, storefront=replace(service.storefront, store_slug=slug))

    async with unit_of_work() as session:
        sid = (await auth(session).ensure_store_and_owner("zara", f007.PASSWORD)).store_id
        food = await add_category(session, sid, "Oziq")
        olma = await add_product(session, sid, "Olma", food)
        await receive(application, session, sid, olma, "10")
        user = await auth(session).register_customer("901234567", "sam-pass1", "Sam", "uz", None)
    yield unit_of_work, cart, olma, user.user.id
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in (
            "cart_items",
            "carts",
            "stock_levels",
            "stock_movements",
            "products",
            "categories",
            "refresh_tokens",
            "audit_log",
            "config_values",
            "users",
        ):
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": sid})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": sid})
    await application.state.engine.dispose()


async def test_committed_merge_is_idempotent_under_a_double_sign_in(committed):
    unit_of_work, cart, olma, user_id = committed
    async with unit_of_work() as session:
        result = await cart(session).set_qty(CartOwner(ip="1.1.1.1"), olma, Decimal(1))
    token = result.new_guest_token

    async def merge():
        async with unit_of_work() as session:
            return await cart(session).merge_guest_into(user_id, token)

    outcomes = await asyncio.gather(merge(), merge())
    assert sorted(outcomes) == [False, True]
    async with unit_of_work() as session:
        view = await cart(session).get(CartOwner(user_id=user_id))
    assert [str(line.qty) for line in view.lines] == ["1.000"]


async def test_concurrent_set_qty_on_one_line_does_not_fail(committed):
    unit_of_work, cart, olma, user_id = committed

    async def put(qty):
        async with unit_of_work() as session:
            await cart(session).set_qty(CartOwner(user_id=user_id), olma, qty)

    await asyncio.gather(*(put(Decimal(n)) for n in (1, 2, 3)))
    async with unit_of_work() as session:
        view = await cart(session).get(CartOwner(user_id=user_id))
    assert view.count == 1
