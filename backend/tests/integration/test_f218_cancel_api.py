from datetime import timedelta

from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import event
from tests.integration.test_f211_tracking_api import as_admin, as_cookies, placed_as_customer

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop


def cancel_url(order):
    return f"/api/orders/{order['id']}/cancel"


async def test_customer_cancel_over_http_returns_the_cancelled_order_with_reason(client, shop):
    order, _ = await placed_as_customer(client, shop)
    response = await client.post(cancel_url(order), json={"reason": "Fikrim ozgardi"})
    assert response.status_code == 200, response.text
    out = response.json()
    assert (out["id"], out["status"]) == (order["id"], "cancelled")
    assert [s["status"] for s in out["timeline"]] == ["confirmed", "cancelled"]
    assert out["timeline"][-1]["reason"] == "Fikrim ozgardi"


async def test_customer_cancel_without_body_is_accepted(client, shop):
    order, _ = await placed_as_customer(client, shop)
    response = await client.post(cancel_url(order))
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"


async def test_customer_cancel_after_picking_started_is_409_cannot_cancel_with_status(client, shop):
    order, customer = await placed_as_customer(client, shop)
    await as_admin(client)
    assert (await event(client, order["id"], "start_picking")).status_code == 200
    as_cookies(client, customer)
    response = await client.post(cancel_url(order), json={})
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "order.cannot_cancel"
    assert response.json()["fields"] == {"status": "picking"}
    assert (await client.get(f"/api/orders/{order['id']}")).json()["status"] == "picking"


async def test_cancel_while_impersonating_is_403_and_order_stays_confirmed(client, shop):
    order, customer = await placed_as_customer(client, shop)
    customer_id = (await client.get("/api/auth/me")).json()["id"]
    await as_admin(client)
    assert (await client.post(f"/api/admin/impersonate/{customer_id}")).status_code == 200
    response = await client.post(cancel_url(order), json={})
    assert (response.status_code, response.json()["code"]) == (403, "order.impersonation_blocked")
    as_cookies(client, customer)
    assert (await client.get(f"/api/orders/{order['id']}")).json()["status"] == "confirmed"


async def test_cancel_with_expired_session_is_401_session_expired(client, shop, clock):
    order, _ = await placed_as_customer(client, shop)
    clock.advance(timedelta(minutes=16))
    response = await client.post(cancel_url(order), json={})
    assert (response.status_code, response.json()["code"]) == (401, "auth.session_expired")


async def test_cancel_reason_over_300_chars_is_422_and_order_stays_confirmed(client, shop):
    order, _ = await placed_as_customer(client, shop)
    response = await client.post(cancel_url(order), json={"reason": "x" * 301})
    assert response.status_code == 422, response.text
    assert (await client.get(f"/api/orders/{order['id']}")).json()["status"] == "confirmed"


async def test_checkout_options_expose_store_phone_for_the_refused_cancel_message(client, shop):
    _order, customer = await placed_as_customer(client, shop)
    await as_admin(client)
    put = await client.put("/api/admin/settings/store.phone", json={"value": "+998 90 111 22 33"})
    assert put.status_code == 200, put.text
    as_cookies(client, customer)
    options = (await client.get("/api/checkout/options")).json()
    assert options["store_phone"] == "+998 90 111 22 33"


async def test_admin_detail_of_cancelled_order_shows_cancel_fields_and_refund_rules(client, shop):
    order, _ = await placed_as_customer(client, shop)
    assert (await client.post(cancel_url(order), json={"reason": "Kerak emas"})).status_code == 200
    await as_admin(client)
    detail = (await client.get(f"/api/admin/orders/{order['id']}")).json()
    assert detail["status"] == "cancelled"
    assert detail["cancel_reason"] == "Kerak emas"
    assert detail["cancelled_at"] is not None
    assert (detail["refund_due"], detail["amount_due"]) == (0, 0)
    assert all(item["returned_qty"] == "0.000" for item in detail["items"])
    refund = f"/api/admin/orders/{order['id']}/refund"
    refused = await client.post(refund, json={"amount": 1, "method": "cash"})
    assert refused.status_code == 409
    assert refused.json()["code"] == "payment.refund_not_allowed"
    invalid = await client.post(refund, json={"amount": 1, "method": "card"})
    assert invalid.status_code == 422
    assert (await client.post(refund, json={"amount": 0, "method": "cash"})).status_code == 422
