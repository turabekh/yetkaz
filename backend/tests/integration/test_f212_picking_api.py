import uuid

from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f209_orders_api import body, ready
from tests.integration.test_f210_admin_orders_api import as_staff, event, placed

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

BASE = "/api/staff/picking"
LINE_KEYS = {
    "id",
    "product_id",
    "name_uz",
    "name_ru",
    "unit",
    "step",
    "is_weighed",
    "requested_qty",
    "picked_qty",
    "status",
    "shelf_location",
    "zone",
    "barcodes",
    "unit_price",
    "line_total",
    "weight_approval",
    "request",
}
QUEUE_KEYS = {
    "id",
    "number",
    "placed_at",
    "customer_first_name",
    "item_count",
    "picked_count",
    "status",
    "picker",
}


def action():
    return {"client_action_id": str(uuid.uuid4())}


def weighed(qty="2.000"):
    return {**action(), "qty": qty}


def routes(order_id, item_id):
    return [
        ("get", f"{BASE}/queue", None),
        ("get", f"{BASE}/orders/{order_id}", None),
        ("post", f"{BASE}/orders/{order_id}/claim", None),
        ("post", f"{BASE}/orders/{order_id}/release", None),
        ("post", f"{BASE}/orders/{order_id}/items/{item_id}/pick", weighed()),
        ("post", f"{BASE}/orders/{order_id}/items/{item_id}/unpick", action()),
        ("post", f"{BASE}/orders/{order_id}/scan", {**action(), "code": "1"}),
    ]


async def call(client, method, url, payload):
    if method == "get":
        return await client.get(url)
    return await client.post(url, json=payload)


async def first_item(client, order_id):
    view = await client.get(f"{BASE}/orders/{order_id}")
    assert view.status_code == 200, view.text
    return view.json()["lines"][0]["id"]


async def test_cashier_courier_and_customer_get_403_on_every_route(
    client, shop, store_id, db_session
):
    address = await ready(client, shop)
    placed_order = await client.post("/api/orders", json=body(address))
    order_id = placed_order.json()["id"]
    item_id = str(uuid.uuid4())
    for method, url, payload in routes(order_id, item_id):
        response = await call(client, method, url, payload)
        assert response.status_code == 403, (url, response.text)
    for name, role in [("cash1", "cashier"), ("cour1", "courier")]:
        await as_staff(client, db_session, store_id, name, [role])
        for method, url, payload in routes(order_id, item_id):
            response = await call(client, method, url, payload)
            assert response.status_code == 403, (role, url, response.text)


async def test_picker_cannot_release_and_operator_releases_with_204(
    client, shop, store_id, db_session
):
    order = await placed(client, shop)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    assert (await client.post(f"{BASE}/orders/{order['id']}/claim")).status_code == 200
    refused = await client.post(f"{BASE}/orders/{order['id']}/release")
    assert refused.status_code == 403
    assert refused.json()["code"] == "picking.release_forbidden"
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    released = await client.post(f"{BASE}/orders/{order['id']}/release")
    assert released.status_code == 204, released.text
    queue = (await client.get(f"{BASE}/queue")).json()["items"]
    assert next(e for e in queue if e["id"] == order["id"])["picker"] is None


async def test_bad_uuid_extra_field_and_long_code_are_422(client, shop, store_id, db_session):
    order = await placed(client, shop)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    oid = order["id"]
    assert (await client.get(f"{BASE}/orders/not-a-uuid")).status_code == 422
    assert (await client.post(f"{BASE}/orders/not-a-uuid/claim")).status_code == 422
    await client.post(f"{BASE}/orders/{oid}/claim")
    item_id = await first_item(client, oid)
    bad_item = await client.post(f"{BASE}/orders/{oid}/items/xyz/pick", json=action())
    assert bad_item.status_code == 422
    bad_action = await client.post(
        f"{BASE}/orders/{oid}/items/{item_id}/pick", json={"client_action_id": "nope"}
    )
    assert bad_action.status_code == 422
    extra = await client.post(
        f"{BASE}/orders/{oid}/items/{item_id}/pick", json={**action(), "extra": "9"}
    )
    assert extra.status_code == 422
    long_code = await client.post(f"{BASE}/orders/{oid}/scan", json={**action(), "code": "1" * 65})
    assert long_code.status_code == 422


async def test_queue_and_line_json_shapes(client, shop, store_id, db_session):
    order = await placed(client, shop)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    queue = (await client.get(f"{BASE}/queue")).json()
    assert set(queue) == {"items"}
    entry = queue["items"][0]
    assert set(entry) == QUEUE_KEYS
    assert (entry["id"], entry["status"], entry["picker"]) == (order["id"], "confirmed", None)
    assert (entry["item_count"], entry["picked_count"]) == (1, 0)
    claimed = (await client.post(f"{BASE}/orders/{order['id']}/claim")).json()
    assert claimed["progress"] == {"done": 0, "total": 1}
    assert set(claimed["picker"]) == {"id", "name"}
    line = claimed["lines"][0]
    assert set(line) == LINE_KEYS
    assert (line["status"], line["picked_qty"], line["requested_qty"]) == ("pending", None, "2.000")
    picked = await client.post(
        f"{BASE}/orders/{order['id']}/items/{line['id']}/pick", json=weighed()
    )
    assert picked.status_code == 200, picked.text
    assert set(picked.json()) == LINE_KEYS
    assert (picked.json()["status"], picked.json()["picked_qty"]) == ("picked", "2.000")


async def test_not_claimer_and_action_conflict_codes(client, shop, store_id, db_session):
    order = await placed(client, shop, "1")
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    await client.post(f"{BASE}/orders/{order['id']}/claim")
    item_id = await first_item(client, order["id"])
    shared = weighed("1.000")
    ok = await client.post(f"{BASE}/orders/{order['id']}/items/{item_id}/pick", json=shared)
    assert ok.status_code == 200
    other_line = f"{BASE}/orders/{order['id']}/items/{uuid.uuid4()}/pick"
    clash = await client.post(other_line, json=shared)
    assert clash.status_code == 409
    assert clash.json()["code"] == "picking.action_conflict"
    await as_staff(client, db_session, store_id, "pick2", ["picker"])
    url = f"{BASE}/orders/{order['id']}/items/{item_id}/unpick"
    refused = await client.post(url, json=action())
    assert refused.status_code == 403
    assert refused.json()["code"] == "picking.not_claimer"


async def test_operator_picks_without_claim_but_picker_on_unclaimed_order_is_403(
    client, shop, store_id, db_session
):
    order = await placed(client, shop)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    await client.post(f"{BASE}/orders/{order['id']}/claim")
    item_id = await first_item(client, order["id"])
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    assert (await client.post(f"{BASE}/orders/{order['id']}/release")).status_code == 204
    picked = await client.post(f"{BASE}/orders/{order['id']}/items/{item_id}/pick", json=weighed())
    assert picked.status_code == 200, picked.text
    await as_staff(client, db_session, store_id, "pick2", ["picker"])
    refused = await client.post(
        f"{BASE}/orders/{order['id']}/items/{item_id}/unpick", json=action()
    )
    assert refused.status_code == 403
    assert refused.json()["code"] == "picking.not_claimer"


async def test_scanning_an_unknown_code_is_404_barcode_not_in_order(
    client, shop, store_id, db_session
):
    order = await placed(client, shop)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    await client.post(f"{BASE}/orders/{order['id']}/claim")
    response = await client.post(
        f"{BASE}/orders/{order['id']}/scan", json={**action(), "code": "0000"}
    )
    assert response.status_code == 404
    assert response.json()["code"] == "picking.barcode_not_in_order"


async def test_replay_after_cancel_returns_the_line_and_pick_list_is_then_404(
    client, shop, store_id, db_session
):
    order = await placed(client, shop)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    await client.post(f"{BASE}/orders/{order['id']}/claim")
    item_id = await first_item(client, order["id"])
    sent = weighed()
    url = f"{BASE}/orders/{order['id']}/items/{item_id}/pick"
    assert (await client.post(url, json=sent)).status_code == 200
    client.cookies.clear()
    await f007.login(client)
    assert (await event(client, order["id"], "cancel", "customer left")).status_code == 200
    client.cookies.clear()
    await f007.login(client, "pick1")
    replay = await client.post(url, json=sent)
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == item_id
    fresh = await client.post(url, json=action())
    assert fresh.status_code == 409
    assert fresh.json()["code"] == "picking.not_open"
    await as_staff(client, db_session, store_id, "pick3", ["picker"])
    gone = await client.get(f"{BASE}/orders/{order['id']}")
    assert gone.status_code == 404
    assert gone.json()["code"] == "picking.order_not_found"
