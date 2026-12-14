import pytest
from sqlalchemy import select

from app.core.jobs.registry import ORDER_NOTIFY
from app.infra.db.models import JobRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f215_packing_api import packed_order, relogin
from tests.integration.test_f216_courier_api import assigned

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

COURIER = "/api/staff/courier/deliveries"
SETTING = "/api/admin/settings/delivery.self_delivery_enabled"


def take_url(order):
    return f"/api/staff/courier/orders/{order['id']}/take"


async def notify_count(db_session, store_id, order):
    rows = await db_session.scalars(
        select(JobRow.payload).where(JobRow.store_id == store_id, JobRow.kind == ORDER_NOTIFY)
    )
    return len([p for p in rows if p["order_id"] == order["id"]])


async def admin_detail(client, order, back_to):
    await relogin(client)
    detail = (await client.get(f"{ADMIN}/{order['id']}")).json()
    await relogin(client, back_to)
    return detail


async def test_picker_packs_takes_and_delivers_the_order_with_cash(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    before = await notify_count(db_session, store_id, order)
    taken = await client.post(take_url(order))
    assert taken.status_code == 200, taken.text
    delivery = taken.json()
    assert (delivery["status"], delivery["order_status"]) == ("picked_up", "out_for_delivery")
    assert delivery["courier"]["name"] == "pick1"
    assert delivery["amount_to_collect"] == delivery["total"] > 0
    assert await notify_count(db_session, store_id, order) == before + 1
    mine = (await client.get(COURIER)).json()
    assert [d["id"] for d in mine["items"]] == [delivery["id"]]
    assert mine["on_shift"] is False
    assert (await client.get(f"{COURIER}/{delivery['id']}")).status_code == 200
    done = await client.post(f"{COURIER}/{delivery['id']}/delivered", json={})
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["order_status"]) == ("delivered", "delivered")
    assert done.json()["cash_collected"] == delivery["total"]
    assert (await client.get(COURIER)).json()["cash_total"] == delivery["total"]
    detail = await admin_detail(client, order, "pick1")
    assert (detail["status"], detail["payment_status"]) == ("delivered", "paid")
    assert detail["amount_paid"] == detail["total"]


async def test_taking_twice_is_idempotent_and_notifies_the_customer_once(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    before = await notify_count(db_session, store_id, order)
    first = (await client.post(take_url(order))).json()
    again = await client.post(take_url(order))
    assert again.status_code == 200, again.text
    assert again.json()["id"] == first["id"]
    assert await notify_count(db_session, store_id, order) == before + 1


async def test_picker_reports_a_problem_on_the_delivery_they_took_and_can_take_it_again(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    delivery = (await client.post(take_url(order))).json()
    failed = await client.post(f"{COURIER}/{delivery['id']}/problem", json={"reason": "no_answer"})
    assert failed.status_code == 200, failed.text
    assert failed.json()["order_status"] == "delivery_failed"
    retry = await client.post(take_url(order))
    assert retry.status_code == 200, retry.text
    assert retry.json()["id"] != delivery["id"]
    assert retry.json()["order_status"] == "out_for_delivery"


async def test_owner_takes_and_delivers_a_packed_order(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    await relogin(client)
    taken = await client.post(take_url(order))
    assert taken.status_code == 200, taken.text
    delivery = taken.json()
    assert (delivery["status"], delivery["order_status"]) == ("picked_up", "out_for_delivery")
    assert delivery["id"] in [d["id"] for d in (await client.get(COURIER)).json()["items"]]
    done = await client.post(
        f"{COURIER}/{delivery['id']}/delivered", json={"cash_collected": delivery["total"]}
    )
    assert done.status_code == 200, done.text
    detail = (await client.get(f"{ADMIN}/{order['id']}")).json()
    assert (detail["status"], detail["payment_status"]) == ("delivered", "paid")


async def test_picker_cannot_see_or_act_on_another_couriers_delivery(
    client, shop, store_id, db_session
):
    _, delivery = await assigned(client, shop, store_id, db_session)
    await relogin(client, "kur1")
    assert (await client.post(f"{COURIER}/{delivery['id']}/picked-up")).status_code == 200
    await relogin(client, "pick1")
    assert (await client.get(COURIER)).json()["items"] == []
    seen = await client.get(f"{COURIER}/{delivery['id']}")
    assert (seen.status_code, seen.json()["code"]) == (404, "delivery.not_found")
    done = await client.post(f"{COURIER}/{delivery['id']}/delivered", json={})
    assert (done.status_code, done.json()["code"]) == (404, "delivery.not_found")
    problem = await client.post(f"{COURIER}/{delivery['id']}/problem", json={"reason": "refused"})
    assert (problem.status_code, problem.json()["code"]) == (404, "delivery.not_found")
    assert (await client.post(f"{COURIER}/{delivery['id']}/picked-up")).status_code == 403
    assert (
        await client.post("/api/staff/courier/shift", json={"on_shift": True})
    ).status_code == 403


async def test_picker_cannot_dispatch_an_order_through_the_order_events_api(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    refused = await client.post(f"{ADMIN}/{order['id']}/events", json={"event": "dispatch"})
    assert refused.status_code == 403
    detail = await admin_detail(client, order, "pick1")
    assert detail["status"] == "packed"


async def test_taking_an_order_already_picked_up_by_someone_else_is_refused(
    client, shop, store_id, db_session
):
    order, delivery = await assigned(client, shop, store_id, db_session)
    await relogin(client, "kur1")
    assert (await client.post(f"{COURIER}/{delivery['id']}/picked-up")).status_code == 200
    await relogin(client, "pick1")
    refused = await client.post(take_url(order))
    assert (refused.status_code, refused.json()["code"]) == (409, "delivery.already_picked_up")


async def test_taking_reassigns_an_assigned_delivery_away_from_the_previous_courier(
    client, shop, store_id, db_session
):
    order, delivery = await assigned(client, shop, store_id, db_session)
    await relogin(client, "pick1")
    taken = await client.post(take_url(order))
    assert taken.status_code == 200, taken.text
    assert taken.json()["id"] != delivery["id"]
    assert taken.json()["courier"]["name"] == "pick1"
    await relogin(client, "kur1")
    old = {d["id"]: d["status"] for d in (await client.get(COURIER)).json()["items"]}
    assert old.get(delivery["id"]) in (None, "reassigned")
    refused = await client.post(f"{COURIER}/{delivery['id']}/picked-up")
    assert refused.status_code in (404, 409)
    detail = await admin_detail(client, order, "kur1")
    assert detail["delivery"]["id"] == taken.json()["id"]
    assert detail["status"] == "out_for_delivery"


async def test_take_is_refused_with_409_when_the_setting_is_off(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    await relogin(client)
    assert (await client.put(SETTING, json={"value": False})).status_code == 200
    await relogin(client, "pick1")
    refused = await client.post(take_url(order))
    assert (refused.status_code, refused.json()["code"]) == (
        409,
        "delivery.self_delivery_disabled",
    )
    assert (await admin_detail(client, order, "pick1"))["status"] == "packed"


async def test_cashier_cannot_take_an_order(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    await as_staff(client, db_session, store_id, "cash1", ["cashier"])
    assert (await client.post(take_url(order))).status_code == 403
    assert (await client.get(COURIER)).status_code == 403


@pytest.mark.parametrize("order_id", ["x", "00000000-0000-7000-8000-000000000000"])
async def test_take_rejects_bad_or_unknown_order_ids(client, shop, store_id, db_session, order_id):
    await as_staff(client, db_session, store_id, "pick7", ["picker"])
    refused = await client.post(f"/api/staff/courier/orders/{order_id}/take")
    assert refused.status_code in (404, 422)
