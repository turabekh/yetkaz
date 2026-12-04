from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from app.core.clock import SystemClock
from app.infra.accounts import flags_service_factory
from app.infra.db.models import OrderRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f204_catalog_api import set_setting
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f209_orders_api import body
from tests.integration.test_f401_yandex_api import customer_with_cart

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

SECRET = "s3cret"
SERVICE = "12345"
MERCHANT = "777"
MERCHANT_USER = "4242"
WEBAPP = "https://shop.example.uz/app"


@pytest.fixture
def click_keys(monkeypatch):
    monkeypatch.setenv("CLICK_SECRET_KEY", SECRET)
    monkeypatch.setenv("CLICK_SERVICE_ID", SERVICE)
    monkeypatch.setenv("CLICK_MERCHANT_ID", MERCHANT)
    monkeypatch.setenv("CLICK_MERCHANT_USER_ID", MERCHANT_USER)


async def click_on(db_session, store_id, on=True):
    await flags_service_factory(SystemClock())(db_session).set("pay.click", on, store_id)


async def click_order(client, shop, db_session, store_id, yandex_only=False):
    await click_on(db_session, store_id)
    address = await customer_with_cart(client, shop, yandex_only=yandex_only)
    placed = await client.post("/api/orders", json=body(address, payment_method="click"))
    assert placed.status_code == 201, placed.text
    return placed.json()


async def test_checkout_options_offer_click_when_flag_on_and_configured(
    client, shop, store_id, db_session, click_keys
):
    await click_on(db_session, store_id)
    await customer_with_cart(client, shop, yandex_only=False)
    options = (await client.get("/api/checkout/options")).json()
    assert options["click_available"] is True
    assert "click" in options["payment_methods"]


async def test_flag_off_hides_click_and_refuses_click_placement(
    client, shop, store_id, db_session, click_keys
):
    address = await customer_with_cart(client, shop, yandex_only=False)
    options = (await client.get("/api/checkout/options")).json()
    assert options["click_available"] is False
    assert "click" not in options["payment_methods"]
    refused = await client.post("/api/orders", json=body(address, payment_method="click"))
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "order.payment_invalid"
    assert refused.json()["fields"] == {"payment_method": "unavailable"}
    found = await db_session.scalars(select(OrderRow.id).where(OrderRow.store_id == store_id))
    assert found.all() == []


async def test_flag_on_without_secrets_hides_click(client, shop, store_id, db_session):
    await click_on(db_session, store_id)
    await customer_with_cart(client, shop, yandex_only=False)
    options = (await client.get("/api/checkout/options")).json()
    assert options["click_available"] is False


async def test_yandex_only_zone_accepts_click_as_prepayment(
    client, shop, store_id, db_session, click_keys
):
    order = await click_order(client, shop, db_session, store_id, yandex_only=True)
    assert order["payment_method"] == "click"
    assert order["amount_due"] == order["total"]
    assert order["amount_paid"] == 0


async def test_order_detail_exposes_click_method_and_amount_due(
    client, shop, store_id, db_session, click_keys
):
    order = await click_order(client, shop, db_session, store_id)
    detail = (await client.get(f"/api/orders/{order['id']}")).json()
    assert detail["payment_method"] == "click"
    assert detail["amount_due"] == order["total"] > 0


async def test_click_link_has_service_merchant_amount_due_order_and_return_url(
    application, client, shop, store_id, db_session, click_keys
):
    await set_setting(application, db_session, store_id, "telegram.webapp_url", WEBAPP)
    order = await click_order(client, shop, db_session, store_id)
    response = await client.get(f"/api/orders/{order['id']}/click-link")
    assert response.status_code == 200, response.text
    assert set(response.json()) == {"url"}
    url = urlsplit(response.json()["url"])
    assert (url.scheme, url.netloc, url.path) == ("https", "my.click.uz", "/services/pay")
    params = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert params == {
        "service_id": SERVICE,
        "merchant_id": MERCHANT,
        "merchant_user_id": MERCHANT_USER,
        "amount": str(order["total"]),
        "transaction_param": order["id"],
        "return_url": f"{WEBAPP}/orders/{order['id']}",
    }
    assert params["amount"].isdigit()


async def test_click_link_is_409_when_flag_turned_off(
    client, shop, store_id, db_session, click_keys
):
    order = await click_order(client, shop, db_session, store_id)
    await click_on(db_session, store_id, on=False)
    response = await client.get(f"/api/orders/{order['id']}/click-link")
    assert (response.status_code, response.json()["code"]) == (409, "payment.click_unavailable")


async def test_click_link_is_409_for_a_cash_order(client, shop, store_id, db_session, click_keys):
    await click_on(db_session, store_id)
    address = await customer_with_cart(client, shop, yandex_only=False)
    order = (await client.post("/api/orders", json=body(address))).json()
    response = await client.get(f"/api/orders/{order['id']}/click-link")
    assert (response.status_code, response.json()["code"]) == (409, "payment.click_unavailable")


async def test_click_link_is_404_for_another_customer(
    client, shop, store_id, db_session, click_keys
):
    order = await click_order(client, shop, db_session, store_id)
    client.cookies.clear()
    from tests.integration.test_f201_customer_accounts_api import register

    other = await register(client, phone="+998907654321")
    assert other.status_code == 201, other.text
    response = await client.get(f"/api/orders/{order['id']}/click-link")
    assert response.status_code == 404


async def test_click_link_is_refused_while_impersonating(
    client, shop, store_id, db_session, click_keys
):
    order = await click_order(client, shop, db_session, store_id)
    customer_id = (await client.get("/api/auth/me")).json()["id"]
    client.cookies.clear()
    await f007.login(client)
    assert (await client.post(f"/api/admin/impersonate/{customer_id}")).status_code == 200
    response = await client.get(f"/api/orders/{order['id']}/click-link")
    assert response.status_code == 403
    assert response.json()["code"] == "impersonation.blocked"


async def test_cancelled_unpaid_click_order_reports_amount_due_zero_to_the_customer(
    client, shop, store_id, db_session, click_keys
):
    order = await click_order(client, shop, db_session, store_id)
    cancelled = await client.post(f"/api/orders/{order['id']}/cancel", json={})
    assert cancelled.status_code == 200, cancelled.text
    detail = (await client.get(f"/api/orders/{order['id']}")).json()
    assert detail["status"] == "cancelled"
    assert detail["amount_paid"] == 0
    assert detail["amount_due"] == 0


async def test_status_poll_version_changes_when_a_click_payment_lands(
    client, shop, store_id, db_session, click_keys
):
    order = await click_order(client, shop, db_session, store_id)
    before = (await client.get(f"/api/orders/{order['id']}/status")).json()["version"]
    row = await db_session.get(OrderRow, order["id"])
    row.amount_paid = order["total"]
    row.payment_status = "paid"
    await db_session.flush()
    after = await client.get(f"/api/orders/{order['id']}/status", params={"since_version": before})
    assert after.json()["version"] != before
    assert after.json()["changed"] is True
