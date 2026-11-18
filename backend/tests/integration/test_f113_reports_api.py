from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.core.accounts.entities import Role
from app.core.ids import new_id
from app.infra.db.models import CategoryRow, SaleLineRow, SaleRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f107_receiving_api import add_product
from tests.integration.test_f110_stock_overview_api import adjust, configure

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

REPORTS = "/api/admin/reports"


@pytest.fixture
async def owner(client, store_id):
    assert (await login(client)).status_code == 200
    return store_id


async def add_category(db_session, store: str, name: str, parent: str | None = None) -> str:
    category_id = new_id()
    db_session.add(
        CategoryRow(
            id=category_id, store_id=store, parent_id=parent, name_uz=name, name_ru=f"{name}-ru"
        )
    )
    await db_session.flush()
    return category_id


async def add_sale(db_session, store, number, at, lines, status="completed") -> None:
    sale_id = new_id()
    db_session.add(
        SaleRow(
            id=sale_id,
            store_id=store,
            number=number,
            client_id=new_id(),
            status=status,
            payment_method="cash",
            total=sum(line[2] for line in lines),
            completed_at=at,
        )
    )
    await db_session.flush()
    for sort, (product_id, qty, total, cost) in enumerate(lines):
        db_session.add(
            SaleLineRow(
                id=new_id(),
                store_id=store,
                sale_id=sale_id,
                product_id=product_id,
                qty=Decimal(qty),
                unit_price=total,
                line_total=total,
                unit_cost=cost,
                sort=sort,
            )
        )
    await db_session.flush()


@pytest.fixture
async def timeline(client, owner, db_session):
    fruit = await add_category(db_session, owner, "Meva")
    fresh = await add_category(db_session, owner, "Hol meva", fruit)
    pomegranate = await add_category(db_session, owner, "Anorlar", fresh)
    p = {}
    for name in ["Anor", "Banan", "Choy", "Dolma", "Ekin", "Fanta", "Guruch"]:
        p[name] = await add_product(db_session, owner, name)
    await configure(db_session, p["Anor"], category_id=pomegranate, last_cost=1000)
    await configure(db_session, p["Banan"], category_id=fruit)
    await configure(db_session, p["Choy"], last_cost=2000)
    await configure(db_session, p["Dolma"], last_cost=500)
    await configure(db_session, p["Ekin"], last_cost=100)
    await adjust(client, p["Anor"], "10")
    await adjust(client, p["Banan"], "2")
    await adjust(client, p["Choy"], "-1")
    await adjust(client, p["Dolma"], "3")
    await adjust(client, p["Ekin"], "1")
    await adjust(client, p["Fanta"], "5")
    await configure(db_session, p["Fanta"], active=False)
    await add_sale(
        db_session,
        owner,
        1,
        datetime(2025, 12, 31, 19, 0, 30, tzinfo=UTC),
        [(p["Anor"], "2.5", 25000, 6000), (p["Banan"], "1", 8000, None)],
    )
    await add_sale(
        db_session,
        owner,
        2,
        datetime(2025, 12, 31, 18, 30, tzinfo=UTC),
        [(p["Anor"], "1", 10000, 6000), (p["Choy"], "4", 2000, 100)],
    )
    await add_sale(
        db_session,
        owner,
        3,
        datetime(2025, 12, 30, 10, 0, tzinfo=UTC),
        [(p["Choy"], "5", 50000, 100)],
        status="voided",
    )
    await add_sale(
        db_session,
        owner,
        4,
        datetime(2025, 12, 1, 10, 0, tzinfo=UTC),
        [(p["Ekin"], "1", 3000, 1000)],
    )
    return {"products": p, "fruit": fruit, "fresh": fresh, "pomegranate": pomegranate}


async def report(client, name: str, **params) -> dict:
    response = await client.get(f"{REPORTS}/{name}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def test_sales_by_day_splits_on_tashkent_midnight_includes_zero_days_and_skips_voided(
    client, timeline
):
    body = await report(client, "sales-by-day")
    assert body["range"] == {"from": "2025-12-26", "to": "2026-01-01"}
    assert [d["date"] for d in body["items"]] == [f"2025-12-{d}" for d in range(26, 32)] + [
        "2026-01-01"
    ]
    by_date = {d["date"]: d for d in body["items"]}
    assert by_date["2025-12-31"] == {
        "date": "2025-12-31",
        "sales_count": 1,
        "revenue": 12000,
        "cost_known": 6400,
        "margin": 5600,
        "lines": 2,
        "lines_without_cost": 0,
    }
    assert by_date["2026-01-01"]["revenue"] == 33000
    assert by_date["2026-01-01"]["margin"] is None
    assert by_date["2026-01-01"]["lines_without_cost"] == 1
    assert by_date["2025-12-30"]["revenue"] == 0
    assert by_date["2025-12-30"]["sales_count"] == 0
    assert body["totals"]["revenue"] == 45000
    assert body["totals"]["sales_count"] == 2
    assert body["totals"]["margin"] is None


async def test_date_range_filter_limits_sales_to_the_chosen_tashkent_days(client, timeline):
    body = await report(client, "sales-by-day", **{"from": "2025-12-31", "to": "2025-12-31"})
    assert [d["revenue"] for d in body["items"]] == [12000]
    assert body["totals"]["margin"] == 5600
    older = await report(client, "sales-by-day", **{"from": "2025-12-01", "to": "2025-12-01"})
    assert older["totals"]["revenue"] == 3000


async def test_sales_by_category_rolls_subcategories_up_to_top_level_and_uncategorised(
    client, timeline
):
    body = await report(client, "sales-by-category")
    rows = [
        (c["category_id"], c["category_name_uz"], c["revenue"], c["margin"], c["lines"])
        for c in body["items"]
    ]
    assert rows == [(timeline["fruit"], "Meva", 43000, None, 3), (None, None, 2000, 1600, 1)]
    assert body["totals"]["revenue"] == 45000


async def test_sales_by_category_totals_count_distinct_sales_not_category_groups(client, timeline):
    body = await report(client, "sales-by-category")
    assert body["totals"]["sales_count"] == 2
    assert body["totals"]["lines"] == 4


async def test_sales_by_product_sorts_by_revenue_and_pages(client, timeline):
    p = timeline["products"]
    first = await report(client, "sales-by-product", limit=2)
    assert [(i["product_id"], i["qty"], i["revenue"], i["margin"]) for i in first["items"]] == [
        (p["Anor"], "3.500", 35000, 14000),
        (p["Banan"], "1.000", 8000, None),
    ]
    assert first["totals"]["revenue"] == 45000
    assert first["next_cursor"] == "2"
    second = await report(client, "sales-by-product", limit=2, cursor="2")
    assert [i["name_uz"] for i in second["items"]] == ["Choy"]
    assert second["next_cursor"] is None


async def test_top_sellers_rank_by_revenue_or_qty_with_limit(client, timeline):
    by_revenue = await report(client, "top-sellers", limit=2)
    assert [i["name_uz"] for i in by_revenue["items"]] == ["Anor", "Banan"]
    by_qty = await report(client, "top-sellers", by="qty")
    assert [i["name_uz"] for i in by_qty["items"]] == ["Choy", "Anor", "Banan"]


async def test_slow_movers_list_stocked_products_unsold_first_by_last_sale(client, timeline):
    body = await report(client, "slow-movers")
    names = [i["name_uz"] for i in body["items"]]
    assert names == ["Dolma", "Ekin", "Anor", "Banan"]
    ekin = body["items"][1]
    assert (ekin["sold_qty"], ekin["days_since_last_sale"]) == ("0.000", 31)
    assert ekin["last_sold_at"].startswith("2025-12-01T10:00")
    assert body["items"][0]["last_sold_at"] is None
    lowest = await report(client, "slow-movers", limit=2)
    assert [i["name_uz"] for i in lowest["items"]] == ["Dolma", "Ekin"]


async def test_stock_valuation_values_active_nonzero_stock_by_last_cost(client, timeline):
    body = await report(client, "stock-valuation")
    rows = [(i["name_uz"], i["on_hand"], i["value"]) for i in body["items"]]
    assert rows == [
        ("Anor", "10.000", 10000),
        ("Dolma", "3.000", 1500),
        ("Ekin", "1.000", 100),
        ("Banan", "2.000", None),
        ("Choy", "-1.000", None),
    ]
    assert body["items"][0]["category_name_uz"] == "Anorlar"
    assert body["totals"] == {"products": 5, "value": 11600, "products_without_cost": 1}
    assert body["as_of"] == "2026-01-01"


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2026-01-02", "to": "2026-01-01"},
        {"from": "2024-01-01", "to": "2026-01-01"},
        {"from": "01-01-2026"},
        {"from": "2026-01-01T00:00"},
    ],
)
async def test_invalid_range_returns_report_range_invalid(client, owner, params):
    response = await client.get(f"{REPORTS}/sales-by-day", params=params)
    assert response.status_code == 422
    assert response.json()["code"] in {"report.range_invalid", "validation.failed"}


async def test_limits_are_bounded_at_the_edge(client, owner):
    assert (await client.get(f"{REPORTS}/top-sellers", params={"limit": 101})).status_code == 422
    assert (
        await client.get(f"{REPORTS}/sales-by-product", params={"limit": 501})
    ).status_code == 422
    bad = await client.get(f"{REPORTS}/sales-by-product", params={"cursor": "x"})
    assert bad.status_code == 422


@pytest.mark.parametrize("role", [Role.PICKER, Role.CASHIER])
@pytest.mark.parametrize(
    "name",
    [
        "sales-by-day",
        "sales-by-category",
        "sales-by-product",
        "stock-valuation",
        "top-sellers",
        "slow-movers",
    ],
)
async def test_reports_are_403_for_picker_and_cashier(client, store_id, db_session, role, name):
    await add_user(db_session, store_id, "sam", [role])
    await login(client, "sam")
    assert (await client.get(f"{REPORTS}/{name}")).status_code == 403
    assert (await client.get(f"{REPORTS}/{name}", params={"format": "csv"})).status_code == 403


def csv_lines(response) -> list[list[str]]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    raw = response.content.decode("utf-8")
    assert raw.startswith("﻿")
    return [line.split(";") for line in raw[1:].split("\r\n") if line]


async def test_sales_by_day_csv_has_header_rows_totals_and_filename(client, timeline):
    response = await client.get(f"{REPORTS}/sales-by-day", params={"format": "csv"})
    lines = csv_lines(response)
    assert lines[0] == [
        "Date",
        "Sales",
        "Revenue (so'm)",
        "Cost (so'm)",
        "Margin (so'm)",
        "Lines without cost",
    ]
    assert ["2025-12-31", "1", "12000", "6400", "5600", "0"] in lines
    assert ["2026-01-01", "1", "33000", "15000", "", "1"] in lines
    assert lines[-1] == ["Total", "2", "45000", "21400", "", "1"]
    assert len(lines) == 1 + 7 + 1
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="yetkaz-sales-by-day-2025-12-26-2026-01-01.csv"'
    )


async def test_sales_by_category_csv_uses_language_names_and_uncategorised(client, timeline):
    lines = csv_lines(
        await client.get(f"{REPORTS}/sales-by-category", params={"format": "csv", "lang": "ru"})
    )
    assert lines[0][0] == "Категория"
    assert lines[1][:2] == ["Meva-ru", "43000"]
    assert lines[2][:2] == ["Без категории", "2000"]
    assert lines[-1][0] == "Итого"


async def test_sales_by_product_csv_exports_all_rows_with_decimal_comma_and_escapes_formulas(
    client, timeline, db_session
):
    await configure(db_session, timeline["products"]["Choy"], name_uz="=Choy")
    response = await client.get(
        f"{REPORTS}/sales-by-product", params={"format": "csv", "limit": 1, "lang": "uz"}
    )
    lines = csv_lines(response)
    assert lines[0][:4] == ["Nomi (uz)", "Nomi (ru)", "O'lchov", "Miqdor"]
    assert lines[1] == ["Anor", "Anor-ru", "kg", "3,500", "35000", "14000", "0"]
    assert lines[3][0] == "'=Choy"
    assert len(lines) == 4


async def test_top_sellers_slow_movers_and_valuation_export_csv(client, timeline):
    top = csv_lines(
        await client.get(f"{REPORTS}/top-sellers", params={"format": "csv", "by": "qty"})
    )
    assert [r[0] for r in top[1:]] == ["Choy", "Anor", "Banan"]
    slow = await client.get(f"{REPORTS}/slow-movers", params={"format": "csv"})
    slow_lines = csv_lines(slow)
    assert slow_lines[2] == ["Ekin", "Ekin-ru", "kg", "1,000", "0,000", "2025-12-01 15:00", "31"]
    assert "yetkaz-slow-movers-2025-12-26-2026-01-01.csv" in slow.headers["content-disposition"]
    valuation = await client.get(f"{REPORTS}/stock-valuation", params={"format": "csv"})
    val_lines = csv_lines(valuation)
    assert val_lines[1] == ["Anor", "Anor-ru", "kg", "Anorlar", "10,000", "1000", "10000"]
    assert val_lines[5][4] == "-1,000"
    assert val_lines[-1] == ["Total", "", "", "", "", "", "11600"]
    assert (
        "yetkaz-stock-valuation-2026-01-01-2026-01-01.csv"
        in valuation.headers["content-disposition"]
    )
