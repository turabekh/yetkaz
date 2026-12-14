from datetime import timedelta

from sqlalchemy import select

from app.core.jobs.registry import COURIER_CARD
from app.infra.db.models import AuditLogRow, JobRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f215_packing_api import packed_order, relogin
from tests.integration.test_f216_courier_api import assigned
from tests.integration.test_self_delivery_api import notify_count

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

COURIER = "/api/staff/courier/deliveries"
PUBLIC = "/api/public/delivery"
BASE = "https://shop.example/app"
DRIVER = {"name": "  Sam   Taxi ", "phone": "90 123-45-67"}


def outside_url(order):
    return f"{ADMIN}/{order['id']}/delivery/outside"


async def set_setting(client, key, value):
    done = await client.put(f"/api/admin/settings/{key}", json={"value": value})
    assert done.status_code == 200, done.text


async def outside(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    await relogin(client)
    await set_setting(client, "telegram.webapp_url", BASE)
    detail = await client.post(outside_url(order), json=DRIVER)
    assert detail.status_code == 200, detail.text
    return order, detail.json()


def token_of(delivery):
    assert delivery["link_url"].startswith(f"{BASE}/d/")
    return delivery["link_url"].rsplit("/", 1)[1]


async def test_assigning_an_outside_courier_sends_the_order_out_and_notifies_once(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    before = await notify_count(db_session, store_id, order)
    await relogin(client)
    detail = await client.post(outside_url(order), json=DRIVER)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    delivery = body["delivery"]
    assert body["status"] == "out_for_delivery"
    assert (delivery["provider"], delivery["status"]) == ("outside", "picked_up")
    assert delivery["courier"] is None
    assert (delivery["courier_name"], delivery["courier_phone"]) == ("Sam Taxi", "+998901234567")
    assert await notify_count(db_session, store_id, order) == before + 1
    again = await client.post(outside_url(order), json=DRIVER)
    assert again.status_code == 200, again.text
    assert again.json()["delivery"]["id"] == delivery["id"]
    assert await notify_count(db_session, store_id, order) == before + 1
    cards = await db_session.scalars(
        select(JobRow.payload).where(JobRow.store_id == store_id, JobRow.kind == COURIER_CARD)
    )
    assert [p for p in cards if p["delivery_id"] == delivery["id"]] == []


async def test_outside_courier_name_and_phone_are_validated(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    await relogin(client)
    refused = await client.post(outside_url(order), json={"name": " S ", "phone": "12"})
    assert (refused.status_code, refused.json()["code"]) == (422, "delivery.outside_invalid")
    assert refused.json()["fields"] == {"name": "length", "phone": "invalid"}
    assert (await client.get(f"{ADMIN}/{order['id']}")).json()["status"] == "packed"


async def test_picker_cannot_assign_an_outside_courier(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    assert (await client.post(outside_url(order), json=DRIVER)).status_code == 403


async def test_operator_marks_an_outside_delivery_delivered_and_cash_is_recorded(
    client, shop, store_id, db_session
):
    order, detail = await outside(client, shop, store_id, db_session)
    delivery = detail["delivery"]
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    done = await client.post(f"{COURIER}/{delivery['id']}/delivered", json={})
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["order_status"]) == ("delivered", "delivered")
    assert done.json()["cash_collected"] == detail["total"] > 0
    after = (await client.get(f"{ADMIN}/{order['id']}")).json()
    assert (after["payment_status"], after["amount_paid"]) == ("paid", detail["total"])


async def test_operator_reports_a_problem_on_an_outside_delivery(
    client, shop, store_id, db_session
):
    _, detail = await outside(client, shop, store_id, db_session)
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    failed = await client.post(
        f"{COURIER}/{detail['delivery']['id']}/problem", json={"reason": "no_answer"}
    )
    assert failed.status_code == 200, failed.text
    assert failed.json()["order_status"] == "delivery_failed"


async def test_reassigning_from_an_assigned_store_courier_to_an_outside_courier(
    client, shop, store_id, db_session
):
    order, first = await assigned(client, shop, store_id, db_session)
    await set_setting(client, "telegram.webapp_url", BASE)
    old_token = token_of((await client.get(f"{ADMIN}/{order['id']}")).json()["delivery"])
    assert (await client.get(f"{PUBLIC}/{old_token}")).status_code == 200
    detail = await client.post(outside_url(order), json=DRIVER)
    assert detail.status_code == 200, detail.text
    delivery = detail.json()["delivery"]
    assert delivery["id"] != first["id"]
    assert (delivery["provider"], detail.json()["status"]) == ("outside", "out_for_delivery")
    client.cookies.clear()
    gone = await client.get(f"{PUBLIC}/{old_token}")
    assert (gone.status_code, gone.json()["code"]) == (404, "delivery.link_invalid")
    assert (await client.get(f"{PUBLIC}/{token_of(delivery)}")).status_code == 200


async def test_link_shows_the_card_and_delivering_through_it_closes_the_order_with_cash(
    client, shop, store_id, db_session
):
    order, detail = await outside(client, shop, store_id, db_session)
    token = token_of(detail["delivery"])
    client.cookies.clear()
    shown = await client.get(f"{PUBLIC}/{token}")
    assert shown.status_code == 200, shown.text
    assert shown.headers["cache-control"] == "no-store"
    card = shown.json()
    assert (card["status"], card["provider"], card["can_act"]) == ("picked_up", "outside", True)
    assert card["order_number"] == detail["number"]
    assert card["courier_name"] == "Sam Taxi"
    assert card["amount_to_collect"] == detail["total"]
    assert card["bag_count"] == 2
    assert card["address"] is not None
    refused = await client.post(f"{PUBLIC}/{token}/picked-up")
    assert (refused.status_code, refused.json()["code"]) == (409, "delivery.illegal_state")
    done = await client.post(f"{PUBLIC}/{token}/delivered", json={})
    assert done.status_code == 200, done.text
    closed = done.json()
    assert (closed["status"], closed["can_act"]) == ("delivered", False)
    assert (closed["customer_phone"], closed["address"]) == (None, None)
    again = await client.post(f"{PUBLIC}/{token}/delivered", json={})
    assert (again.status_code, again.json()["code"]) == (409, "delivery.illegal_state")
    problem = await client.post(f"{PUBLIC}/{token}/problem", json={"reason": "refused"})
    assert (problem.status_code, problem.json()["code"]) == (409, "delivery.illegal_state")
    assert (await client.get(f"{PUBLIC}/{token}")).json()["can_act"] is False
    await relogin(client)
    after = (await client.get(f"{ADMIN}/{order['id']}")).json()
    assert (after["status"], after["payment_status"]) == ("delivered", "paid")
    assert after["amount_paid"] == detail["total"]
    marks = await db_session.scalars(
        select(AuditLogRow.after).where(
            AuditLogRow.store_id == store_id,
            AuditLogRow.action == "delivery.link_delivered",
            AuditLogRow.entity_id == detail["delivery"]["id"],
        )
    )
    assert [m["via"] for m in marks] == ["link"]


async def test_expired_link_is_404(client, shop, store_id, db_session, clock):
    _, detail = await outside(client, shop, store_id, db_session)
    token = token_of(detail["delivery"])
    client.cookies.clear()
    clock.advance(timedelta(hours=47))
    assert (await client.get(f"{PUBLIC}/{token}")).status_code == 200
    clock.advance(timedelta(hours=2))
    gone = await client.get(f"{PUBLIC}/{token}")
    assert (gone.status_code, gone.json()["code"]) == (404, "delivery.link_invalid")
    done = await client.post(f"{PUBLIC}/{token}/delivered", json={})
    assert (done.status_code, done.json()["code"]) == (404, "delivery.link_invalid")


async def test_unknown_link_token_is_404(client, store_id):
    gone = await client.get(f"{PUBLIC}/nope")
    assert (gone.status_code, gone.json()["code"]) == (404, "delivery.link_invalid")


async def test_link_setting_off_hides_the_link_url_and_kills_the_token(
    client, shop, store_id, db_session
):
    order, detail = await outside(client, shop, store_id, db_session)
    token = token_of(detail["delivery"])
    await set_setting(client, "delivery.link_enabled", False)
    assert (await client.get(f"{ADMIN}/{order['id']}")).json()["delivery"]["link_url"] is None
    client.cookies.clear()
    gone = await client.get(f"{PUBLIC}/{token}")
    assert (gone.status_code, gone.json()["code"]) == (404, "delivery.link_invalid")


async def test_store_courier_picks_up_and_reports_a_problem_through_the_link(
    client, shop, store_id, db_session
):
    order, _ = await assigned(client, shop, store_id, db_session)
    await set_setting(client, "telegram.webapp_url", BASE)
    delivery = (await client.get(f"{ADMIN}/{order['id']}")).json()["delivery"]
    token = token_of(delivery)
    client.cookies.clear()
    card = (await client.get(f"{PUBLIC}/{token}")).json()
    assert (card["status"], card["provider"], card["courier_name"]) == ("assigned", "own", "kur1")
    early = await client.post(f"{PUBLIC}/{token}/delivered", json={})
    assert (early.status_code, early.json()["code"]) == (409, "delivery.illegal_state")
    picked = await client.post(f"{PUBLIC}/{token}/picked-up")
    assert picked.status_code == 200, picked.text
    assert picked.json()["status"] == "picked_up"
    failed = await client.post(f"{PUBLIC}/{token}/problem", json={"reason": "no_answer"})
    assert failed.status_code == 200, failed.text
    assert (failed.json()["status"], failed.json()["can_act"]) == ("failed", False)
    await relogin(client)
    assert (await client.get(f"{ADMIN}/{order['id']}")).json()["status"] == "delivery_failed"


async def test_link_requests_are_throttled_per_ip(client, store_id):
    codes = [(await client.get(f"{PUBLIC}/nope")).status_code for _ in range(61)]
    assert codes[:60] == [404] * 60
    assert codes[60] == 429
