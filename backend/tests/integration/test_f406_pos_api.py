import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.accounts.entities import Role
from app.infra.db.models import PosShiftRow, SalePaymentRow, SaleRow, StockMovementRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f107_receiving_api import audit_actions, on_hand
from tests.integration.test_f112_quick_sell_api import SALES, sale_body, stocked

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

POS = "/api/staff/pos"


@pytest.fixture
async def owner(client, store_id):
    assert (await login(client)).status_code == 200
    return store_id


def pos_body(rice: str, payments, tendered=None, qty: str = "2", client_id=None):
    return {
        "client_id": client_id or str(uuid.uuid4()),
        "lines": [{"product_id": rice, "qty": qty}],
        "payments": [{"method": m, "amount": a} for m, a in payments],
        "cash_tendered": tendered,
    }


async def test_opening_a_shift_returns_it_as_current_and_a_second_open_is_refused(
    client, owner, db_session
):
    assert (await client.get(f"{POS}/shifts/current")).json() == {"shift": None}
    opened = await client.post(f"{POS}/shifts/open", json={"opening_cash": 100000})
    assert opened.status_code == 201, opened.text
    assert (opened.json()["status"], opened.json()["opening_cash"]) == ("open", 100000)
    current = (await client.get(f"{POS}/shifts/current")).json()["shift"]
    assert current["id"] == opened.json()["id"]
    again = await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})
    assert (again.status_code, again.json()["code"]) == (409, "pos.shift_already_open")
    assert [a.action for a in await audit_actions(db_session, "pos.")] == ["pos.shift_open"]


async def test_pos_sale_without_an_open_shift_is_409_shift_required(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    response = await client.post(f"{POS}/sales", json=pos_body(rice, [("cash", 30000)]))
    assert (response.status_code, response.json()["code"]) == (409, "pos.shift_required")
    assert await on_hand(db_session, owner, rice) == Decimal("10.000")


async def test_split_pos_sale_stores_payments_change_and_posts_sale_instore(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner)
    shift = (await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})).json()
    response = await client.post(
        f"{POS}/sales", json=pos_body(rice, [("cash", 10000), ("card", 20000)], tendered=15000)
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["payment_method"], body["total"], body["shift_id"]) == (
        "split",
        30000,
        shift["id"],
    )
    assert body["payments"] == [
        {"method": "cash", "amount": 10000},
        {"method": "card", "amount": 20000},
    ]
    assert (body["cash_tendered"], body["change"]) == (15000, 5000)
    assert body["lines"][0]["name_uz"] == "Guruch"
    movement = await db_session.scalar(
        select(StockMovementRow).where(StockMovementRow.ref_id == body["id"])
    )
    assert (movement.type, movement.qty) == ("sale_instore", Decimal("-2.000"))
    assert await on_hand(db_session, owner, rice) == Decimal("8.000")
    rows = await db_session.scalars(
        select(SalePaymentRow.amount).where(SalePaymentRow.sale_id == body["id"])
    )
    assert sorted(rows) == [10000, 20000]


async def test_payments_that_do_not_add_up_are_422_and_write_nothing(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})
    body = pos_body(rice, [("cash", 10000), ("card", 10000)])
    response = await client.post(f"{POS}/sales", json=body)
    assert (response.status_code, response.json()["code"]) == (422, "sale.payments_mismatch")
    short = await client.post(f"{POS}/sales", json=pos_body(rice, [("cash", 30000)], 20000))
    assert (short.status_code, short.json()["code"]) == (422, "sale.tendered_invalid")
    assert await on_hand(db_session, owner, rice) == Decimal("10.000")
    count = await db_session.scalar(
        select(SaleRow.id).where(SaleRow.store_id == owner, SaleRow.client_id == body["client_id"])
    )
    assert count is None


async def test_replaying_a_pos_sale_returns_200_and_the_same_sale_once(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})
    body = pos_body(rice, [("card", 30000)])
    first = await client.post(f"{POS}/sales", json=body)
    again = await client.post(f"{POS}/sales", json=body)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]
    assert again.json()["payments"] == [{"method": "card", "amount": 30000}]
    assert await on_hand(db_session, owner, rice) == Decimal("8.000")


async def test_closing_a_shift_expects_opening_plus_cash_of_completed_sales(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner)
    shift = (await client.post(f"{POS}/shifts/open", json={"opening_cash": 50000})).json()
    await client.post(f"{POS}/sales", json=pos_body(rice, [("cash", 10000), ("card", 20000)]))
    await client.post(f"{POS}/sales", json=pos_body(rice, [("card", 15000)], qty="1"))
    voided = (
        await client.post(f"{POS}/sales", json=pos_body(rice, [("cash", 15000)], qty="1"))
    ).json()
    assert (
        await client.post(f"{SALES}/{voided['id']}/void", json={"reason": "mistake"})
    ).status_code == 200
    await client.post(SALES, json=sale_body(rice, "1"))
    response = await client.post(
        f"{POS}/shifts/{shift['id']}/close", json={"closing_cash": 59000, "note": "coin"}
    )
    assert response.status_code == 200, response.text
    closed = response.json()
    assert (closed["status"], closed["expected_cash"], closed["difference"]) == (
        "closed",
        60000,
        -1000,
    )
    assert (await client.get(f"{POS}/shifts/current")).json() == {"shift": None}
    again = await client.post(f"{POS}/shifts/{shift['id']}/close", json={"closing_cash": 0})
    assert (again.status_code, again.json()["code"]) == (409, "pos.shift_closed")
    actions = sorted(a.action for a in await audit_actions(db_session, "pos."))
    assert actions == ["pos.shift_close", "pos.shift_open"]


async def test_cashier_cannot_close_another_cashiers_shift_but_owner_can(client, owner, db_session):
    await add_user(db_session, owner, "sam", [Role.CASHIER])
    assert (await login(client, "sam")).status_code == 200
    shift = (await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})).json()
    await add_user(db_session, owner, "ali", [Role.CASHIER])
    assert (await login(client, "ali")).status_code == 200
    refused = await client.post(f"{POS}/shifts/{shift['id']}/close", json={"closing_cash": 0})
    assert (refused.status_code, refused.json()["code"]) == (404, "pos.shift_not_found")
    assert (await login(client)).status_code == 200
    closed = await client.post(f"{POS}/shifts/{shift['id']}/close", json={"closing_cash": 0})
    assert closed.status_code == 200
    row = await db_session.get(PosShiftRow, shift["id"])
    await db_session.refresh(row)
    assert row.status == "closed"


async def test_picker_cannot_open_shifts_or_sell_at_pos(client, owner, db_session):
    await add_user(db_session, owner, "sam", [Role.PICKER])
    assert (await login(client, "sam")).status_code == 200
    opened = await client.post(f"{POS}/shifts/open", json={"opening_cash": 0})
    sold = await client.post(f"{POS}/sales", json=pos_body(str(uuid.uuid4()), [("cash", 1)]))
    current = await client.get(f"{POS}/shifts/current")
    assert (opened.status_code, sold.status_code, current.status_code) == (403, 403, 403)


@pytest.mark.parametrize(
    "payload",
    [{"opening_cash": -1}, {"opening_cash": 1.5}, {"opening_cash": 2**53}, {"opening_cash": "5"}],
)
async def test_opening_cash_is_validated_at_the_edge(client, owner, payload):
    response = await client.post(f"{POS}/shifts/open", json=payload)
    assert response.status_code == 422
