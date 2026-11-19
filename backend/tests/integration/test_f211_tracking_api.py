from datetime import UTC, datetime

from sqlalchemy import select

from app.core.ids import new_id
from app.infra.db.models import NotificationRow, OrderEventRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f209_orders_api import body, ready
from tests.integration.test_f210_admin_orders_api import ADMIN, event

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop


async def placed_as_customer(client, shop):
    address = await ready(client, shop, "2")
    response = await client.post("/api/orders", json=body(address))
    assert response.status_code == 201, response.text
    return response.json(), dict(client.cookies)


def as_cookies(client, cookies):
    client.cookies.clear()
    client.cookies.update(cookies)


async def as_admin(client):
    client.cookies.clear()
    assert (await f007.login(client)).status_code == 200


async def test_order_timeline_lists_status_changes_without_actors_or_notes(client, shop):
    order, customer = await placed_as_customer(client, shop)
    response = await client.get(f"/api/orders/{order['id']}")
    assert response.status_code == 200, response.text
    first = response.json()
    assert [s["status"] for s in first["timeline"]] == ["confirmed"]
    assert set(first["timeline"][0]) == {"status", "at", "reason"}
    assert first["timeline"][0]["reason"] is None
    await as_admin(client)
    assert (await event(client, order["id"], "start_picking")).status_code == 200
    as_cookies(client, customer)
    second = (await client.get(f"/api/orders/{order['id']}")).json()
    assert [s["status"] for s in second["timeline"]] == ["confirmed", "picking"]
    assert second["status"] == "picking"
    assert second["version"] != first["version"]
    assert "actor" not in str(second["timeline"])


async def test_cancelled_entry_carries_the_cancel_reason_only(client, shop):
    order, customer = await placed_as_customer(client, shop)
    await as_admin(client)
    await event(client, order["id"], "start_picking")
    done = await event(client, order["id"], "cancel", "Out of apples today")
    assert done.status_code == 200, done.text
    as_cookies(client, customer)
    timeline = (await client.get(f"/api/orders/{order['id']}")).json()["timeline"]
    assert [(s["status"], s["reason"]) for s in timeline] == [
        ("confirmed", None),
        ("picking", None),
        ("cancelled", "Out of apples today"),
    ]


async def test_override_appears_in_timeline_without_the_admin_reason(client, shop):
    order, customer = await placed_as_customer(client, shop)
    await as_admin(client)
    url = f"{ADMIN}/{order['id']}/override"
    response = await client.post(url, json={"to_status": "packed", "reason": "Packed offline"})
    assert response.status_code == 200, response.text
    as_cookies(client, customer)
    timeline = (await client.get(f"/api/orders/{order['id']}")).json()["timeline"]
    assert [(s["status"], s["reason"]) for s in timeline] == [
        ("confirmed", None),
        ("packed", None),
    ]


async def test_light_status_reports_changed_only_when_version_moves(client, shop):
    order, customer = await placed_as_customer(client, shop)
    url = f"/api/orders/{order['id']}/status"
    fresh = await client.get(url)
    assert fresh.status_code == 200, fresh.text
    assert fresh.headers["cache-control"] == "no-store"
    snapshot = fresh.json()
    assert snapshot["status"] == "confirmed"
    assert snapshot["changed"] is True
    full = (await client.get(f"/api/orders/{order['id']}")).json()
    assert full["version"] == snapshot["version"]
    same = (await client.get(url, params={"since_version": snapshot["version"]})).json()
    assert same == {"status": "confirmed", "version": snapshot["version"], "changed": False}
    await as_admin(client)
    await event(client, order["id"], "start_picking")
    as_cookies(client, customer)
    moved = (await client.get(url, params={"since_version": snapshot["version"]})).json()
    assert moved["status"] == "picking"
    assert moved["changed"] is True
    assert moved["version"] != snapshot["version"]


async def test_another_customers_order_is_404_on_detail_and_status(client, shop):
    order, _ = await placed_as_customer(client, shop)
    client.cookies.clear()
    assert (await register(client, phone="+998901234568", full_name="Zara")).status_code == 201
    assert (await client.get(f"/api/orders/{order['id']}")).status_code == 404
    assert (await client.get(f"/api/orders/{order['id']}/status")).status_code == 404
    assert (await client.get(f"/api/orders/{new_id()}/status")).status_code == 404
    assert (await client.get("/api/orders/not-a-uuid/status")).status_code == 422


async def test_admin_detail_shows_notification_status_per_event(client, shop, store_id, db_session):
    order, _ = await placed_as_customer(client, shop)
    await as_admin(client)
    await event(client, order["id"], "start_picking")
    events = {
        e.to_status: e.id
        for e in await db_session.scalars(
            select(OrderEventRow).where(OrderEventRow.order_id == order["id"])
        )
    }
    sent_at = datetime(2026, 11, 19, 9, 0, tzinfo=UTC)
    db_session.add_all(
        [
            NotificationRow(
                id=new_id(),
                store_id=store_id,
                order_event_id=events["confirmed"],
                user_id=None,
                channel="telegram",
                template_key="notify.confirmed_uz",
                text="Buyurtmangiz",
                status="sent",
                error=None,
                created_at=sent_at,
                sent_at=sent_at,
            ),
            NotificationRow(
                id=new_id(),
                store_id=store_id,
                order_event_id=events["picking"],
                user_id=None,
                channel="telegram",
                template_key="notify.picking_uz",
                text=None,
                status="skipped",
                error="no_telegram",
                created_at=sent_at,
                sent_at=None,
            ),
        ]
    )
    await db_session.flush()
    detail = (await client.get(f"{ADMIN}/{order['id']}")).json()
    by_status = {e["to"]: e["notification"] for e in detail["events"]}
    assert by_status["confirmed"] == {
        "status": "sent",
        "reason": None,
        "sent_at": "2026-11-19T09:00:00Z",
    }
    assert by_status["picking"] == {"status": "skipped", "reason": "no_telegram", "sent_at": None}
