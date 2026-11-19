import uuid

from sqlalchemy import select

from app.infra.db.models import AuditLogRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f211_tracking_api import as_cookies, placed_as_customer

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

PICK = "/api/staff/picking"


async def over_limit(client, shop, store_id, db_session):
    order, customer = await placed_as_customer(client, shop)
    await as_staff(client, db_session, store_id, "pick1", ["picker"])
    claimed = (await client.post(f"{PICK}/orders/{order['id']}/claim")).json()
    item_id = claimed["lines"][0]["id"]
    line = await client.post(
        f"{PICK}/orders/{order['id']}/items/{item_id}/pick",
        json={"client_action_id": str(uuid.uuid4()), "qty": "2.500"},
    )
    assert line.status_code == 200, line.text
    request = line.json()["request"]
    assert line.json()["weight_approval"] == "pending"
    assert (request["proposed_qty"], request["proposed_line_total"]) == ("2.500", 30000)
    return order, customer, request["id"]


def answer_url(order, request_id):
    return f"/api/orders/{order['id']}/approvals/{request_id}"


async def test_customer_approves_overweight_and_sees_new_totals(client, shop, store_id, db_session):
    order, customer, request_id = await over_limit(client, shop, store_id, db_session)
    as_cookies(client, customer)
    awaiting = (await client.get(f"/api/orders/{order['id']}")).json()
    assert awaiting["status"] == "awaiting_customer"
    assert awaiting["items"][0]["request"]["id"] == request_id
    response = await client.post(answer_url(order, request_id), json={"decision": "approve"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "picking"
    assert (body["subtotal"], body["original_subtotal"]) == (30000, 24000)
    assert body["total"] == 30000 + body["delivery_fee"]
    item = body["items"][0]
    assert (item["status"], item["picked_qty"], item["line_total"]) == ("picked", "2.500", 30000)
    assert (item["weight_approval"], item["request"]) == ("approved", None)


async def test_customer_rejects_overweight_and_line_returns_to_picker(
    client, shop, store_id, db_session
):
    order, customer, request_id = await over_limit(client, shop, store_id, db_session)
    as_cookies(client, customer)
    response = await client.post(answer_url(order, request_id), json={"decision": "reject"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["subtotal"]) == ("picking", 24000)
    item = body["items"][0]
    assert (item["status"], item["picked_qty"], item["weight_approval"]) == (
        "pending",
        None,
        "rejected",
    )


async def test_answer_is_404_for_another_customer_409_when_not_pending_and_422_on_bad_decision(
    client, shop, store_id, db_session
):
    order, customer, request_id = await over_limit(client, shop, store_id, db_session)
    client.cookies.clear()
    assert (await register(client, phone="+998 90 765 43 21")).status_code == 201
    other = await client.post(answer_url(order, request_id), json={"decision": "approve"})
    assert other.status_code == 404, other.text
    assert other.json()["code"] == "approval.not_found"
    as_cookies(client, customer)
    unknown = await client.post(answer_url(order, uuid.uuid4()), json={"decision": "approve"})
    assert unknown.status_code == 404
    bad = await client.post(answer_url(order, request_id), json={"decision": "maybe"})
    assert bad.status_code == 422
    assert (await client.post(f"/api/orders/{order['id']}/approvals/x", json={})).status_code == 422
    ok = await client.post(answer_url(order, request_id), json={"decision": "approve"})
    assert ok.status_code == 200
    again = await client.post(answer_url(order, request_id), json={"decision": "reject"})
    assert again.status_code == 409
    assert again.json()["code"] == "approval.not_pending"


async def test_staff_cannot_use_the_customer_approval_route(client, shop, store_id, db_session):
    order, _customer, request_id = await over_limit(client, shop, store_id, db_session)
    for name, roles in [("oper1", ["operator"]), ("pick2", ["picker"])]:
        await as_staff(client, db_session, store_id, name, roles)
        response = await client.post(answer_url(order, request_id), json={"decision": "approve"})
        assert response.status_code == 403, (name, response.text)


async def test_operator_answers_on_behalf_with_audit_and_picker_is_403(
    client, shop, store_id, db_session
):
    order, _customer, request_id = await over_limit(client, shop, store_id, db_session)
    url = f"{ADMIN}/{order['id']}/approvals/{request_id}"
    refused = await client.post(url, json={"decision": "approve"})
    assert refused.status_code == 403
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    response = await client.post(url, json={"decision": "approve", "note": "phoned Sam"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["subtotal"], body["original_subtotal"]) == (
        "picking",
        30000,
        24000,
    )
    assert body["items"][0]["weight_approval"] == "approved"
    audit = await db_session.scalar(
        select(AuditLogRow).where(AuditLogRow.action == "order.weight_answer")
    )
    assert audit.after["on_behalf"] is True
    assert audit.after["note"] == "phoned Sam"
    assert (await client.post(url, json={"decision": "approve", "x": 1})).status_code == 422


async def test_pick_list_exposes_overweight_pct_and_queue_badges_awaiting_orders(
    client, shop, store_id, db_session
):
    order, _customer, _request_id = await over_limit(client, shop, store_id, db_session)
    view = (await client.get(f"{PICK}/orders/{order['id']}")).json()
    assert (view["status"], view["overweight_pct"]) == ("awaiting_customer", 10)
    queue = {row["id"]: row for row in (await client.get(f"{PICK}/queue")).json()["items"]}
    assert queue[order["id"]]["status"] == "awaiting_customer"


async def test_status_version_changes_when_the_customer_answers_a_weight_request(
    client, shop, store_id, db_session
):
    order, customer, request_id = await over_limit(client, shop, store_id, db_session)
    as_cookies(client, customer)
    url = f"/api/orders/{order['id']}/status"
    version = (await client.get(url)).json()["version"]
    assert (await client.get(url, params={"since_version": version})).json()["changed"] is False
    await client.post(answer_url(order, request_id), json={"decision": "reject"})
    assert (await client.get(url, params={"since_version": version})).json()["changed"] is True
