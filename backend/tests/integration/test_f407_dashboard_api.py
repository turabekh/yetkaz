from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.accounts.entities import Role
from app.core.ids import new_id
from app.infra.db.models import (
    DeliveryRow,
    OrderRow,
    PosShiftRow,
    SaleReturnRow,
    SaleRow,
    UserRow,
)
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f107_receiving_api import add_product
from tests.integration.test_f110_stock_overview_api import adjust

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

DASH = "/api/admin/dashboard"
NOW = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
TODAY_START = datetime(2025, 12, 31, 19, 0, tzinfo=UTC)


@pytest.fixture
async def owner(client, store_id, db_session):
    assert (await login(client)).status_code == 200
    return (
        await db_session.execute(
            select(UserRow.id).where(UserRow.store_id == store_id, UserRow.username == "zara")
        )
    ).scalar_one()


def order_row(store, customer, number, placed_at, status="confirmed", source="catalog", total=0):
    return OrderRow(
        id=new_id(),
        store_id=store,
        number=number,
        customer_id=customer,
        status=status,
        source=source,
        substitution_policy="best_match",
        payment_method="cash",
        payment_status="unpaid",
        address={},
        subtotal=total,
        delivery_fee=0,
        total=total,
        client_id=new_id(),
        placed_at=placed_at,
    )


@pytest.fixture
async def seeded(client, store_id, owner, db_session):
    rows = [
        order_row(store_id, owner, 1, TODAY_START + timedelta(minutes=1), source="voice"),
        order_row(store_id, owner, 2, TODAY_START - timedelta(seconds=1), source="voice"),
        order_row(store_id, owner, 3, NOW - timedelta(hours=3), "delivered", total=40000),
        order_row(store_id, owner, 4, NOW - timedelta(hours=2), "packed", total=7000),
        order_row(store_id, owner, 5, NOW - timedelta(days=3), "delivered", "voice", 11000),
        order_row(store_id, owner, 6, NOW - timedelta(days=9), "delivered", total=99000),
    ]
    rows[2].picking_started_at = NOW - timedelta(hours=3)
    rows[2].packed_at = NOW - timedelta(hours=3) + timedelta(seconds=600)
    rows[3].picking_started_at = NOW - timedelta(hours=2)
    rows[3].packed_at = NOW - timedelta(hours=2) + timedelta(seconds=301)
    rows[4].picking_started_at = NOW - timedelta(days=3)
    rows[4].packed_at = NOW - timedelta(days=3) + timedelta(seconds=900)
    for row in rows:
        db_session.add(row)
    await db_session.flush()
    db_session.add_all(
        [
            DeliveryRow(
                store_id=store_id,
                order_id=rows[2].id,
                provider="own",
                courier_id=owner,
                status="delivered",
                assigned_at=NOW - timedelta(hours=2),
                picked_up_at=NOW - timedelta(hours=2),
                delivered_at=NOW - timedelta(hours=2) + timedelta(seconds=1500),
            ),
            DeliveryRow(
                store_id=store_id,
                order_id=rows[4].id,
                provider="yandex",
                booking="api",
                status="delivered",
                assigned_at=NOW - timedelta(days=3),
                picked_up_at=NOW - timedelta(days=3),
                delivered_at=NOW - timedelta(days=3) + timedelta(seconds=2001),
            ),
            DeliveryRow(
                store_id=store_id,
                order_id=rows[3].id,
                provider="own",
                courier_id=owner,
                status="picked_up",
                assigned_at=NOW - timedelta(hours=1),
                picked_up_at=NOW - timedelta(hours=1),
            ),
        ]
    )
    sales = [
        ("completed", NOW - timedelta(hours=1), 20000),
        ("voided", NOW - timedelta(hours=1), 50000),
        ("completed", NOW - timedelta(days=2), 8000),
        ("completed", NOW - timedelta(days=10), 70000),
    ]
    sale_ids = []
    for number, (status, at, total) in enumerate(sales, start=1):
        sale_id = new_id()
        sale_ids.append(sale_id)
        db_session.add(
            SaleRow(
                id=sale_id,
                store_id=store_id,
                number=number,
                client_id=new_id(),
                status=status,
                payment_method="cash",
                total=total,
                cashier_id=owner,
                completed_at=at,
            )
        )
    shift_id = new_id()
    db_session.add(
        PosShiftRow(id=shift_id, store_id=store_id, cashier_id=owner, opened_at=NOW, opening_cash=0)
    )
    await db_session.flush()
    db_session.add(
        SaleReturnRow(
            store_id=store_id,
            number=1,
            sale_id=sale_ids[0],
            shift_id=shift_id,
            cashier_id=owner,
            client_id=new_id(),
            refund_method="cash",
            total=3000,
            reason="damaged",
            created_at=NOW - timedelta(minutes=30),
        )
    )
    product = await add_product(db_session, store_id, "Anor")
    await adjust(client, product, "-1")
    await db_session.flush()
    return rows


async def orders_list(client, **query):
    response = await client.get("/api/admin/orders", params={"limit": 100, **query})
    assert response.status_code == 200
    return response.json()["items"]


@pytest.mark.parametrize("range_", ["today", "7d"])
async def test_every_order_figure_equals_the_linked_orders_list(client, seeded, range_):
    d = (await client.get(DASH, params={"range": range_})).json()
    span = {"from": d["from"], "to": d["to"]}
    assert d["orders"] == len(await orders_list(client, **span))
    voice = await orders_list(client, **span, source="voice")
    assert d["voice_orders"] == len(voice)
    delivered = await orders_list(client, **span, status="delivered")
    assert d["revenue_online"] == sum(o["total"] for o in delivered)


async def test_today_figures_cover_orders_revenue_pick_delivery_voice_share_and_stock(
    client, seeded
):
    d = (await client.get(DASH, params={"range": "today"})).json()
    assert (d["range"], d["from"], d["to"]) == ("today", "2026-01-01", "2026-01-01")
    assert (d["orders"], d["voice_orders"], d["voice_share"]) == (3, 1, 33)
    assert d["revenue_online"] == 40000
    assert d["revenue_instore"] == 20000 - 3000
    assert d["revenue_total"] == 57000
    assert (d["pick_count"], d["avg_pick_seconds"]) == (2, 451)
    assert (d["delivery_count"], d["avg_delivery_seconds"]) == (1, 1500)
    assert d["stock_negative"] >= 1


async def test_seven_days_includes_earlier_days_but_not_older_rows(client, seeded):
    d = (await client.get(DASH, params={"range": "7d"})).json()
    assert (d["from"], d["to"]) == ("2025-12-26", "2026-01-01")
    assert (d["orders"], d["voice_orders"], d["voice_share"]) == (5, 3, 60)
    assert d["revenue_online"] == 51000
    assert d["revenue_instore"] == 25000
    assert (d["pick_count"], d["avg_pick_seconds"]) == (3, 600)
    assert (d["delivery_count"], d["avg_delivery_seconds"]) == (2, 1751)


async def test_stock_figures_equal_the_stock_overview_summary(client, seeded):
    d = (await client.get(DASH)).json()
    summary = (await client.get("/api/admin/stock")).json()["summary"]
    assert (d["stock_low"], d["stock_out"], d["stock_negative"]) == (
        summary["low"],
        summary["out"],
        summary["negative"],
    )


@pytest.mark.parametrize("metric", ["pick_time", "delivery_time"])
async def test_duration_drill_down_rows_average_to_the_dashboard_figure(client, seeded, metric):
    d = (await client.get(DASH, params={"range": "7d"})).json()
    drill = (await client.get(f"{DASH}/items", params={"metric": metric, "range": "7d"})).json()
    key = "pick" if metric == "pick_time" else "delivery"
    seconds = [row["seconds"] for row in drill["items"]]
    assert len(seconds) == drill["count"] == d[f"{key}_count"]
    assert sum(seconds) == drill["total_seconds"]
    assert drill["avg_seconds"] == d[f"avg_{key}_seconds"]
    assert (2 * sum(seconds) + len(seconds)) // (2 * len(seconds)) == drill["avg_seconds"]
    ends = [row["end"] for row in drill["items"]]
    assert ends == sorted(ends, reverse=True)


async def test_delivery_drill_down_names_the_provider(client, seeded):
    drill = (
        await client.get(f"{DASH}/items", params={"metric": "delivery_time", "range": "7d"})
    ).json()
    assert sorted(row["provider"] for row in drill["items"]) == ["own", "yandex"]


async def test_instore_drill_down_sums_to_instore_revenue_and_skips_voided_sales(client, seeded):
    d = (await client.get(DASH, params={"range": "today"})).json()
    drill = (
        await client.get(f"{DASH}/items", params={"metric": "instore_sales", "range": "today"})
    ).json()
    assert sum(row["amount"] for row in drill["items"]) == d["revenue_instore"]
    assert drill["revenue_instore"] == d["revenue_instore"]
    assert sorted((row["kind"], row["amount"]) for row in drill["items"]) == [
        ("return", -3000),
        ("sale", 20000),
    ]
    assert all(row["cashier"] == "zara" for row in drill["items"])


async def test_empty_store_gives_null_averages_and_share(client, owner):
    d = (await client.get(DASH)).json()
    assert d["orders"] == 0
    assert d["voice_share"] is None
    assert d["avg_pick_seconds"] is None
    assert d["avg_delivery_seconds"] is None


async def test_unknown_range_or_metric_is_422(client, owner):
    assert (await client.get(DASH, params={"range": "30d"})).status_code == 422
    assert (await client.get(f"{DASH}/items", params={"metric": "x"})).status_code == 422


@pytest.mark.parametrize("role", [Role.PICKER, Role.CASHIER, Role.OPERATOR])
async def test_non_admin_roles_get_403(client, store_id, db_session, role):
    await add_user(db_session, store_id, "sam", [role])
    assert (await login(client, "sam")).status_code == 200
    assert (await client.get(DASH)).status_code == 403
    assert (await client.get(f"{DASH}/items", params={"metric": "pick_time"})).status_code == 403
