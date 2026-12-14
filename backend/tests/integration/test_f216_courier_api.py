import pytest

from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f215_packing_api import packed_order, relogin

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

COURIER = "/api/staff/courier/deliveries"


async def assigned(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    await f007.add_user(db_session, store_id, "kur1", ["courier"])
    await relogin(client)
    couriers = (await client.get("/api/admin/couriers")).json()["items"]
    courier = next(c for c in couriers if c["name"] == "kur1")
    assert (courier["telegram_linked"], courier["active_deliveries"]) == (False, 0)
    detail = await client.post(
        f"{ADMIN}/{order['id']}/delivery", json={"courier_id": courier["id"]}
    )
    assert detail.status_code == 200, detail.text
    return order, detail.json()["delivery"]


async def test_courier_page_flow_picked_up_then_delivered_with_cash(
    client, shop, store_id, db_session
):
    order, delivery = await assigned(client, shop, store_id, db_session)
    assert (delivery["status"], delivery["order_status"]) == ("assigned", "packed")
    assert delivery["amount_to_collect"] == delivery["total"]
    assert set(delivery["address"]) == {"lat", "lng", "landmark", "street", "house", "phone"}
    await relogin(client, "kur1")
    mine = (await client.get(COURIER)).json()
    assert [d["id"] for d in mine["items"]] == [delivery["id"]]
    picked = await client.post(f"{COURIER}/{delivery['id']}/picked-up")
    assert picked.status_code == 200, picked.text
    assert picked.json()["order_status"] == "out_for_delivery"
    done = await client.post(f"{COURIER}/{delivery['id']}/delivered", json={"cash_collected": 5000})
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["cash_collected"]) == ("delivered", 5000)
    assert (await client.get(COURIER)).json()["cash_total"] == 5000
    await relogin(client)
    detail = (await client.get(f"{ADMIN}/{order['id']}")).json()
    assert detail["status"] == "delivered"
    assert detail["delivery"]["cash_expected"] == detail["total"]


async def test_problem_on_the_page_moves_order_to_delivery_failed(
    client, shop, store_id, db_session
):
    _, delivery = await assigned(client, shop, store_id, db_session)
    await relogin(client, "kur1")
    await client.post(f"{COURIER}/{delivery['id']}/picked-up")
    bad = await client.post(f"{COURIER}/{delivery['id']}/problem", json={"reason": "lost"})
    assert bad.status_code == 422
    failed = await client.post(
        f"{COURIER}/{delivery['id']}/problem", json={"reason": "refused", "note": "Said no"}
    )
    assert failed.status_code == 200, failed.text
    assert failed.json()["problem"] == {"reason": "refused", "note": "Said no"}
    assert failed.json()["order_status"] == "delivery_failed"


@pytest.mark.parametrize("cash", [-1, 2**53, "100", 1.5, True])
async def test_delivered_rejects_bad_cash_values(client, shop, store_id, db_session, cash):
    _, delivery = await assigned(client, shop, store_id, db_session)
    await relogin(client, "kur1")
    await client.post(f"{COURIER}/{delivery['id']}/picked-up")
    refused = await client.post(
        f"{COURIER}/{delivery['id']}/delivered", json={"cash_collected": cash}
    )
    assert refused.status_code == 422


async def test_other_courier_gets_404_and_picker_sees_nothing(client, shop, store_id, db_session):
    _, delivery = await assigned(client, shop, store_id, db_session)
    await as_staff(client, db_session, store_id, "kur2", ["courier"])
    refused = await client.post(f"{COURIER}/{delivery['id']}/picked-up")
    assert (refused.status_code, refused.json()["code"]) == (404, "delivery.not_found")
    await as_staff(client, db_session, store_id, "pick9", ["picker"])
    assert (await client.get(COURIER)).json()["items"] == []
    assert (await client.post(f"{COURIER}/{delivery['id']}/picked-up")).status_code == 403
    assert (await client.get("/api/admin/couriers")).status_code == 403


async def test_assign_validates_courier_id_and_order_state(client, shop, store_id, db_session):
    order, _ = await assigned(client, shop, store_id, db_session)
    bad = await client.post(f"{ADMIN}/{order['id']}/delivery", json={"courier_id": "x"})
    assert bad.status_code == 422
    missing = await client.post(
        f"{ADMIN}/{order['id']}/delivery",
        json={"courier_id": "00000000-0000-7000-8000-000000000000"},
    )
    assert (missing.status_code, missing.json()["code"]) == (422, "delivery.courier_invalid")
