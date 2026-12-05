import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.accounts.entities import Role
from app.core.sales.entities import PaymentMethod, SaleReturn
from app.core.sales.errors import SaleClientIdTaken
from app.infra.db.models import StockMovementRow
from app.infra.db.repos.sales import SqlReturnRepo
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f107_receiving_api import audit_actions, on_hand
from tests.integration.test_f112_quick_sell_api import SALES, stocked
from tests.integration.test_f406_pos_api import POS, pos_body

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id


@pytest.fixture
async def owner(client, store_id):
    assert (await login(client)).status_code == 200
    return store_id


def return_body(sale, qty, method="cash", client_id=None, line=None):
    return {
        "client_id": client_id or str(uuid.uuid4()),
        "sale_id": sale["id"],
        "refund_method": method,
        "reason": "torn bag",
        "lines": [{"sale_line_id": line or sale["line_id"], "qty": qty}],
    }


async def sell(client, rice, payments, qty="2", tendered=None):
    response = await client.post(f"{POS}/sales", json=pos_body(rice, payments, tendered, qty))
    assert response.status_code == 201, response.text
    sale = response.json()
    found = await client.get(f"{POS}/sales/by-number/{sale['number']}")
    sale["line_id"] = found.json()["lines"][0]["id"]
    return sale


async def test_returns_cap_at_sold_qty_post_return_movements_and_show_returned_qty(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner)
    await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})
    sale = await sell(client, rice, [("cash", 30000)])
    body = return_body(sale, "1.5")
    first = await client.post(f"{POS}/returns", json=body)
    assert first.status_code == 201, first.text
    assert (first.json()["total"], first.json()["sale_number"]) == (22500, sale["number"])
    replay = await client.post(f"{POS}/returns", json=body)
    assert (replay.status_code, replay.json()["id"]) == (200, first.json()["id"])
    over = await client.post(f"{POS}/returns", json=return_body(sale, "0.501"))
    assert (over.status_code, over.json()["code"]) == (409, "sale.return_exceeds")
    second = await client.post(f"{POS}/returns", json=return_body(sale, "0.5", "card"))
    assert second.status_code == 201, second.text
    assert first.json()["total"] + second.json()["total"] == 30000
    found = (await client.get(f"{POS}/sales/by-number/{sale['number']}")).json()
    assert found["lines"][0]["returned_qty"] == "2.000"
    assert found["lines"][0]["name_uz"] == "Guruch"
    assert await on_hand(db_session, owner, rice) == Decimal("10.000")
    moves = await db_session.scalars(
        select(StockMovementRow.qty).where(
            StockMovementRow.store_id == owner,
            StockMovementRow.ref_type == "sale_return",
            StockMovementRow.type == "return",
        )
    )
    assert sorted(moves) == [Decimal("0.500"), Decimal("1.500")]
    actions = [a.action for a in await audit_actions(db_session, "pos.return")]
    assert actions == ["pos.return", "pos.return"]


async def test_void_is_refused_once_a_sale_has_returns_and_voided_sales_cannot_be_returned(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner)
    await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})
    sale = await sell(client, rice, [("cash", 30000)])
    assert (await client.post(f"{POS}/returns", json=return_body(sale, "1"))).status_code == 201
    void = await client.post(f"{SALES}/{sale['id']}/void", json={"reason": "mistake"})
    assert (void.status_code, void.json()["code"]) == (409, "sale.has_returns")
    other = await sell(client, rice, [("card", 15000)], qty="1")
    assert (
        await client.post(f"{SALES}/{other['id']}/void", json={"reason": "mistake"})
    ).status_code == 200
    refused = await client.post(f"{POS}/returns", json=return_body(other, "1"))
    assert (refused.status_code, refused.json()["code"]) == (409, "sale.return_voided")


async def test_shift_report_counts_cash_card_split_voided_and_cash_refund(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner)
    shift = (await client.post(f"{POS}/shifts/open", json={"opening_cash": 50000})).json()
    cash = await sell(client, rice, [("cash", 15000)], qty="1")
    await sell(client, rice, [("card", 15000)], qty="1")
    await sell(client, rice, [("cash", 5000), ("card", 10000)], qty="1")
    voided = await sell(client, rice, [("cash", 15000)], qty="1")
    await client.post(f"{SALES}/{voided['id']}/void", json={"reason": "mistake"})
    assert (await client.post(f"{POS}/returns", json=return_body(cash, "1"))).status_code == 201
    report = (await client.get(f"{POS}/shifts/{shift['id']}/report")).json()
    numbers = {k: report[k] for k in ("cash_sales", "card_sales", "cash_refunds", "card_refunds")}
    assert numbers == {
        "cash_sales": 20000,
        "card_sales": 25000,
        "cash_refunds": 15000,
        "card_refunds": 0,
    }
    assert (report["sales_count"], report["returns_count"], report["voided_count"]) == (3, 1, 1)
    assert (report["expected_cash"], bool(report["cashier_username"])) == (55000, True)
    closed = await client.post(f"{POS}/shifts/{shift['id']}/close", json={"closing_cash": 55000})
    assert (closed.json()["expected_cash"], closed.json()["difference"]) == (55000, 0)
    listed = (await client.get(f"{POS}/shifts")).json()["items"]
    assert [x["shift"]["id"] for x in listed] == [shift["id"]]


async def test_cashier_sees_only_own_shift_reports_and_picker_none(client, owner, db_session):
    shift = (await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})).json()
    await add_user(db_session, owner, "sam", [Role.CASHIER])
    assert (await login(client, "sam")).status_code == 200
    hidden = await client.get(f"{POS}/shifts/{shift['id']}/report")
    assert (hidden.status_code, hidden.json()["code"]) == (404, "pos.shift_not_found")
    listed = await client.get(f"{POS}/shifts", params={"cashier_id": shift["cashier_id"]})
    assert listed.json()["items"] == []
    await add_user(db_session, owner, "ali", [Role.PICKER])
    assert (await login(client, "ali")).status_code == 200
    for path in (
        f"{POS}/shifts",
        f"{POS}/receipts/sale/{uuid.uuid4()}",
        f"{POS}/sales/by-number/1",
    ):
        assert (await client.get(path)).status_code == 403


async def test_receipts_return_header_footer_lines_payments_and_change(client, owner, db_session):
    for key, value in (("pos.receipt_header", "Ali do'koni"), ("pos.receipt_footer", "Rahmat")):
        response = await client.put(f"/api/admin/settings/{key}", json={"value": value})
        assert response.status_code == 200, response.text
    rice = await stocked(client, db_session, owner)
    await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})
    sale = await sell(client, rice, [("cash", 10000), ("card", 5000)], qty="1", tendered=20000)
    receipt = (await client.get(f"{POS}/receipts/sale/{sale['id']}")).json()
    assert (receipt["header"], receipt["footer"], receipt["kind"]) == (
        "Ali do'koni",
        "Rahmat",
        "sale",
    )
    assert (receipt["total"], receipt["cash_tendered"], receipt["change"]) == (15000, 20000, 10000)
    assert receipt["lines"] == [
        {
            "name_uz": "Guruch",
            "name_ru": receipt["lines"][0]["name_ru"],
            "unit": "kg",
            "qty": "1.000",
            "unit_price": 15000,
            "line_total": 15000,
        }
    ]
    ret = (await client.post(f"{POS}/returns", json=return_body(sale, "1"))).json()
    back = await client.get(f"{POS}/receipts/return/{ret['id']}")
    assert back.status_code == 200, back.text
    assert (back.json()["sale_number"], back.json()["total"]) == (sale["number"], 15000)
    assert "torn bag" not in back.text
    missing = await client.get(f"{POS}/receipts/return/{uuid.uuid4()}")
    assert (missing.status_code, missing.json()["code"]) == (404, "sale.return_not_found")


async def test_duplicate_return_client_id_is_refused_by_the_database(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    shift = (await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})).json()
    sale = await sell(client, rice, [("cash", 30000)])
    first = (await client.post(f"{POS}/returns", json=return_body(sale, "1"))).json()
    repo = SqlReturnRepo(db_session)
    dup = SaleReturn(
        id=str(uuid.uuid4()),
        store_id=owner,
        number=99,
        sale_id=sale["id"],
        shift_id=shift["id"],
        cashier_id=shift["cashier_id"],
        client_id=(await repo.get(owner, first["id"])).client_id,
        refund_method=PaymentMethod.CASH,
        total=0,
        reason="dup",
        created_at=datetime.now(UTC),
    )
    with pytest.raises(SaleClientIdTaken):
        await repo.add(dup, [])


async def test_void_is_refused_after_the_shift_closed_and_the_report_keeps_the_close(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner)
    shift = (await client.post(f"{POS}/shifts/open", json={"opening_cash": 10000})).json()
    sale = await sell(client, rice, [("cash", 15000)], qty="1")
    closed = await client.post(f"{POS}/shifts/{shift['id']}/close", json={"closing_cash": 24000})
    assert (closed.json()["expected_cash"], closed.json()["difference"]) == (25000, -1000)
    refused = await client.post(f"{SALES}/{sale['id']}/void", json={"reason": "mistake"})
    assert (refused.status_code, refused.json()["code"]) == (409, "pos.shift_closed")
    report = (await client.get(f"{POS}/shifts/{shift['id']}/report")).json()
    assert (report["expected_cash"], report["difference"], report["voided_count"]) == (
        25000,
        -1000,
        0,
    )
