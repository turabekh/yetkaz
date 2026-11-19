import uuid
from datetime import timedelta

from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f209_orders_api import body, ready
from tests.integration.test_f210_admin_orders_api import as_staff
from tests.integration.test_f211_tracking_api import as_cookies

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

PICK = "/api/staff/picking"


async def claimed(client, shop, store_id, db_session, policy):
    address = await ready(client, shop, "2")
    placed = await client.post("/api/orders", json=body(address, substitution_policy=policy))
    assert placed.status_code == 201, placed.text
    order, customer = placed.json(), dict(client.cookies)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    pick = (await client.post(f"{PICK}/orders/{order['id']}/claim")).json()
    assert pick["substitution_policy"] == policy
    return order, customer, pick["lines"][0]["id"]


def url(order, item_id, action):
    return f"{PICK}/orders/{order['id']}/items/{item_id}/{action}"


def sub(product_id, qty="2.000"):
    return {"client_action_id": str(uuid.uuid4()), "product_id": product_id, "qty": qty}


async def test_marking_out_over_http_zeroes_the_line_and_totals(client, shop, store_id, db_session):
    order, _, item_id = await claimed(client, shop, store_id, db_session, "call_me")
    response = await client.post(
        url(order, item_id, "out"), json={"client_action_id": str(uuid.uuid4())}
    )
    assert response.status_code == 200, response.text
    assert (response.json()["status"], response.json()["line_total"]) == ("out", 0)
    pick = (await client.get(f"{PICK}/orders/{order['id']}")).json()
    assert pick["subtotal"] == 0


async def test_call_me_substitute_shows_request_json_to_picker_and_customer(
    client, shop, store_id, db_session
):
    order, customer, item_id = await claimed(client, shop, store_id, db_session, "call_me")
    response = await client.post(url(order, item_id, "substitute"), json=sub(shop["anor"]))
    assert response.status_code == 200, response.text
    request = response.json()["request"]
    assert request["kind"] == "substitute"
    assert request["expires_at"] is not None
    substitute = request["substitute"]
    assert set(substitute) == {
        "product_id",
        "name_uz",
        "name_ru",
        "unit",
        "qty",
        "price",
        "line_total",
    }
    assert (substitute["product_id"], substitute["qty"]) == (shop["anor"], "2.000")
    assert substitute["name_uz"].startswith("Anor")
    assert substitute["line_total"] == substitute["price"] * 2
    as_cookies(client, customer)
    mine = (await client.get(f"/api/orders/{order['id']}")).json()
    assert mine["status"] == "awaiting_customer"
    seen = mine["items"][0]["request"]
    assert seen["kind"] == "substitute"
    assert seen["substitute"] == substitute
    assert "telegram_chat_id" not in seen
    assert "created_by" not in seen


async def test_best_match_substitute_links_new_line_to_original(client, shop, store_id, db_session):
    order, customer, item_id = await claimed(client, shop, store_id, db_session, "best_match")
    response = await client.post(url(order, item_id, "substitute"), json=sub(shop["anor"]))
    assert response.status_code == 200, response.text
    as_cookies(client, customer)
    items = {
        i["product_id"]: i for i in (await client.get(f"/api/orders/{order['id']}")).json()["items"]
    }
    assert items[shop["olma"]]["status"] == "substituted"
    assert items[shop["anor"]]["substitute_for"] == item_id
    assert items[shop["olma"]]["substitute_for"] is None


async def test_no_substitute_policy_refuses_with_409(client, shop, store_id, db_session):
    order, _, item_id = await claimed(client, shop, store_id, db_session, "no_substitute")
    response = await client.post(url(order, item_id, "substitute"), json=sub(shop["anor"]))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "picking.substitution_not_allowed"


async def test_substitute_already_in_order_is_409(client, shop, store_id, db_session):
    order, _, item_id = await claimed(client, shop, store_id, db_session, "best_match")
    response = await client.post(url(order, item_id, "substitute"), json=sub(shop["olma"]))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "picking.substitute_in_order"


async def test_substituting_a_line_that_is_out_is_409_line_not_pending(
    client, shop, store_id, db_session
):
    order, _, item_id = await claimed(client, shop, store_id, db_session, "best_match")
    await client.post(url(order, item_id, "out"), json={"client_action_id": str(uuid.uuid4())})
    response = await client.post(url(order, item_id, "substitute"), json=sub(shop["anor"]))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "picking.line_not_pending"


async def test_bad_bodies_are_422_and_customer_and_courier_are_403(
    client, shop, store_id, db_session
):
    order, customer, item_id = await claimed(client, shop, store_id, db_session, "call_me")
    for payload in (
        sub("not-a-uuid"),
        sub(shop["anor"], "NaN"),
        sub(shop["anor"], "-1"),
        {**sub(shop["anor"]), "extra": 1},
    ):
        response = await client.post(url(order, item_id, "substitute"), json=payload)
        assert response.status_code == 422, payload
    assert (await client.post(url(order, item_id, "out"), json={})).status_code == 422
    bad = f"{PICK}/orders/nope/items/{item_id}/out"
    assert (await client.post(bad, json={"client_action_id": str(uuid.uuid4())})).status_code == 422
    as_cookies(client, customer)
    for action, payload in (
        ("out", {"client_action_id": str(uuid.uuid4())}),
        ("substitute", sub(shop["anor"])),
    ):
        assert (await client.post(url(order, item_id, action), json=payload)).status_code == 403
    await as_staff(client, db_session, store_id, "courier1", ["courier"])
    assert (
        await client.post(url(order, item_id, "substitute"), json=sub(shop["anor"]))
    ).status_code == 403


async def test_answering_an_expired_request_over_http_is_409_request_expired(
    client, shop, store_id, db_session, clock
):
    order, customer, item_id = await claimed(client, shop, store_id, db_session, "call_me")
    response = await client.post(url(order, item_id, "substitute"), json=sub(shop["anor"]))
    assert response.status_code == 200, response.text
    request_id = response.json()["request"]["id"]
    clock.advance(timedelta(minutes=6))
    as_cookies(client, customer)
    answered = await client.post(
        f"/api/orders/{order['id']}/approvals/{request_id}", json={"decision": "approve"}
    )
    assert answered.status_code == 409, answered.text
    assert answered.json()["code"] == "picking.request_expired"
    mine = (await client.get(f"/api/orders/{order['id']}")).json()
    assert mine["status"] == "awaiting_customer"
    assert mine["items"][0]["request"]["id"] == request_id
