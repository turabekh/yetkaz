from sqlalchemy import select

from app.core.settings.registry import REGISTRY
from app.infra.db.models import AuditLogRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f215_packing_api import claimed_order, packed_order, relogin
from tests.integration.test_outside_courier_link_api import BASE, DRIVER, set_setting
from tests.integration.test_self_delivery_api import admin_detail, notify_count

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

PICK = "/api/staff/picking"
SETTING = "delivery.picker_can_assign"
DISABLED = (409, "delivery.picker_assign_disabled")


def send_url(order, how):
    return f"{PICK}/orders/{order['id']}/send/{how}"


def state_url(order):
    return f"{PICK}/orders/{order['id']}/delivery"


async def courier_id(client, db_session, store_id, name="kur1"):
    await f007.add_user(db_session, store_id, name, ["courier"])
    listed = await client.get(f"{PICK}/couriers")
    assert listed.status_code == 200, listed.text
    return next(c["id"] for c in listed.json()["items"] if c["name"] == name)


async def turn_off(client, back_to="pick1"):
    await relogin(client)
    await set_setting(client, SETTING, False)
    await relogin(client, back_to)


def test_picker_can_assign_setting_is_registered_on_by_default_with_english_text():
    definition = REGISTRY[SETTING]
    assert (definition.group, definition.default) == ("delivery", True)
    assert definition.label
    assert definition.description


async def test_picker_sends_a_packed_order_to_a_store_courier_like_an_admin_assign(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    courier = await courier_id(client, db_session, store_id)
    sent = await client.post(send_url(order, "courier"), json={"courier_id": courier})
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert set(body) == {"order_status", "delivery"}
    assert set(body["delivery"]) == {
        "provider",
        "status",
        "courier_id",
        "courier_name",
        "courier_phone",
        "link_url",
    }
    assert body["order_status"] == "packed"
    delivery = body["delivery"]
    assert (delivery["provider"], delivery["status"]) == ("own", "assigned")
    assert (delivery["courier_id"], delivery["courier_name"]) == (courier, "kur1")
    assert delivery["courier_phone"] is None
    detail = await admin_detail(client, order, "pick1")
    assert detail["status"] == "packed"
    shown = detail["delivery"]
    assert (shown["provider"], shown["status"], shown["courier"]["id"]) == (
        "own",
        "assigned",
        courier,
    )
    assert shown["link_url"] == delivery["link_url"]
    await relogin(client, "kur1")
    mine = (await client.get("/api/staff/courier/deliveries")).json()["items"]
    assert [d["order_id"] for d in mine] == [order["id"]]


async def test_picker_send_is_audited_under_the_pickers_own_user(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    courier = await courier_id(client, db_session, store_id)
    sent = await client.post(send_url(order, "courier"), json={"courier_id": courier})
    assert sent.status_code == 200, sent.text
    me = (await client.get("/api/auth/me")).json()
    rows = await db_session.scalars(
        select(AuditLogRow).where(
            AuditLogRow.store_id == store_id, AuditLogRow.action == "delivery.assign"
        )
    )
    mine = [r for r in rows if r.after["order_id"] == order["id"]]
    assert [(r.after["courier_id"], r.after["rule"]) for r in mine] == [(courier, "manual")]
    assert [str(r.actor_id) for r in mine] == [me["id"]]


async def test_picker_sends_a_packed_order_to_an_outside_courier_and_it_goes_out(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    await relogin(client)
    await set_setting(client, "telegram.webapp_url", BASE)
    await relogin(client, "pick1")
    before = await notify_count(db_session, store_id, order)
    sent = await client.post(send_url(order, "outside"), json=DRIVER)
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["order_status"] == "out_for_delivery"
    delivery = body["delivery"]
    assert (delivery["provider"], delivery["status"]) == ("outside", "picked_up")
    assert (delivery["courier_id"], delivery["courier_name"], delivery["courier_phone"]) == (
        None,
        "Sam Taxi",
        "+998901234567",
    )
    assert delivery["link_url"].startswith(f"{BASE}/d/")
    assert await notify_count(db_session, store_id, order) == before + 1
    again = await client.post(send_url(order, "outside"), json=DRIVER)
    assert again.status_code == 200, again.text
    assert again.json() == body
    assert await notify_count(db_session, store_id, order) == before + 1
    detail = await admin_detail(client, order, "pick1")
    assert detail["status"] == "out_for_delivery"
    assert detail["delivery"]["link_url"] == delivery["link_url"]


async def test_outside_name_and_phone_are_validated_like_the_admin_route(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    refused = await client.post(send_url(order, "outside"), json={"name": " S ", "phone": "12"})
    assert (refused.status_code, refused.json()["code"]) == (422, "delivery.outside_invalid")
    assert refused.json()["fields"] == {"name": "length", "phone": "invalid"}
    assert (await client.get(state_url(order))).json() == {
        "order_status": "packed",
        "delivery": None,
    }


async def test_setting_off_refuses_the_picker_with_the_new_code_and_writes_nothing(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    courier = await courier_id(client, db_session, store_id)
    await turn_off(client)
    for response in (
        await client.post(send_url(order, "courier"), json={"courier_id": courier}),
        await client.post(send_url(order, "outside"), json=DRIVER),
        await client.get(f"{PICK}/couriers"),
    ):
        assert (response.status_code, response.json()["code"]) == DISABLED
    assert (await client.get(state_url(order))).json() == {
        "order_status": "packed",
        "delivery": None,
    }
    detail = await admin_detail(client, order, "pick1")
    assert (detail["status"], detail["delivery"]) == ("packed", None)


async def test_setting_off_still_lets_an_operator_send_from_the_packing_routes(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    courier = await courier_id(client, db_session, store_id)
    await turn_off(client)
    await as_staff(client, db_session, store_id, "op1", ["operator"])
    assert (await client.get(f"{PICK}/couriers")).status_code == 200
    sent = await client.post(send_url(order, "courier"), json={"courier_id": courier})
    assert sent.status_code == 200, sent.text
    assert sent.json()["delivery"]["status"] == "assigned"
    out = await client.post(send_url(order, "outside"), json=DRIVER)
    assert out.status_code == 200, out.text
    assert out.json()["order_status"] == "out_for_delivery"


async def test_owner_sends_from_the_packing_routes_with_the_setting_off(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    await turn_off(client)
    await relogin(client)
    sent = await client.post(send_url(order, "outside"), json=DRIVER)
    assert sent.status_code == 200, sent.text
    assert sent.json()["order_status"] == "out_for_delivery"


async def test_couriers_list_for_a_picker_has_the_admin_item_shape(
    client, shop, store_id, db_session
):
    await as_staff(client, db_session, store_id, "pick7", ["picker"])
    await courier_id(client, db_session, store_id)
    listed = (await client.get(f"{PICK}/couriers")).json()
    await relogin(client)
    assert listed == (await client.get("/api/admin/couriers")).json()
    assert set(listed["items"][0]) == {
        "id",
        "name",
        "telegram_linked",
        "active_deliveries",
        "on_shift",
    }


async def test_get_delivery_returns_the_same_object_after_a_send(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    courier = await courier_id(client, db_session, store_id)
    sent = (await client.post(send_url(order, "courier"), json={"courier_id": courier})).json()
    shown = await client.get(state_url(order))
    assert shown.status_code == 200, shown.text
    assert shown.json() == sent
    await turn_off(client)
    assert (await client.get(state_url(order))).json() == sent


async def test_an_order_that_is_not_packed_is_refused_with_order_not_ready(
    client, shop, store_id, db_session
):
    order, _, _ = await claimed_order(client, shop, store_id, db_session)
    courier = await courier_id(client, db_session, store_id)
    for response in (
        await client.post(send_url(order, "courier"), json={"courier_id": courier}),
        await client.post(send_url(order, "outside"), json=DRIVER),
    ):
        assert (response.status_code, response.json()["code"]) == (409, "delivery.order_not_ready")
    assert (await client.get(state_url(order))).json()["delivery"] is None


async def test_unknown_courier_or_order_and_bad_bodies_are_refused(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    unknown = "00000000-0000-7000-8000-000000000000"
    refused = await client.post(send_url(order, "courier"), json={"courier_id": unknown})
    assert (refused.status_code, refused.json()["code"]) == (422, "delivery.courier_invalid")
    assert (
        await client.post(send_url(order, "courier"), json={"courier_id": "x"})
    ).status_code == 422
    missing = await client.post(send_url({"id": unknown}, "outside"), json=DRIVER)
    assert (missing.status_code, missing.json()["code"]) == (404, "order.not_found")
    assert (await client.get(state_url({"id": unknown}))).status_code == 404


async def test_cashier_and_courier_cannot_use_the_packing_send_routes(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    for username, roles in (("cash1", ["cashier"]), ("kur9", ["courier"])):
        await as_staff(client, db_session, store_id, username, roles)
        assert (await client.get(f"{PICK}/couriers")).status_code == 403
        assert (await client.get(state_url(order))).status_code == 403
        assert (await client.post(send_url(order, "outside"), json=DRIVER)).status_code == 403


async def test_picker_still_cannot_use_the_admin_delivery_routes(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    courier = await courier_id(client, db_session, store_id)
    assert (await client.get("/api/admin/couriers")).status_code == 403
    assigned = await client.post(f"{ADMIN}/{order['id']}/delivery", json={"courier_id": courier})
    assert assigned.status_code == 403
    assert (
        await client.post(f"{ADMIN}/{order['id']}/delivery/outside", json=DRIVER)
    ).status_code == 403
    dispatched = await client.post(f"{ADMIN}/{order['id']}/events", json={"event": "dispatch"})
    assert dispatched.status_code == 403
