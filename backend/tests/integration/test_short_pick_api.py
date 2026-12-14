import uuid
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.infra.db.models import ProductRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import INSIDE, shop
from tests.integration.test_f209_orders_api import body, level, ready
from tests.integration.test_f210_admin_orders_api import as_staff

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

PICK = "/api/staff/picking"
PRICE = 7000


def action():
    return {"client_action_id": str(uuid.uuid4())}


def url(order, item_id, name):
    return f"{PICK}/orders/{order['id']}/items/{item_id}/{name}"


async def stock(db_session, product_id):
    row = await level(db_session, product_id)
    return row.on_hand, row.reserved


@pytest.fixture
async def pieces(client, shop, store_id, db_session):
    await db_session.execute(
        update(ProductRow)
        .where(ProductRow.id == shop["olma"])
        .values(is_weighed=False, unit="piece", step=Decimal("1.000"), price=PRICE)
    )
    await db_session.flush()
    address = await ready(client, shop, "5")
    placed = await client.post("/api/orders", json=body(address))
    assert placed.status_code == 201, placed.text
    order = placed.json()
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    view = await client.post(f"{PICK}/orders/{order['id']}/claim")
    assert view.status_code == 200, view.text
    line = view.json()["lines"][0]
    assert (line["is_weighed"], line["requested_qty"], line["step"]) == (False, "5.000", "1.000")
    return order, line["id"], view.json()


async def test_short_pick_takes_the_smaller_qty_from_stock_and_lowers_the_totals(
    client, shop, db_session, pieces
):
    order, item_id, _ = pieces
    assert await stock(db_session, shop["olma"]) == (Decimal("10.000"), Decimal("5.000"))
    response = await client.post(url(order, item_id, "pick"), json={**action(), "qty": "2.000"})
    assert response.status_code == 200, response.text
    line = response.json()
    assert (line["status"], line["picked_qty"], line["line_total"]) == (
        "picked",
        "2.000",
        2 * PRICE,
    )
    assert (line["weight_approval"], line["request"]) == (None, None)
    assert await stock(db_session, shop["olma"]) == (Decimal("8.000"), Decimal("0.000"))
    view = (await client.get(f"{PICK}/orders/{order['id']}")).json()
    assert (view["status"], view["subtotal"]) == ("picking", 2 * PRICE)
    assert view["total"] == 2 * PRICE + view["delivery_fee"]


async def test_qty_equal_to_requested_picks_the_whole_line(client, shop, db_session, pieces):
    order, item_id, _ = pieces
    response = await client.post(url(order, item_id, "pick"), json={**action(), "qty": "5.000"})
    assert response.status_code == 200, response.text
    line = response.json()
    assert (line["status"], line["picked_qty"], line["line_total"]) == (
        "picked",
        "5.000",
        5 * PRICE,
    )
    assert await stock(db_session, shop["olma"]) == (Decimal("5.000"), Decimal("0.000"))


async def test_qty_above_requested_is_refused_as_not_weighed(client, shop, db_session, pieces):
    order, item_id, _ = pieces
    refused = await client.post(url(order, item_id, "pick"), json={**action(), "qty": "6.000"})
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "picking.weight_not_allowed"
    assert refused.json()["fields"] == {"qty": "not_weighed"}
    assert await stock(db_session, shop["olma"]) == (Decimal("10.000"), Decimal("5.000"))


async def test_qty_off_the_product_step_is_refused_as_invalid(client, shop, db_session, pieces):
    order, item_id, _ = pieces
    refused = await client.post(url(order, item_id, "pick"), json={**action(), "qty": "1.500"})
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "picking.weight_invalid"
    assert refused.json()["fields"] == {"qty": "step"}
    view = (await client.get(f"{PICK}/orders/{order['id']}")).json()
    assert view["lines"][0]["status"] == "pending"
    assert await stock(db_session, shop["olma"]) == (Decimal("10.000"), Decimal("5.000"))


async def test_unpick_of_a_short_line_returns_stock_and_reserves_the_requested_qty(
    client, shop, db_session, pieces
):
    order, item_id, _ = pieces
    await client.post(url(order, item_id, "pick"), json={**action(), "qty": "2.000"})
    undone = await client.post(url(order, item_id, "unpick"), json=action())
    assert undone.status_code == 200, undone.text
    line = undone.json()
    assert (line["status"], line["picked_qty"], line["line_total"]) == ("pending", None, 5 * PRICE)
    assert await stock(db_session, shop["olma"]) == (Decimal("10.000"), Decimal("5.000"))
    view = (await client.get(f"{PICK}/orders/{order['id']}")).json()
    assert view["subtotal"] == 5 * PRICE


async def test_slip_changes_report_the_short_pick(client, shop, db_session, pieces):
    order, item_id, _ = pieces
    await client.post(url(order, item_id, "pick"), json={**action(), "qty": "2.000"})
    packed = await client.post(f"{PICK}/orders/{order['id']}/pack", json={"bag_count": 1})
    assert packed.status_code == 200, packed.text
    slip = packed.json()
    assert [(c["kind"], c["item_id"], c["from_qty"], c["to_qty"]) for c in slip["changes"]] == [
        ("short", item_id, "5.000", "2.000")
    ]
    assert slip["lines"][0]["final_qty"] == "2.000"
    assert slip["amount_to_collect"] == 2 * PRICE + slip["delivery_fee"]
    again = (await client.get(f"{PICK}/orders/{order['id']}/slip")).json()
    assert again["changes"] == slip["changes"]


async def test_replaying_a_short_pick_with_the_same_action_id_changes_nothing(
    client, shop, db_session, pieces
):
    order, item_id, _ = pieces
    payload = {**action(), "qty": "2.000"}
    first = await client.post(url(order, item_id, "pick"), json=payload)
    again = await client.post(url(order, item_id, "pick"), json=payload)
    assert (first.status_code, again.status_code) == (200, 200)
    assert again.json() == first.json()
    assert await stock(db_session, shop["olma"]) == (Decimal("8.000"), Decimal("0.000"))


async def test_pick_list_and_claim_carry_phone_landmark_and_payment_method(
    client, shop, store_id, db_session, pieces
):
    order, _, claimed = pieces
    expected = ("+998901234567", INSIDE["landmark"], "cash")
    assert (claimed["customer_phone"], claimed["landmark"], claimed["payment_method"]) == expected
    view = (await client.get(f"{PICK}/orders/{order['id']}")).json()
    assert (view["customer_phone"], view["landmark"], view["payment_method"]) == expected


async def test_a_picker_who_has_not_claimed_the_order_sees_no_phone_or_landmark(
    client, shop, store_id, db_session, pieces
):
    order, _, _ = pieces
    await as_staff(client, db_session, store_id, "pick2", ["picker"])
    response = await client.get(f"{PICK}/orders/{order['id']}")
    assert response.status_code == 200, response.text
    view = response.json()
    assert (view["customer_phone"], view["landmark"], view["payment_method"]) == (
        None,
        None,
        "cash",
    )
