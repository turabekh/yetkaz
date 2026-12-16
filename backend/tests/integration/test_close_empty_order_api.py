import uuid
from decimal import Decimal

from sqlalchemy import select, update

from app.infra.db.models import (
    AuditLogRow,
    JobRow,
    OrderEventRow,
    OrderRow,
    StockReservationRow,
    UserRow,
)
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f209_orders_api import body, level, ready
from tests.integration.test_f210_admin_orders_api import as_staff
from tests.integration.test_f211_tracking_api import as_cookies

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

PICK = "/api/staff/picking"
REASON_UZ = "Buyurtmadagi mahsulotlar do\u2018konda qolmagan."
REASON_RU = "Товаров из заказа нет в наличии."


def action(**extra):
    return {"client_action_id": str(uuid.uuid4()), **extra}


def url(order, item_id, name):
    return f"{PICK}/orders/{order['id']}/items/{item_id}/{name}"


def close_url(order):
    return f"{PICK}/orders/{order['id']}/close-empty"


async def claimed(client, shop, store_id, db_session, policy="no_substitute"):
    address = await ready(client, shop, "2")
    placed = await client.post("/api/orders", json=body(address, substitution_policy=policy))
    assert placed.status_code == 201, placed.text
    order, customer = placed.json(), dict(client.cookies)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    view = await client.post(f"{PICK}/orders/{order['id']}/claim")
    assert view.status_code == 200, view.text
    return order, customer, view.json()["lines"][0]["id"]


async def marked_out(client, shop, store_id, db_session):
    order, customer, item_id = await claimed(client, shop, store_id, db_session)
    out = await client.post(url(order, item_id, "out"), json=action())
    assert out.status_code == 200, out.text
    assert out.json()["status"] == "out"
    return order, customer, item_id


async def stock(db_session, product_id):
    row = await level(db_session, product_id)
    return row.on_hand, row.reserved


async def order_row(db_session, order):
    return await db_session.scalar(
        select(OrderRow).where(OrderRow.id == order["id"]).execution_options(populate_existing=True)
    )


async def status_of(db_session, order):
    return (await order_row(db_session, order)).status


async def test_picker_closes_an_order_whose_only_line_is_out_and_it_is_cancelled_with_reason(
    client, shop, store_id, db_session
):
    order, customer, _ = await marked_out(client, shop, store_id, db_session)
    picker_id = (await client.get("/api/auth/me")).json()["id"]
    response = await client.post(close_url(order))
    assert response.status_code == 200, response.text
    assert response.json() == {"order_status": "cancelled"}
    row = await order_row(db_session, order)
    assert (row.status, row.cancel_reason, row.cancelled_by) == ("cancelled", REASON_RU, picker_id)
    assert row.cancelled_at is not None
    event = await db_session.scalar(
        select(OrderEventRow).where(
            OrderEventRow.order_id == order["id"], OrderEventRow.to_status == "cancelled"
        )
    )
    assert (event.event, event.from_status, event.actor_id, event.note) == (
        "cancel",
        "picking",
        picker_id,
        REASON_RU,
    )
    job = await db_session.scalar(
        select(JobRow).where(
            JobRow.store_id == store_id,
            JobRow.kind == "order.notify",
            JobRow.payload["event_id"].astext == event.id,
        )
    )
    assert job is not None
    audit = await db_session.scalar(
        select(AuditLogRow).where(
            AuditLogRow.store_id == store_id,
            AuditLogRow.entity_id == order["id"],
            AuditLogRow.action == "picking.close_empty",
        )
    )
    assert audit.actor_id == picker_id
    assert audit.before == {"status": "picking"}
    assert audit.after == {
        "status": "cancelled",
        "number": order["number"],
        "actor_id": picker_id,
        "reason": REASON_RU,
    }
    as_cookies(client, customer)
    mine = (await client.get(f"/api/orders/{order['id']}")).json()
    assert mine["status"] == "cancelled"
    assert mine["timeline"][-1]["reason"] == REASON_RU


async def test_closing_an_empty_order_leaves_no_reserved_stock_and_on_hand_untouched(
    client, shop, store_id, db_session
):
    order, _, item_id = await claimed(client, shop, store_id, db_session)
    assert await stock(db_session, shop["olma"]) == (Decimal("10.000"), Decimal("2.000"))
    assert (await client.post(url(order, item_id, "out"), json=action())).status_code == 200
    assert (await client.post(close_url(order))).status_code == 200
    assert await stock(db_session, shop["olma"]) == (Decimal("10.000"), Decimal("0.000"))
    still_open = (
        await db_session.scalars(
            select(StockReservationRow).where(
                StockReservationRow.store_id == store_id,
                StockReservationRow.ref_id == order["id"],
                StockReservationRow.released_at.is_(None),
            )
        )
    ).all()
    assert still_open == []


async def test_reason_is_uzbek_for_a_customer_using_uzbek(client, shop, store_id, db_session):
    order, _, _ = await marked_out(client, shop, store_id, db_session)
    customer_id = (await order_row(db_session, order)).customer_id
    await db_session.execute(update(UserRow).where(UserRow.id == customer_id).values(locale="uz"))
    await db_session.flush()
    assert (await client.post(close_url(order))).status_code == 200
    assert (await order_row(db_session, order)).cancel_reason == REASON_UZ


async def test_reason_text_comes_from_the_setting(client, shop, store_id, db_session):
    order, _, _ = await marked_out(client, shop, store_id, db_session)
    client.cookies.clear()
    assert (await f007.login(client)).status_code == 200
    put = await client.put(
        "/api/admin/settings/picking.empty_cancel_reason_ru", json={"value": "Товар закончился."}
    )
    assert put.status_code == 200, put.text
    client.cookies.clear()
    assert (await f007.login(client, "pick1")).status_code == 200
    assert (await client.post(close_url(order))).status_code == 200
    assert (await order_row(db_session, order)).cancel_reason == "Товар закончился."


async def test_closing_twice_is_409_not_open(client, shop, store_id, db_session):
    order, _, _ = await marked_out(client, shop, store_id, db_session)
    assert (await client.post(close_url(order))).status_code == 200
    again = await client.post(close_url(order))
    assert (again.status_code, again.json()["code"]) == (409, "picking.not_open")
    assert again.json()["fields"] == {"status": "cancelled"}


async def test_close_is_refused_while_a_line_is_still_pending(client, shop, store_id, db_session):
    order, _, item_id = await claimed(client, shop, store_id, db_session)
    response = await client.post(close_url(order))
    assert (response.status_code, response.json()["code"]) == (409, "picking.lines_unresolved")
    assert response.json()["fields"] == {item_id: "pending"}
    assert await status_of(db_session, order) == "picking"
    assert await stock(db_session, shop["olma"]) == (Decimal("10.000"), Decimal("2.000"))


async def test_close_is_refused_with_not_empty_when_a_line_is_picked(
    client, shop, store_id, db_session
):
    order, _, item_id = await claimed(client, shop, store_id, db_session)
    picked = await client.post(url(order, item_id, "pick"), json=action(qty="2.000"))
    assert picked.status_code == 200, picked.text
    response = await client.post(close_url(order))
    assert (response.status_code, response.json()["code"]) == (409, "picking.not_empty")
    assert await status_of(db_session, order) == "picking"
    assert await stock(db_session, shop["olma"]) == (Decimal("8.000"), Decimal("0.000"))


async def test_close_is_refused_while_awaiting_the_customer(client, shop, store_id, db_session):
    order, _, item_id = await claimed(client, shop, store_id, db_session, "call_me")
    asked = await client.post(
        url(order, item_id, "substitute"), json=action(product_id=shop["anor"], qty="2.000")
    )
    assert asked.status_code == 200, asked.text
    assert await status_of(db_session, order) == "awaiting_customer"
    response = await client.post(close_url(order))
    assert (response.status_code, response.json()["code"]) == (409, "picking.awaiting_customer")
    assert await status_of(db_session, order) == "awaiting_customer"


async def test_another_picker_cannot_close_the_claimers_order(client, shop, store_id, db_session):
    order, _, _ = await marked_out(client, shop, store_id, db_session)
    await as_staff(client, db_session, store_id, "pick2", ["picker"])
    response = await client.post(close_url(order))
    assert (response.status_code, response.json()["code"]) == (403, "picking.not_claimer")
    assert await status_of(db_session, order) == "picking"


async def test_courier_and_customer_cannot_close_an_empty_order(client, shop, store_id, db_session):
    order, customer, _ = await marked_out(client, shop, store_id, db_session)
    as_cookies(client, customer)
    assert (await client.post(close_url(order))).status_code == 403
    await as_staff(client, db_session, store_id, "cour1", ["courier"])
    assert (await client.post(close_url(order))).status_code == 403
    assert await status_of(db_session, order) == "picking"


async def test_operator_may_close_another_pickers_empty_order(client, shop, store_id, db_session):
    order, _, _ = await marked_out(client, shop, store_id, db_session)
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    operator_id = (await client.get("/api/auth/me")).json()["id"]
    response = await client.post(close_url(order))
    assert response.status_code == 200, response.text
    assert response.json() == {"order_status": "cancelled"}
    row = await order_row(db_session, order)
    assert (row.status, row.cancelled_by) == ("cancelled", operator_id)
    audit = await db_session.scalar(
        select(AuditLogRow).where(
            AuditLogRow.store_id == store_id,
            AuditLogRow.entity_id == order["id"],
            AuditLogRow.action == "picking.close_empty",
        )
    )
    assert audit.actor_id == operator_id


async def test_close_with_a_bad_order_id_is_422_and_unknown_order_is_404(
    client, shop, store_id, db_session
):
    await marked_out(client, shop, store_id, db_session)
    assert (await client.post(f"{PICK}/orders/nope/close-empty")).status_code == 422
    missing = await client.post(f"{PICK}/orders/{uuid.uuid4()}/close-empty")
    assert (missing.status_code, missing.json()["code"]) == (404, "picking.order_not_found")
