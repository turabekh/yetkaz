import pytest
from sqlalchemy import text

from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f204_catalog_api import set_setting
from tests.integration.test_f208_delivery_api import INSIDE, admin_zone, shop
from tests.integration.test_f209_orders_api import body
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f211_tracking_api import as_cookies
from tests.integration.test_f215_packing_api import claimed_order, pack_url, picked, relogin

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

LINK = "https://go.yandex/route/abc"
EXTERNAL = "YX-REF-77123"
FEE = 23457
CARD = "8600 1234 5678 9012"
MISSING = "018f0000-0000-7000-8000-000000000000"


async def customer_with_cart(client, shop, yandex_only):
    await admin_zone(client, yandex_only=yandex_only)
    await register(client)
    address = (await client.post("/api/me/addresses", json=INSIDE)).json()
    await client.put(f"/api/cart/items/{shop['olma']}", json={"qty": "1"})
    return address


async def packed_with_customer(client, shop, store_id, db_session):
    order, customer, item_id = await claimed_order(client, shop, store_id, db_session)
    await picked(client, order, item_id)
    assert (await client.post(pack_url(order), json={"bag_count": 1})).status_code == 200
    return order, customer


async def paid(client, db_session, order):
    await db_session.execute(
        text("UPDATE orders SET payment_method = 'transfer' WHERE id = :i"), {"i": order["id"]}
    )
    await relogin(client)
    due = (await client.get(f"{ADMIN}/{order['id']}")).json()["amount_due"]
    marked = await client.post(f"{ADMIN}/{order['id']}/payments/transfer", json={"amount": due})
    assert marked.status_code == 201, marked.text


async def assigned_yandex(client, shop, store_id, db_session):
    order, customer = await packed_with_customer(client, shop, store_id, db_session)
    await paid(client, db_session, order)
    response = await client.post(
        f"{ADMIN}/{order['id']}/delivery/yandex",
        json={"tracking_url": LINK, "external_id": EXTERNAL, "fee": FEE},
    )
    assert response.status_code == 200, response.text
    return order, customer, response.json()


def keys_of(value):
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys_of(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys_of(v)}
    return set()


async def test_checkout_refuses_cash_in_a_yandex_only_zone_with_payment_method_field(
    application, client, shop, store_id, db_session
):
    await set_setting(application, db_session, store_id, "payment.transfer_card", CARD)
    address = await customer_with_cart(client, shop, yandex_only=True)
    refused = await client.post("/api/orders", json=body(address))
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "order.prepayment_required"
    assert refused.json()["fields"] == {"payment_method": "prepayment_required"}
    accepted = await client.post("/api/orders", json=body(address, payment_method="transfer"))
    assert accepted.status_code == 201, accepted.text


async def test_cart_delivery_requires_prepayment_only_in_a_yandex_only_zone(client, shop):
    await customer_with_cart(client, shop, yandex_only=True)
    flagged = await client.get("/api/cart/delivery")
    assert flagged.status_code == 200, flagged.text
    assert flagged.json()["requires_prepayment"] is True


async def test_cart_delivery_does_not_require_prepayment_in_a_normal_zone(client, shop):
    await customer_with_cart(client, shop, yandex_only=False)
    plain = await client.get("/api/cart/delivery")
    assert plain.status_code == 200, plain.text
    assert plain.json()["requires_prepayment"] is False


async def test_assigning_an_unpaid_order_to_yandex_is_409_with_amount_due(
    client, shop, store_id, db_session
):
    order, _ = await packed_with_customer(client, shop, store_id, db_session)
    await relogin(client)
    detail = (await client.get(f"{ADMIN}/{order['id']}")).json()
    refused = await client.post(
        f"{ADMIN}/{order['id']}/delivery/yandex", json={"tracking_url": LINK}
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "delivery.prepayment_required"
    assert int(refused.json()["fields"]["amount_due"]) == detail["amount_due"] > 0
    after = (await client.get(f"{ADMIN}/{order['id']}")).json()
    assert after["delivery"] is None


@pytest.mark.parametrize(
    "url", ["http://go.yandex/route/abc", "https://evil.example.com/track", "not a url"]
)
async def test_bad_tracking_url_is_422_tracking_invalid_naming_the_field(
    client, shop, store_id, db_session, url
):
    order, _ = await packed_with_customer(client, shop, store_id, db_session)
    await paid(client, db_session, order)
    refused = await client.post(
        f"{ADMIN}/{order['id']}/delivery/yandex", json={"tracking_url": url}
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "delivery.tracking_invalid"
    assert "tracking_url" in refused.json()["fields"]


async def test_assigning_a_paid_order_to_yandex_returns_detail_with_link_and_no_courier(
    client, shop, store_id, db_session
):
    order, _, detail = await assigned_yandex(client, shop, store_id, db_session)
    assert detail["id"] == order["id"]
    delivery = detail["delivery"]
    assert delivery["tracking_url"] == LINK
    assert delivery["courier"] is None
    assert (delivery["external_id"], delivery["fee"]) == (EXTERNAL, FEE)
    assert delivery["status"] == "assigned"


YANDEX_ROUTES = [
    ("delivery/yandex", {"tracking_url": LINK}),
    ("delivery/yandex/picked-up", None),
    ("delivery/yandex/delivered", None),
    ("delivery/yandex/failed", {"reason": "no_answer"}),
]


@pytest.mark.parametrize(("path", "payload"), YANDEX_ROUTES)
async def test_yandex_routes_are_401_without_a_session(client, store_id, path, payload):
    response = await client.post(f"{ADMIN}/{MISSING}/{path}", json=payload)
    assert response.status_code == 401, response.text


@pytest.mark.parametrize(("path", "payload"), YANDEX_ROUTES)
async def test_yandex_routes_are_403_for_a_courier(client, store_id, db_session, path, payload):
    await as_staff(client, db_session, store_id, "kur1", ["courier"])
    response = await client.post(f"{ADMIN}/{MISSING}/{path}", json=payload)
    assert response.status_code == 403, response.text


@pytest.mark.parametrize(("path", "payload"), YANDEX_ROUTES)
async def test_yandex_routes_are_403_for_a_customer(client, store_id, path, payload):
    assert (await register(client)).status_code == 201
    response = await client.post(f"{ADMIN}/{MISSING}/{path}", json=payload)
    assert response.status_code == 403, response.text


async def test_customer_order_shows_the_yandex_link_but_never_fee_or_external_id(
    client, shop, store_id, db_session
):
    order, customer, _ = await assigned_yandex(client, shop, store_id, db_session)
    as_cookies(client, customer)
    response = await client.get(f"/api/orders/{order['id']}")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["tracking_url"] == LINK
    assert payload["delivery_provider"] == "yandex"
    assert not {"fee", "external_id"} & keys_of(payload)
    assert EXTERNAL not in response.text
    assert str(FEE) not in response.text


async def test_customer_order_has_no_tracking_before_yandex_assignment(
    client, shop, store_id, db_session
):
    order, customer = await packed_with_customer(client, shop, store_id, db_session)
    as_cookies(client, customer)
    payload = (await client.get(f"/api/orders/{order['id']}")).json()
    assert (payload["tracking_url"], payload["delivery_provider"]) == (None, None)


async def test_yandex_failed_with_an_unknown_reason_is_422_problem_invalid(
    client, shop, store_id, db_session
):
    order, _, _ = await assigned_yandex(client, shop, store_id, db_session)
    url = f"{ADMIN}/{order['id']}/delivery/yandex"
    assert (await client.post(f"{url}/picked-up")).status_code == 200
    refused = await client.post(f"{url}/failed", json={"reason": "lost"})
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "delivery.problem_invalid"
    assert refused.json()["fields"] == {"reason": "invalid"}
    failed = await client.post(f"{url}/failed", json={"reason": "no_answer"})
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "delivery_failed"
