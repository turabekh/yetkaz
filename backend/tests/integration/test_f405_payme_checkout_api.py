import base64

import pytest
from sqlalchemy import select

from app.core.clock import SystemClock
from app.infra.accounts import flags_service_factory
from app.infra.db.models import AuditLogRow, OrderRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f204_catalog_api import set_setting
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f209_orders_api import body
from tests.integration.test_f401_yandex_api import customer_with_cart
from tests.integration.test_f404_click_dev_api import dev_page_on

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

LOGIN = "Paycom"
KEY = "k3y"
MERCHANT = "5e730e8e0b852a417aa49ceb"
WEBAPP = "https://shop.example.uz/app"
SIMULATE = "/api/admin/dev/payme/simulate"


@pytest.fixture
def payme_keys(monkeypatch):
    monkeypatch.setenv("PAYME_LOGIN", LOGIN)
    monkeypatch.setenv("PAYME_SECRET_KEY", KEY)
    monkeypatch.setenv("PAYME_MERCHANT_ID", MERCHANT)


async def payme_on(db_session, store_id, on=True):
    await flags_service_factory(SystemClock())(db_session).set("pay.payme", on, store_id)


async def payme_order(client, shop, db_session, store_id, yandex_only=False):
    await payme_on(db_session, store_id)
    address = await customer_with_cart(client, shop, yandex_only=yandex_only)
    placed = await client.post("/api/orders", json=body(address, payment_method="payme"))
    assert placed.status_code == 201, placed.text
    return placed.json()


async def test_checkout_options_offer_payme_when_flag_on_and_configured(
    client, shop, store_id, db_session, payme_keys
):
    await payme_on(db_session, store_id)
    await customer_with_cart(client, shop, yandex_only=False)
    options = (await client.get("/api/checkout/options")).json()
    assert options["payme_available"] is True
    assert "payme" in options["payment_methods"]


async def test_flag_off_hides_payme_and_refuses_payme_placement(
    client, shop, store_id, db_session, payme_keys
):
    address = await customer_with_cart(client, shop, yandex_only=False)
    options = (await client.get("/api/checkout/options")).json()
    assert options["payme_available"] is False
    assert "payme" not in options["payment_methods"]
    refused = await client.post("/api/orders", json=body(address, payment_method="payme"))
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "order.payment_invalid"
    assert refused.json()["fields"] == {"payment_method": "unavailable"}
    found = await db_session.scalars(select(OrderRow.id).where(OrderRow.store_id == store_id))
    assert found.all() == []


async def test_flag_on_without_keys_hides_payme(client, shop, store_id, db_session):
    await payme_on(db_session, store_id)
    await customer_with_cart(client, shop, yandex_only=False)
    options = (await client.get("/api/checkout/options")).json()
    assert options["payme_available"] is False


async def test_yandex_only_zone_accepts_payme_as_prepayment(
    client, shop, store_id, db_session, payme_keys
):
    order = await payme_order(client, shop, db_session, store_id, yandex_only=True)
    assert order["payment_method"] == "payme"
    assert order["amount_due"] == order["total"]


async def test_payme_link_encodes_merchant_order_tiyin_locale_and_return_url(
    application, client, shop, store_id, db_session, payme_keys
):
    await set_setting(application, db_session, store_id, "telegram.webapp_url", WEBAPP)
    order = await payme_order(client, shop, db_session, store_id)
    locale = (await client.get("/api/auth/me")).json()["locale"]
    response = await client.get(f"/api/orders/{order['id']}/payme-link")
    assert response.status_code == 200, response.text
    assert set(response.json()) == {"url"}
    host, encoded = response.json()["url"].rsplit("/", 1)
    assert host == "https://checkout.paycom.uz"
    assert base64.b64decode(encoded).decode() == (
        f"m={MERCHANT};ac.order_id={order['id']};a={order['total'] * 100};l={locale};"
        f"c={WEBAPP}/orders/{order['id']}"
    )


async def test_payme_link_uses_the_sandbox_host_when_configured(
    application, client, shop, store_id, db_session, payme_keys
):
    await set_setting(
        application, db_session, store_id, "payments.payme_checkout_url", "https://test.paycom.uz"
    )
    order = await payme_order(client, shop, db_session, store_id)
    url = (await client.get(f"/api/orders/{order['id']}/payme-link")).json()["url"]
    assert url.startswith("https://test.paycom.uz/")


async def test_payme_link_is_409_when_flag_off_or_cash_order(
    client, shop, store_id, db_session, payme_keys
):
    order = await payme_order(client, shop, db_session, store_id)
    await payme_on(db_session, store_id, on=False)
    response = await client.get(f"/api/orders/{order['id']}/payme-link")
    assert (response.status_code, response.json()["code"]) == (409, "payment.payme_unavailable")
    await payme_on(db_session, store_id)
    row = await db_session.get(OrderRow, order["id"])
    row.payment_method = "cash"
    await db_session.flush()
    response = await client.get(f"/api/orders/{order['id']}/payme-link")
    assert (response.status_code, response.json()["code"]) == (409, "payment.payme_unavailable")


async def test_payme_link_is_404_for_another_customer(
    client, shop, store_id, db_session, payme_keys
):
    from tests.integration.test_f201_customer_accounts_api import register

    order = await payme_order(client, shop, db_session, store_id)
    client.cookies.clear()
    assert (await register(client, phone="+998907654321")).status_code == 201
    response = await client.get(f"/api/orders/{order['id']}/payme-link")
    assert response.status_code == 404


async def test_payme_link_is_refused_while_impersonating(
    client, shop, store_id, db_session, payme_keys
):
    order = await payme_order(client, shop, db_session, store_id)
    customer_id = (await client.get("/api/auth/me")).json()["id"]
    client.cookies.clear()
    await f007.login(client)
    assert (await client.post(f"/api/admin/impersonate/{customer_id}")).status_code == 200
    response = await client.get(f"/api/orders/{order['id']}/payme-link")
    assert (response.status_code, response.json()["code"]) == (403, "impersonation.blocked")


async def test_admin_refund_accepts_method_payme(client, shop, store_id, db_session, payme_keys):
    order = await payme_order(client, shop, db_session, store_id)
    client.cookies.clear()
    await f007.login(client)
    response = await client.post(
        f"/api/admin/orders/{order['id']}/refund",
        json={"amount": 1, "method": "payme", "note": "Ali asked"},
    )
    assert response.status_code != 422 or "method" not in (response.json().get("fields") or {})


async def test_simulated_payme_payment_runs_real_callbacks_and_pays_the_order(
    client, shop, store_id, db_session, payme_keys
):
    await dev_page_on(db_session, store_id)
    order = await payme_order(client, shop, db_session, store_id)
    client.cookies.clear()
    await f007.login(client)
    response = await client.post(SIMULATE, json={"order_id": order["id"]})
    assert response.status_code == 200, response.text
    steps = response.json()["steps"]
    assert [list(s) for s in steps] == [["jsonrpc", "id", "result"]] * 3
    assert steps[0]["result"] == {"allow": True}
    assert [s["result"]["state"] for s in steps[1:]] == [1, 2]
    row = await db_session.scalar(
        select(OrderRow).where(OrderRow.id == order["id"]).execution_options(populate_existing=True)
    )
    assert (row.amount_paid, row.payment_status) == (order["total"], "paid")
    audit = await db_session.scalar(
        select(AuditLogRow).where(
            AuditLogRow.action == "dev.payme_simulated", AuditLogRow.entity_id == order["id"]
        )
    )
    assert audit is not None
    again = await client.post(SIMULATE, json={"order_id": order["id"]})
    assert (again.status_code, again.json()["code"]) == (409, "payment.payme_unavailable")


async def test_payme_simulation_is_refused_outside_dev_and_test(
    client, shop, store_id, db_session, payme_keys, application, monkeypatch
):
    await dev_page_on(db_session, store_id)
    await f007.login(client)
    monkeypatch.setattr(application.state, "app_env", "production")
    response = await client.post(
        SIMULATE, json={"order_id": "00000000-0000-0000-0000-000000000001"}
    )
    assert (response.status_code, response.json()["code"]) == (404, "dev.unavailable")


async def test_payme_simulation_without_keys_is_409(client, store_id, db_session):
    await dev_page_on(db_session, store_id)
    await payme_on(db_session, store_id)
    await f007.login(client)
    response = await client.post(
        SIMULATE, json={"order_id": "00000000-0000-0000-0000-000000000001"}
    )
    assert (response.status_code, response.json()["code"]) == (409, "payment.payme_unavailable")
