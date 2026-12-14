from datetime import datetime

from sqlalchemy import select

from app.core.ids import new_id
from app.infra.db.models import OrderRow
from app.infra.db.repos.picking import SqlPickingRepo
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f209_orders_api import body as order_body
from tests.integration.test_f209_orders_api import item
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f211_tracking_api import as_cookies, placed_as_customer
from tests.integration.test_f215_packing_api import (
    claimed_order,
    pack_url,
    packed_order,
    picked,
    relogin,
)
from tests.integration.test_outside_courier_link_api import DRIVER
from tests.integration.test_picker_send_api import courier_id, send_url
from tests.integration.test_self_delivery_api import COURIER, take_url

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

OUTGOING = "/api/staff/picking/outgoing"
ITEM_FIELDS = {
    "id",
    "number",
    "status",
    "customer_first_name",
    "landmark",
    "total",
    "payment_method",
    "bag_count",
    "since",
    "delivery",
}
DELIVERY_FIELDS = {"provider", "status", "courier_id", "courier_name", "courier_phone"}


async def outgoing(client):
    response = await client.get(OUTGOING)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"to_send", "on_the_way"}
    return body


def ids(items):
    return [item["id"] for item in items]


def found(items, order):
    return next(item for item in items if item["id"] == order["id"])


async def test_a_packed_order_without_a_delivery_is_listed_to_send_with_the_ui_fields(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    body = await outgoing(client)
    assert ids(body["to_send"]) == [order["id"]]
    assert body["on_the_way"] == []
    item = body["to_send"][0]
    assert set(item) == ITEM_FIELDS
    row = await db_session.scalar(
        select(OrderRow).where(OrderRow.store_id == store_id, OrderRow.id == order["id"])
    )
    assert (item["number"], item["status"], item["bag_count"]) == (order["number"], "packed", 2)
    assert (item["total"], item["payment_method"]) == (row.total, row.payment_method)
    assert item["landmark"] == row.address["landmark"]
    assert item["landmark"]
    assert datetime.fromisoformat(item["since"]) == row.packed_at
    assert item["delivery"] is None
    assert "phone" not in str(item).replace("courier_phone", "")


async def test_sending_to_a_store_courier_moves_the_order_on_the_way_with_the_couriers_name(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    courier = await courier_id(client, db_session, store_id)
    sent = await client.post(send_url(order, "courier"), json={"courier_id": courier})
    assert sent.status_code == 200, sent.text
    body = await outgoing(client)
    assert body["to_send"] == []
    assert ids(body["on_the_way"]) == [order["id"]]
    item = body["on_the_way"][0]
    assert item["status"] == "packed"
    assert set(item["delivery"]) == DELIVERY_FIELDS
    assert item["delivery"] == {
        "provider": "own",
        "status": "assigned",
        "courier_id": courier,
        "courier_name": "kur1",
        "courier_phone": None,
    }


async def test_an_outside_taxi_delivery_is_on_the_way_with_its_stored_name_and_phone(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    sent = await client.post(send_url(order, "outside"), json=DRIVER)
    assert sent.status_code == 200, sent.text
    body = await outgoing(client)
    assert body["to_send"] == []
    item = found(body["on_the_way"], order)
    assert item["status"] == "out_for_delivery"
    assert item["delivery"] == {
        "provider": "outside",
        "status": "picked_up",
        "courier_id": None,
        "courier_name": "Sam Taxi",
        "courier_phone": "+998901234567",
    }


async def test_an_out_for_delivery_order_taken_by_staff_is_on_the_way_with_its_active_delivery(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    taken = await client.post(take_url(order))
    assert taken.status_code == 200, taken.text
    body = await outgoing(client)
    assert body["to_send"] == []
    item = found(body["on_the_way"], order)
    assert item["status"] == "out_for_delivery"
    assert (item["delivery"]["provider"], item["delivery"]["status"]) == ("own", "picked_up")
    assert item["delivery"]["courier_name"] == "pick1"
    assert item["delivery"]["courier_id"] == (await client.get("/api/auth/me")).json()["id"]


async def test_a_delivered_order_is_in_neither_list(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    delivery = (await client.post(take_url(order))).json()
    done = await client.post(f"{COURIER}/{delivery['id']}/delivered", json={})
    assert done.status_code == 200, done.text
    assert await outgoing(client) == {"to_send": [], "on_the_way": []}


async def test_a_cancelled_order_is_in_neither_list(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    await relogin(client)
    moved = await client.post(
        f"{ADMIN}/{order['id']}/override",
        json={"to_status": "cancelled", "reason": "Customer changed their mind"},
    )
    assert moved.status_code == 200, moved.text
    assert await outgoing(client) == {"to_send": [], "on_the_way": []}


async def test_a_delivery_failed_order_is_listed_to_send_with_its_last_delivery(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    delivery = (await client.post(take_url(order))).json()
    failed = await client.post(f"{COURIER}/{delivery['id']}/problem", json={"reason": "no_answer"})
    assert failed.status_code == 200, failed.text
    body = await outgoing(client)
    assert body["on_the_way"] == []
    item = found(body["to_send"], order)
    assert item["status"] == "delivery_failed"
    assert (item["delivery"]["provider"], item["delivery"]["status"]) == ("own", "failed")
    assert item["delivery"]["courier_name"] == "pick1"


async def test_every_picker_sees_the_stores_orders_oldest_first(client, shop, store_id, db_session):
    first, customer, item_id = await claimed_order(client, shop, store_id, db_session)
    await picked(client, first, item_id)
    assert (await client.post(pack_url(first), json={"bag_count": 2})).status_code == 200
    as_cookies(client, customer)
    address = (await client.get("/api/me/addresses")).json()["items"][0]
    await client.put(item(shop["olma"]), json={"qty": "2"})
    placed = await client.post("/api/orders", json=order_body(address))
    assert placed.status_code == 201, placed.text
    second = placed.json()
    await as_staff(client, db_session, store_id, "pick2", ["picker"])
    view = (await client.post(f"/api/staff/picking/orders/{second['id']}/claim")).json()
    await picked(client, second, view["lines"][0]["id"])
    assert (await client.post(pack_url(second), json={"bag_count": 1})).status_code == 200
    body = await outgoing(client)
    assert ids(body["to_send"]) == [first["id"], second["id"]]
    times = [datetime.fromisoformat(item["since"]) for item in body["to_send"]]
    assert times == sorted(times)
    await relogin(client, "pick1")
    assert ids((await outgoing(client))["to_send"]) == [first["id"], second["id"]]


async def test_orders_of_another_store_are_not_listed_by_the_repo_query(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    repo = SqlPickingRepo(db_session)
    mine = await repo.outgoing(store_id)
    assert [entry.id for entry in mine.to_send] == [order["id"]]
    other = await repo.outgoing(new_id())
    assert (other.to_send, other.on_the_way) == ([], [])


async def test_the_queue_response_is_unchanged_and_does_not_list_packed_orders(
    client, shop, store_id, db_session
):
    await packed_order(client, shop, store_id, db_session)
    listed = await client.get("/api/staff/picking/queue")
    assert listed.status_code == 200
    assert listed.json() == {"items": []}


async def test_customer_courier_cashier_and_anonymous_are_refused_but_staff_roles_are_allowed(
    client, shop, store_id, db_session
):
    _, customer = await placed_as_customer(client, shop)
    as_cookies(client, customer)
    assert (await client.get(OUTGOING)).status_code == 403
    for username, roles in (("kur9", ["courier"]), ("cash1", ["cashier"])):
        await as_staff(client, db_session, store_id, username, roles)
        assert (await client.get(OUTGOING)).status_code == 403
    client.cookies.clear()
    assert (await client.get(OUTGOING)).status_code == 401
    for username, roles in (("pick5", ["picker"]), ("op5", ["operator"]), ("adm5", ["admin"])):
        await as_staff(client, db_session, store_id, username, roles)
        assert (await client.get(OUTGOING)).status_code == 200
    await relogin(client)
    assert (await client.get(OUTGOING)).status_code == 200
