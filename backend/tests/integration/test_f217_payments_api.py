from sqlalchemy import text

from app.core.timezone import STORE_TIME_ZONE
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff, placed
from tests.integration.test_f215_packing_api import relogin
from tests.integration.test_f216_courier_api import COURIER, assigned

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

AWAITING = "/api/admin/payments/awaiting-transfers"


async def transfer_order(client, shop, db_session):
    order = await placed(client, shop)
    await db_session.execute(
        text("UPDATE orders SET payment_method = 'transfer' WHERE id = :i"), {"i": order["id"]}
    )
    await relogin(client)
    return order


async def test_operator_marks_transfer_received_and_awaiting_list_and_detail_follow(
    client, shop, store_id, db_session
):
    order = await transfer_order(client, shop, db_session)
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    listed = (await client.get(AWAITING)).json()["items"]
    row = next(i for i in listed if i["order_id"] == order["id"])
    assert set(row) == {
        "order_id",
        "number",
        "placed_at",
        "status",
        "total",
        "amount_paid",
        "amount_due",
        "customer",
        "age_seconds",
    }
    assert set(row["customer"]) == {"id", "name", "phone"}
    assert row["amount_due"] == row["total"]
    body = {"amount": row["amount_due"]}
    marked = await client.post(f"{ADMIN}/{order['id']}/payments/transfer", json=body)
    assert marked.status_code == 201, marked.text
    assert (marked.json()["amount"], marked.json()["status"]) == (row["total"], "received")
    again = await client.post(f"{ADMIN}/{order['id']}/payments/transfer", json=body)
    assert (again.status_code, again.json()["code"]) == (409, "payment.already_paid")
    assert order["id"] not in [i["order_id"] for i in (await client.get(AWAITING)).json()["items"]]
    detail = (await client.get(f"{ADMIN}/{order['id']}")).json()
    assert detail["payment_status"] == "paid"
    assert (detail["amount_paid"], detail["amount_due"], detail["overpaid"]) == (
        row["total"],
        0,
        0,
    )
    assert [p["id"] for p in detail["payments"]] == [marked.json()["id"]]
    voided = await client.post(
        f"/api/admin/payments/{marked.json()['id']}/void", json={"reason": "Wrong order"}
    )
    assert voided.status_code == 200, voided.text
    assert (await client.get(f"{ADMIN}/{order['id']}")).json()["payment_status"] == "unpaid"


async def test_payment_inputs_are_validated_at_the_edge(client, shop, store_id, db_session):
    order = await transfer_order(client, shop, db_session)
    url = f"{ADMIN}/{order['id']}/payments/transfer"
    for payload in (
        {},
        {"amount": 0},
        {"amount": 2**53},
        {"amount": "5"},
        {"amount": 1.5},
        {"x": 1},
    ):
        assert (await client.post(url, json=payload)).status_code == 422
    mismatch = await client.post(url, json={"amount": 1})
    assert (mismatch.status_code, mismatch.json()["code"]) == (409, "payment.amount_mismatch")
    assert (await client.post(f"{ADMIN}/not-a-uuid/payments/transfer", json={})).status_code == 422
    assert (
        await client.post("/api/admin/payments/x/void", json={"reason": "Wrong"})
    ).status_code == 422
    assert (await client.get("/api/admin/cash/report?day=2026-13-01")).status_code == 422
    bad = await client.post(
        "/api/admin/cash/handovers", json={"courier_id": "x", "day": "2026-01-01", "received": 1}
    )
    assert bad.status_code == 422
    short_note = await client.post(
        "/api/admin/cash/handovers",
        json={"courier_id": str(order["id"]), "day": "2026-01-01", "received": 1, "note": "ok"},
    )
    assert short_note.status_code == 422


async def test_picker_and_courier_get_403_on_payment_endpoints(client, shop, store_id, db_session):
    order = await transfer_order(client, shop, db_session)
    for username, roles in (("pick7", ["picker"]), ("kur7", ["courier"])):
        await as_staff(client, db_session, store_id, username, roles)
        assert (await client.get(AWAITING)).status_code == 403
        assert (
            await client.post(f"{ADMIN}/{order['id']}/payments/transfer", json={"amount": 1})
        ).status_code == 403
        assert (await client.get("/api/admin/cash/report?day=2026-01-01")).status_code == 403


async def test_cash_report_and_handover_through_the_api(client, shop, store_id, db_session, clock):
    _, delivery = await assigned(client, shop, store_id, db_session)
    await relogin(client, "kur1")
    await client.post(f"{COURIER}/{delivery['id']}/picked-up")
    await client.post(f"{COURIER}/{delivery['id']}/delivered", json={"cash_collected": 5000})
    await relogin(client)
    day = clock.now().astimezone(STORE_TIME_ZONE).date().isoformat()
    report = (await client.get(f"/api/admin/cash/report?day={day}")).json()
    line = next(i for i in report["items"] if i["courier"]["name"] == "kur1")
    assert (line["collected"], line["deliveries"], line["handover"]) == (5000, 1, None)
    assert line["difference"] == 5000 - line["expected"]
    confirmed = await client.post(
        "/api/admin/cash/handovers",
        json={
            "courier_id": line["courier"]["id"],
            "day": day,
            "received": 4000,
            "note": "Short by 1000",
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    handover = confirmed.json()["handover"]
    assert (handover["received"], handover["difference"], handover["note"]) == (
        4000,
        -1000,
        "Short by 1000",
    )
    report = (await client.get(f"/api/admin/cash/report?day={day}")).json()
    assert report["totals"]["handed_in"] >= 1
