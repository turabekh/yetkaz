import uuid

from sqlalchemy import event as sa_event
from sqlalchemy import text

from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f204_catalog_api import set_setting
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f209_orders_api import body, item, ready
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff, event
from tests.integration.test_f211_tracking_api import as_cookies, placed_as_customer
from tests.integration.test_f213_weighed_api import PICK, answer_url
from tests.integration.test_f215_packing_api import relogin
from tests.integration.test_f216_courier_api import COURIER, assigned

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

BOARD = "/api/staff/operations/board"
VERSION = "/api/staff/operations/board/version"


async def orders_placed(client, shop, count):
    address = await ready(client, shop, "2")
    placed = []
    for _ in range(count):
        await client.put(item(shop["olma"]), json={"qty": "2"})
        response = await client.post("/api/orders", json=body(address))
        assert response.status_code == 201, response.text
        placed.append(response.json())
    customer = dict(client.cookies)
    client.cookies.clear()
    return placed, customer


def column(board, status):
    return next(c for c in board["columns"] if c["status"] == status)


async def version(client):
    response = await client.get(VERSION)
    assert response.status_code == 200, response.text
    return response.json()["version"]


async def test_operator_board_groups_active_orders_oldest_first_with_card_fields(
    client, shop, store_id, db_session, clock
):
    (first, second), _ = await orders_placed(client, shop, 2)
    await db_session.execute(
        text("UPDATE orders SET placed_at = placed_at - interval '50 minutes' WHERE id = :i"),
        {"i": first["id"]},
    )
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    response = await client.get(BOARD)
    assert response.status_code == 200, response.text
    board = response.json()
    assert set(board) == {"version", "generated_at", "thresholds", "columns", "summary"}
    assert board["thresholds"] == {"late_minutes": 45, "stuck_minutes": 20}
    assert [c["status"] for c in board["columns"]] == [
        "confirmed",
        "picking",
        "awaiting_customer",
        "packed",
        "out_for_delivery",
        "delivery_failed",
    ]
    confirmed = column(board, "confirmed")
    assert confirmed["count"] == 2
    assert [c["id"] for c in confirmed["cards"]] == [first["id"], second["id"]]
    card = confirmed["cards"][0]
    assert set(card) == {
        "id",
        "number",
        "status",
        "placed_at",
        "status_since",
        "age_minutes",
        "status_minutes",
        "customer",
        "landmark",
        "total",
        "payment_method",
        "amount_due",
        "payment_status",
        "picker",
        "courier",
        "pending_requests",
        "flags",
        "delivery_provider",
        "delivery_status",
        "tracking_url",
        "delivery_auto",
        "dispatch_hold",
    }
    assert (card["delivery_provider"], card["delivery_status"], card["tracking_url"]) == (
        None,
        None,
        None,
    )
    assert (card["delivery_auto"], card["dispatch_hold"]) == (False, None)
    assert card["customer"] == {"first_name": "Sam", "phone": "+998901234567"}
    assert card["landmark"]
    assert (card["total"], card["amount_due"]) == (first["total"], first["total"])
    assert (card["payment_method"], card["payment_status"]) == ("cash", "unpaid")
    assert (card["picker"], card["courier"], card["pending_requests"]) == (None, None, 0)
    assert card["age_minutes"] == 50
    assert card["flags"] == ["late"]
    assert confirmed["cards"][1]["flags"] == []
    await db_session.execute(
        text(
            "UPDATE order_events SET created_at = created_at - interval '21 minutes'"
            " WHERE order_id IN (:a, :b)"
        ),
        {"a": first["id"], "b": second["id"]},
    )
    await db_session.execute(
        text("UPDATE orders SET placed_at = placed_at - interval '21 minutes' WHERE id = :i"),
        {"i": second["id"]},
    )
    later = column((await client.get(BOARD)).json(), "confirmed")["cards"]
    assert later[1]["flags"] == ["stuck"]
    assert later[0]["flags"] == ["late", "stuck"]


async def test_cancelled_and_delivered_leave_the_board_and_count_in_today_summary(
    client, shop, store_id, db_session, clock
):
    order, delivery = await assigned(client, shop, store_id, db_session)
    board = (await client.get(BOARD)).json()
    before = board["version"]
    packed = column(board, "packed")["cards"]
    card = next(c for c in packed if c["id"] == order["id"])
    assert card["picker"]["name"] == "pick1"
    assert (card["courier"]["name"], card["courier"]["delivery_status"]) == ("kur1", "assigned")
    await relogin(client, "kur1")
    await client.post(f"{COURIER}/{delivery['id']}/picked-up")
    await client.post(f"{COURIER}/{delivery['id']}/delivered", json={"cash_collected": 5000})
    await relogin(client)
    board = (await client.get(BOARD)).json()
    assert board["version"] != before
    ids = [c["id"] for col in board["columns"] for c in col["cards"]]
    assert order["id"] not in ids
    assert board["summary"] == {"delivered_today": 1, "cancelled_today": 0}
    await db_session.execute(
        text(
            "UPDATE order_events SET created_at = created_at - interval '1 day' WHERE order_id = :i"
        ),
        {"i": order["id"]},
    )
    board = (await client.get(BOARD)).json()
    assert board["summary"] == {"delivered_today": 0, "cancelled_today": 0}


async def test_a_cancelled_order_counts_as_cancelled_today_and_is_not_shown(
    client, shop, store_id, db_session
):
    (order,), _ = await orders_placed(client, shop, 1)
    await relogin(client)
    cancelled = await event(client, order["id"], "cancel", "Customer asked")
    assert cancelled.status_code == 200, cancelled.text
    board = (await client.get(BOARD)).json()
    assert column(board, "confirmed")["count"] == 0
    assert board["summary"] == {"delivered_today": 0, "cancelled_today": 1}


async def test_version_changes_on_transition_assignment_and_payment(
    client, shop, store_id, db_session
):
    (order,), _ = await orders_placed(client, shop, 1)
    await relogin(client)
    start = await version(client)
    assert start == await version(client)
    assert (await client.get(BOARD)).json()["version"] == start
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    assert (await client.post(f"/api/staff/picking/orders/{order['id']}/claim")).status_code == 200
    await relogin(client)
    claimed = await version(client)
    assert claimed != start
    await db_session.execute(
        text("UPDATE orders SET payment_method = 'transfer' WHERE id = :i"), {"i": order["id"]}
    )
    transfer = await version(client)
    paid = await client.post(
        f"{ADMIN}/{order['id']}/payments/transfer", json={"amount": order["total"]}
    )
    assert paid.status_code == 201, paid.text
    after_payment = await version(client)
    assert after_payment != transfer
    flagged = column((await client.get(BOARD)).json(), "picking")["cards"][0]
    assert ("transfer_unpaid" in flagged["flags"], flagged["amount_due"]) == (False, 0)


async def test_version_changes_when_a_courier_is_assigned(client, shop, store_id, db_session):
    order, _ = await assigned(client, shop, store_id, db_session)
    before = await version(client)
    await f007.add_user(db_session, store_id, "kur2", ["courier"])
    couriers = (await client.get("/api/admin/couriers")).json()["items"]
    other = next(c for c in couriers if c["name"] == "kur2")
    moved = await client.post(f"{ADMIN}/{order['id']}/delivery", json={"courier_id": other["id"]})
    assert moved.status_code == 200, moved.text
    assert await version(client) != before


async def test_picker_courier_and_customer_get_403_on_the_board(client, shop, store_id, db_session):
    _, customer = await orders_placed(client, shop, 1)
    client.cookies.update(customer)
    assert (await client.get(BOARD)).status_code == 403
    assert (await client.get(VERSION)).status_code == 403
    for username, roles in (("pick7", ["picker"]), ("kur7", ["courier"])):
        await as_staff(client, db_session, store_id, username, roles)
        assert (await client.get(BOARD)).status_code == 403
        assert (await client.get(VERSION)).status_code == 403
    client.cookies.clear()
    assert (await client.get(BOARD)).status_code == 401


async def test_board_query_count_does_not_grow_with_orders(client, shop, store_id, db_session):
    _, customer = await orders_placed(client, shop, 1)
    await relogin(client)
    statements: list[int] = []

    def count(*_args):
        statements.append(1)

    engine = db_session.bind.engine.sync_engine
    sa_event.listen(engine, "before_cursor_execute", count)
    try:
        await client.get(BOARD)
        few = len(statements)
        client.cookies.clear()
        client.cookies.update(customer)
        address = (await client.get("/api/me/addresses")).json()
        address_id = (address["items"] if isinstance(address, dict) else address)[0]["id"]
        for _ in range(4):
            await client.put(item(shop["olma"]), json={"qty": "1"})
            placed = await client.post("/api/orders", json=body({"id": address_id}))
            assert placed.status_code == 201, placed.text
        await relogin(client)
        statements.clear()
        board = (await client.get(BOARD)).json()
    finally:
        sa_event.remove(engine, "before_cursor_execute", count)
    assert column(board, "confirmed")["count"] == 5
    assert len(statements) == few
    assert few <= 15


async def test_board_thresholds_follow_the_ops_settings(
    client, shop, store_id, db_session, application
):
    await set_setting(application, db_session, store_id, "ops.late_minutes", 30)
    await set_setting(application, db_session, store_id, "ops.stuck_minutes", 7)
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    board = (await client.get(BOARD)).json()
    assert board["thresholds"] == {"late_minutes": 30, "stuck_minutes": 7}


async def claimed_by_picker(client, shop, store_id, db_session):
    order, customer = await placed_as_customer(client, shop)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    claimed = (await client.post(f"{PICK}/orders/{order['id']}/claim")).json()
    return order, customer, claimed["lines"][0]["id"]


async def operator_version(client, back_as="pick1"):
    await relogin(client)
    current = await version(client)
    await relogin(client, back_as)
    return current


async def pick(client, order, item_id, qty):
    response = await client.post(
        f"{PICK}/orders/{order['id']}/items/{item_id}/pick",
        json={"client_action_id": str(uuid.uuid4()), "qty": qty},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_version_changes_when_a_weight_request_is_created_and_answered(
    client, shop, store_id, db_session
):
    order, customer, item_id = await claimed_by_picker(client, shop, store_id, db_session)
    before = await operator_version(client)
    request_id = (await pick(client, order, item_id, "2.500"))["request"]["id"]
    requested = await operator_version(client)
    assert requested != before
    as_cookies(client, customer)
    answered = await client.post(answer_url(order, request_id), json={"decision": "approve"})
    assert answered.status_code == 200, answered.text
    await relogin(client)
    assert await version(client) != requested


async def test_version_changes_on_a_weighed_pick_that_changes_the_total(
    client, shop, store_id, db_session, application
):
    await set_setting(application, db_session, store_id, "picking.overweight_pct", 50)
    order, _, item_id = await claimed_by_picker(client, shop, store_id, db_session)
    before = await operator_version(client)
    picked = await pick(client, order, item_id, "2.500")
    assert picked["request"] is None
    await relogin(client)
    card = column((await client.get(BOARD)).json(), "picking")["cards"][0]
    assert card["total"] != order["total"]
    assert await version(client) != before


async def test_version_changes_when_the_picker_releases_the_order(
    client, shop, store_id, db_session
):
    order, _, _ = await claimed_by_picker(client, shop, store_id, db_session)
    before = await operator_version(client)
    await relogin(client)
    released = await client.post(f"{PICK}/orders/{order['id']}/release")
    assert released.status_code == 204, released.text
    assert await version(client) != before


async def test_version_changes_when_an_order_is_cancelled_off_the_board(
    client, shop, store_id, db_session
):
    (order,), _ = await orders_placed(client, shop, 1)
    await relogin(client)
    before = await version(client)
    cancelled = await event(client, order["id"], "cancel", "Customer asked")
    assert cancelled.status_code == 200, cancelled.text
    assert await version(client) != before
