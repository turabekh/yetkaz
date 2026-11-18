from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select

from app.core.accounts.entities import Role
from app.core.timezone import STORE_TIME_ZONE
from app.infra.db.models import AuditLogRow, JobRow, OrderEventRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import INSIDE, shop
from tests.integration.test_f209_orders_api import body, level, ready

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

ADMIN = "/api/admin/orders"


async def placed(client, shop, qty="2"):
    address = await ready(client, shop, qty)
    response = await client.post("/api/orders", json=body(address))
    assert response.status_code == 201, response.text
    client.cookies.clear()
    return response.json()


async def as_staff(client, db_session, store_id, username, roles):
    await f007.add_user(db_session, store_id, username, roles)
    client.cookies.clear()
    assert (await f007.login(client, username)).status_code == 200


async def event(client, order_id, name, reason=None):
    payload = {"event": name} if reason is None else {"event": name, "reason": reason}
    return await client.post(f"{ADMIN}/{order_id}/events", json=payload)


async def test_list_shows_order_rows_with_customer_counts_and_filters(client, shop, store_id):
    order = await placed(client, shop)
    await f007.login(client)
    response = await client.get(ADMIN)
    assert response.status_code == 200, response.text
    page = response.json()
    row = page["items"][0]
    assert row["id"] == order["id"]
    assert row["number"] == order["number"]
    assert row["customer"]["name"] == "Sam"
    assert row["customer"]["phone"] == "+998901234567"
    assert row["item_count"] == 1
    assert row["total"] == order["total"]
    assert row["source"] == "catalog"
    assert page["counts_by_status"]["confirmed"] == 1
    assert page["counts_by_status"]["cancelled"] == 0
    assert page["next_cursor"] is None
    for query, hits in [
        ({"status": "confirmed"}, 1),
        ({"status": ["picking", "packed"]}, 0),
        ({"q": str(order["number"])}, 1),
        ({"q": "901234"}, 1),
        ({"q": "sa"}, 1),
        ({"q": "Ali"}, 0),
        ({"q": "%"}, 0),
        ({"payment_method": "transfer"}, 0),
        ({"source": "catalog"}, 1),
        ({"from": "2000-01-01", "to": "2000-01-02"}, 0),
    ]:
        found = (await client.get(ADMIN, params=query)).json()["items"]
        assert len(found) == hits, query


async def test_order_placed_at_2030_utc_is_found_by_the_next_tashkent_day_not_the_utc_day(
    client, shop, store_id, clock
):
    clock.at = datetime(2026, 1, 1, 20, 30, tzinfo=UTC)
    order = await placed(client, shop)
    await f007.login(client)
    assert datetime.fromisoformat(order["placed_at"]).astimezone(STORE_TIME_ZONE).day == 2
    tashkent = {"from": "2026-01-02", "to": "2026-01-02"}
    utc_day = {"from": "2026-01-01", "to": "2026-01-01"}
    hits = (await client.get(ADMIN, params=tashkent)).json()["items"]
    assert [h["id"] for h in hits] == [order["id"]]
    assert (await client.get(ADMIN, params=utc_day)).json()["items"] == []


async def test_phone_search_ignores_dashes_brackets_and_spaces(client, shop, store_id):
    order = await placed(client, shop)
    await f007.login(client)
    for q in ("90-123-45-67", "(90) 123 45 67", "+998 90 123.45.67"):
        hits = (await client.get(ADMIN, params={"q": q})).json()["items"]
        assert [h["id"] for h in hits] == [order["id"]], q


async def test_list_cursor_pages_newest_first(client, shop, store_id):
    first = await placed(client, shop, "1")
    await f007.login(client)
    other = await client.post(
        "/api/auth/customer/register",
        json={"phone": "+998 90 765 43 21", "password": "ali-pass12", "full_name": "Ali"},
    )
    assert other.status_code == 201, other.text
    address = (
        await client.post(
            "/api/me/addresses",
            json=INSIDE,
        )
    ).json()
    await client.put(f"/api/cart/items/{shop['anor']}", json={"qty": "1"})
    second = (await client.post("/api/orders", json=body(address))).json()
    client.cookies.clear()
    await f007.login(client)
    page = (await client.get(ADMIN, params={"limit": 1})).json()
    assert [i["id"] for i in page["items"]] == [second["id"]]
    assert page["next_cursor"] == second["id"]
    rest = (await client.get(ADMIN, params={"limit": 1, "cursor": page["next_cursor"]})).json()
    assert [i["id"] for i in rest["items"]] == [first["id"]]
    assert rest["next_cursor"] is None
    assert (await client.get(ADMIN, params={"cursor": "nope"})).status_code == 422


async def test_detail_has_items_address_timeline_and_allowed_events(client, shop, store_id):
    order = await placed(client, shop)
    await f007.login(client)
    detail = (await client.get(f"{ADMIN}/{order['id']}")).json()
    assert detail["address"]["lat"] == "40.790000"
    assert detail["delivery_zone_name"] == "Markaz"
    assert detail["items"][0]["requested_qty"] == "2.000"
    assert detail["allowed_events"] == ["start_picking", "cancel"]
    assert [(e["from"], e["to"], e["event"]) for e in detail["events"]] == [
        (None, "confirmed", "place")
    ]
    assert detail["events"][0]["actor"]["name"] == "Sam"
    assert (await client.get(f"{ADMIN}/not-a-uuid")).status_code == 422


async def test_placement_and_every_transition_queue_one_notify_and_write_audit(
    client, shop, store_id, db_session
):
    order = await placed(client, shop)
    await f007.login(client)
    for name in ("start_picking", "pack", "dispatch", "deliver"):
        response = await event(client, order["id"], name)
        assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["status"] == "delivered"
    assert detail["allowed_events"] == []
    assert [e["event"] for e in detail["events"]] == [
        "deliver",
        "dispatch",
        "pack",
        "start_picking",
        "place",
    ]
    assert detail["events"][0]["actor"]["roles"] == ["owner"]
    jobs = (
        await db_session.scalars(
            select(JobRow).where(JobRow.kind == "order.notify", JobRow.store_id == store_id)
        )
    ).all()
    assert len(jobs) == 5
    event_ids = set(await db_session.scalars(select(OrderEventRow.id)))
    assert {j.payload["event_id"] for j in jobs} == event_ids
    audits = (
        await db_session.scalars(
            select(AuditLogRow).where(AuditLogRow.action == "order.transition")
        )
    ).all()
    assert len(audits) == 4


async def test_illegal_transition_is_409_with_from_and_event(client, shop, store_id):
    order = await placed(client, shop)
    await f007.login(client)
    response = await event(client, order["id"], "deliver")
    assert response.status_code == 409
    assert response.json()["code"] == "order.illegal_transition"
    assert response.json()["fields"] == {"from": "confirmed", "event": "deliver"}
    assert (await event(client, order["id"], "teleport")).status_code == 422


async def test_cancel_after_picking_needs_a_reason_and_releases_reservations(
    client, shop, store_id, db_session
):
    order = await placed(client, shop)
    assert (await level(db_session, shop["olma"])).reserved == Decimal("2.000")
    await f007.login(client)
    await event(client, order["id"], "start_picking")
    missing = await event(client, order["id"], "cancel")
    assert missing.status_code == 422
    assert missing.json()["code"] == "order.reason_required"
    done = await event(client, order["id"], "cancel", "Customer phoned to cancel")
    assert done.status_code == 200, done.text
    detail = done.json()
    assert detail["status"] == "cancelled"
    assert detail["events"][0]["note"] == "Customer phoned to cancel"
    assert (await level(db_session, shop["olma"])).reserved == Decimal("0.000")


async def test_override_needs_reason_writes_event_and_audit_and_cannot_revive_cancelled(
    client, shop, store_id, db_session
):
    order = await placed(client, shop)
    await f007.login(client)
    url = f"{ADMIN}/{order['id']}/override"
    short = await client.post(url, json={"to_status": "packed", "reason": "abc"})
    assert short.status_code == 422
    assert short.json()["code"] == "order.reason_required"
    same = await client.post(url, json={"to_status": "confirmed", "reason": "no change at all"})
    assert same.status_code == 409
    response = await client.post(url, json={"to_status": "packed", "reason": "Packed offline"})
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["status"] == "packed"
    top = detail["events"][0]
    assert (top["from"], top["to"], top["event"], top["note"]) == (
        "confirmed",
        "packed",
        "override",
        "Packed offline",
    )
    audit = await db_session.scalar(
        select(AuditLogRow).where(AuditLogRow.action == "order.override")
    )
    assert audit.after == {"from": "confirmed", "to": "packed", "reason": "Packed offline"}
    assert (await level(db_session, shop["olma"])).reserved == Decimal("2.000")
    cancelled = await client.post(url, json={"to_status": "cancelled", "reason": "Shop closed"})
    assert cancelled.status_code == 200
    assert (await level(db_session, shop["olma"])).reserved == Decimal("0.000")
    revived = await client.post(
        url, json={"to_status": "packed", "reason": "Customer changed mind"}
    )
    assert revived.status_code == 409
    assert revived.json()["code"] == "order.illegal_transition"
    assert revived.json()["fields"] == {"from": "cancelled", "event": "override"}
    assert (await level(db_session, shop["olma"])).reserved == Decimal("0.000")
    assert (await client.get(f"{ADMIN}/{order['id']}")).json()["status"] == "cancelled"


async def test_operator_may_use_the_orders_api_but_picker_and_customer_may_not(
    client, shop, store_id, db_session
):
    order = await placed(client, shop)
    await as_staff(client, db_session, store_id, "sam_op", [Role.OPERATOR])
    assert (await client.get(ADMIN)).status_code == 200
    assert (await event(client, order["id"], "start_picking")).status_code == 200
    await as_staff(client, db_session, store_id, "ali_pick", [Role.PICKER])
    assert (await client.get(ADMIN)).status_code == 403
    assert (await event(client, order["id"], "pack")).status_code == 403
    client.cookies.clear()
    await client.post(
        "/api/auth/customer/login",
        json={"phone": "+998901234567", "password": "sam-pass1"},
    )
    assert (await client.get(ADMIN)).status_code in (401, 403)
