import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.fulfilment.errors import PickingBagCountInvalid
from app.infra.db.models import AuditLogRow, JobRow, OrderEventRow, OrderRow
from app.infra.db.repos.picking import SqlPickingRepo
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f211_tracking_api import placed_as_customer
from tests.integration.test_f214_substitutions_api import claimed, sub, url

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

PICK = "/api/staff/picking"


def action():
    return {"client_action_id": str(uuid.uuid4())}


async def picked(client, order, item_id):
    response = await client.post(url(order, item_id, "pick"), json={**action(), "qty": "2.000"})
    assert response.status_code == 200, response.text


async def claimed_order(client, shop, store_id, db_session, name="pick1"):
    order, customer = await placed_as_customer(client, shop)
    await as_staff(client, db_session, store_id, name, ["picker"])
    view = (await client.post(f"{PICK}/orders/{order['id']}/claim")).json()
    return order, customer, view["lines"][0]["id"]


def pack_url(order):
    return f"{PICK}/orders/{order['id']}/pack"


async def test_pack_is_refused_while_a_line_is_pending_and_names_the_line(
    client, shop, store_id, db_session
):
    order, _, item_id = await claimed_order(client, shop, store_id, db_session)
    refused = await client.post(pack_url(order), json={"bag_count": 1})
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "picking.lines_unresolved"
    assert refused.json()["fields"] == {item_id: "pending"}
    view = (await client.get(f"{PICK}/orders/{order['id']}")).json()
    assert view["status"] == "picking"


async def test_pack_is_refused_while_the_order_awaits_the_customer(
    client, shop, store_id, db_session
):
    order, _, item_id = await claimed(client, shop, store_id, db_session, "call_me")
    asked = await client.post(url(order, item_id, "substitute"), json=sub(shop["anor"]))
    assert asked.status_code == 200, asked.text
    refused = await client.post(pack_url(order), json={"bag_count": 1})
    assert refused.status_code == 409
    assert refused.json()["code"] == "picking.awaiting_customer"


@pytest.mark.parametrize("bags", [0, 21, -1, 2**53 - 1])
async def test_bag_count_outside_1_to_20_is_refused(client, shop, store_id, db_session, bags):
    order, _, item_id = await claimed_order(client, shop, store_id, db_session)
    await picked(client, order, item_id)
    refused = await client.post(pack_url(order), json={"bag_count": bags})
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "picking.bag_count_invalid"


@pytest.mark.parametrize(
    "payload", [{"bag_count": "2"}, {"bag_count": True}, {}, {"bag_count": 2**53}]
)
async def test_bag_count_must_be_a_json_integer(client, shop, store_id, db_session, payload):
    order, _, item_id = await claimed_order(client, shop, store_id, db_session)
    await picked(client, order, item_id)
    assert (await client.post(pack_url(order), json=payload)).status_code == 422


async def test_a_picker_who_did_not_claim_the_order_cannot_pack_it(
    client, shop, store_id, db_session
):
    order, _, item_id = await claimed_order(client, shop, store_id, db_session)
    await picked(client, order, item_id)
    await as_staff(client, db_session, store_id, "pick2", ["picker"])
    refused = await client.post(pack_url(order), json={"bag_count": 1})
    assert refused.status_code == 403
    assert refused.json()["code"] == "picking.not_claimer"


async def test_packing_records_bags_moves_to_packed_writes_event_and_queues_notify(
    client, shop, store_id, db_session
):
    order, _, item_id = await claimed_order(client, shop, store_id, db_session)
    await picked(client, order, item_id)
    packed = await client.post(pack_url(order), json={"bag_count": 3})
    assert packed.status_code == 200, packed.text
    slip = packed.json()
    assert (slip["status"], slip["bag_count"], slip["packer_name"]) == ("packed", 3, "pick1")
    assert slip["packed_at"] is not None
    assert slip["amount_to_collect"] == slip["total"]
    assert slip["changes"] == []
    line = slip["lines"][0]
    assert (line["final_qty"], line["status"], line["substitute_for_name"]) == (
        "2.000",
        "picked",
        None,
    )
    assert set(slip["customer"]) == {"first_name", "phone"}
    assert set(slip["address"]) == {"landmark", "street", "house", "phone"}
    event = await db_session.scalar(
        select(OrderEventRow).where(
            OrderEventRow.order_id == order["id"], OrderEventRow.to_status == "packed"
        )
    )
    assert (event.event, event.from_status) == ("pack", "picking")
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
            AuditLogRow.entity_id == order["id"], AuditLogRow.action == "picking.pack"
        )
    )
    assert audit is None
    again = await client.get(f"{PICK}/orders/{order['id']}/slip")
    assert again.status_code == 200
    assert again.json() == slip
    twice = await client.post(pack_url(order), json={"bag_count": 3})
    assert twice.status_code == 409


async def test_operator_packing_is_audited_and_admin_detail_shows_the_packing_section(
    client, shop, store_id, db_session
):
    order, _, item_id = await claimed_order(client, shop, store_id, db_session)
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    await picked(client, order, item_id)
    packed = await client.post(pack_url(order), json={"bag_count": 1})
    assert packed.status_code == 200, packed.text
    assert packed.json()["changes"] == []
    audit = await db_session.scalar(
        select(AuditLogRow).where(
            AuditLogRow.entity_id == order["id"], AuditLogRow.action == "picking.pack"
        )
    )
    assert audit.after["bag_count"] == 1
    detail = (await client.get(f"{ADMIN}/{order['id']}")).json()
    assert detail["packing"] == packed.json()


async def test_slip_is_404_before_picking_and_admin_detail_has_no_packing_section(
    client, shop, store_id, db_session
):
    order, _ = await placed_as_customer(client, shop)
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    assert (await client.get(f"{PICK}/orders/{order['id']}/slip")).status_code == 404
    assert (await client.get(f"{ADMIN}/{order['id']}")).json()["packing"] is None
    assert (await client.get(f"{PICK}/orders/not-a-uuid/slip")).status_code == 422


async def test_bag_count_range_is_a_db_constraint(client, shop, store_id, db_session):
    order, _ = await placed_as_customer(client, shop)
    repo = SqlPickingRepo(db_session)
    with pytest.raises(PickingBagCountInvalid):
        await repo.set_packing(store_id, order["id"], 21, datetime.now(UTC), None)


async def test_pack_is_refused_when_every_line_is_out(client, shop, store_id, db_session):
    order, _, item_id = await claimed_order(client, shop, store_id, db_session)
    assert (await client.post(url(order, item_id, "out"), json=action())).status_code == 200
    refused = await client.post(pack_url(order), json={"bag_count": 1})
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "picking.nothing_to_pack"
    view = (await client.get(f"{PICK}/orders/{order['id']}")).json()
    assert view["status"] == "picking"


async def packed_order(client, shop, store_id, db_session):
    order, _, item_id = await claimed_order(client, shop, store_id, db_session)
    await picked(client, order, item_id)
    assert (await client.post(pack_url(order), json={"bag_count": 2})).status_code == 200
    return order


async def relogin(client, username=None):
    client.cookies.clear()
    response = await (f007.login(client, username) if username else f007.login(client))
    assert response.status_code == 200


async def test_a_second_picker_gets_404_for_another_pickers_slip(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    await as_staff(client, db_session, store_id, "pick2", ["picker"])
    refused = await client.get(f"{PICK}/orders/{order['id']}/slip")
    assert refused.status_code == 404
    assert refused.json()["code"] == "picking.order_not_found"


async def test_the_packing_picker_gets_404_for_the_slip_after_delivery_but_operator_sees_it(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    await relogin(client)
    moved = await client.post(
        f"{ADMIN}/{order['id']}/override",
        json={"to_status": "delivered", "reason": "Handed over at the counter"},
    )
    assert moved.status_code == 200, moved.text
    await relogin(client, "pick1")
    assert (await client.get(f"{PICK}/orders/{order['id']}/slip")).status_code == 404
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    seen = await client.get(f"{PICK}/orders/{order['id']}/slip")
    assert seen.status_code == 200, seen.text
    assert (seen.json()["status"], seen.json()["bag_count"]) == ("delivered", 2)


async def test_event_responses_carry_the_packing_section(client, shop, store_id, db_session):
    order = await packed_order(client, shop, store_id, db_session)
    await relogin(client)
    response = await client.post(
        f"{ADMIN}/{order['id']}/override",
        json={"to_status": "out_for_delivery", "reason": "Courier took it already"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["packing"]["bag_count"] == 2
    assert response.json()["packing"]["status"] == "out_for_delivery"


async def test_override_from_packed_back_to_picking_clears_the_packing_record(
    client, shop, store_id, db_session
):
    order = await packed_order(client, shop, store_id, db_session)
    await relogin(client)
    response = await client.post(
        f"{ADMIN}/{order['id']}/override",
        json={"to_status": "picking", "reason": "Customer added a note, repack"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["packing"] is None
    row = await db_session.get(OrderRow, order["id"])
    await db_session.refresh(row)
    assert (row.bag_count, row.packed_at, row.packed_by) == (None, None, None)


async def test_a_request_left_open_when_the_order_returns_to_picking_blocks_pack(
    client, shop, store_id, db_session
):
    order, _, item_id = await claimed(client, shop, store_id, db_session, "call_me")
    asked = await client.post(url(order, item_id, "substitute"), json=sub(shop["anor"]))
    assert asked.status_code == 200, asked.text
    await relogin(client)
    back = await client.post(
        f"{ADMIN}/{order['id']}/override",
        json={"to_status": "picking", "reason": "Customer phoned, keep picking"},
    )
    assert back.status_code == 200, back.text
    await relogin(client, "pick1")
    refused = await client.post(pack_url(order), json={"bag_count": 1})
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "picking.lines_unresolved"
    assert refused.json()["fields"] == {item_id: "pending"}
