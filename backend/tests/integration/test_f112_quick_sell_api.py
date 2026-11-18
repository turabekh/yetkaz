import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.accounts.entities import Role
from app.infra.db.models import SaleLineRow, SaleRow, StockMovementRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f107_receiving_api import add_product, audit_actions, on_hand

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

SALES = "/api/staff/sales"
ADJUSTMENTS = "/api/admin/stock/adjustments"


@pytest.fixture
async def owner(client, store_id):
    assert (await login(client)).status_code == 200
    return store_id


async def stocked(client, db_session, store: str) -> str:
    rice = await add_product(db_session, store)
    response = await client.post(ADJUSTMENTS, json={"product_id": rice, "qty": "10", "note": "o"})
    assert response.status_code == 201, response.text
    return rice


def sale_body(rice: str, qty: str = "1.5", client_id: str | None = None, method: str = "cash"):
    return {
        "client_id": client_id or str(uuid.uuid4()),
        "payment_method": method,
        "lines": [{"product_id": rice, "qty": qty}],
    }


async def test_completing_a_sale_returns_201_stores_it_and_posts_sale_instore_movement(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner)
    response = await client.post(SALES, json=sale_body(rice))
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["number"], body["status"], body["payment_method"], body["total"]) == (
        1,
        "completed",
        "cash",
        22500,
    )
    assert body["cashier"]["username"] == "zara"
    assert body["lines"] == [
        {
            "product_id": rice,
            "name_uz": "Guruch",
            "name_ru": "Guruch-ru",
            "unit": "kg",
            "qty": "1.500",
            "unit_price": 15000,
            "line_total": 22500,
        }
    ]
    assert await on_hand(db_session, owner, rice) == Decimal("8.500")
    movement = await db_session.scalar(
        select(StockMovementRow).where(StockMovementRow.ref_id == body["id"])
    )
    assert (movement.type, movement.qty, movement.ref_type) == (
        "sale_instore",
        Decimal("-1.500"),
        "sale",
    )
    row = await db_session.get(SaleRow, body["id"])
    assert row.store_id == owner
    lines = list(await db_session.scalars(select(SaleLineRow).where(SaleLineRow.sale_id == row.id)))
    assert len(lines) == 1
    assert [a.action for a in await audit_actions(db_session, "sale.")] == ["sale.complete"]


async def test_replaying_a_client_id_returns_200_and_the_same_sale_without_a_second_movement(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner)
    body = sale_body(rice)
    first = await client.post(SALES, json=body)
    again = await client.post(SALES, json=body)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]
    assert await on_hand(db_session, owner, rice) == Decimal("8.500")


async def test_admin_voids_a_same_day_sale_and_stock_comes_back(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    sale = (await client.post(SALES, json=sale_body(rice, method="card"))).json()
    response = await client.post(f"{SALES}/{sale['id']}/void", json={"reason": "wrong item"})
    assert response.status_code == 200, response.text
    assert (response.json()["status"], response.json()["void_reason"]) == ("voided", "wrong item")
    assert await on_hand(db_session, owner, rice) == Decimal("10.000")
    again = await client.post(f"{SALES}/{sale['id']}/void", json={"reason": "wrong item"})
    assert (again.status_code, again.json()["code"]) == (409, "sale.not_completed")
    actions = [a.action for a in await audit_actions(db_session, "sale.")]
    assert actions == ["sale.complete", "sale.void"]


async def test_void_on_a_later_tashkent_day_is_refused(client, owner, db_session, clock):
    rice = await stocked(client, db_session, owner)
    sale = (await client.post(SALES, json=sale_body(rice))).json()

    clock.advance(timedelta(days=1))
    assert (await login(client)).status_code == 200
    response = await client.post(f"{SALES}/{sale['id']}/void", json={"reason": "too late"})
    assert (response.status_code, response.json()["code"]) == (409, "sale.void_too_late")


async def test_day_list_returns_items_and_totals_by_payment_method(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    await client.post(SALES, json=sale_body(rice, "1"))
    await client.post(SALES, json=sale_body(rice, "2", method="card"))
    response = await client.get(SALES)
    assert response.status_code == 200
    body = response.json()
    assert [x["number"] for x in body["items"]] == [2, 1]
    assert body["totals"] == {"cash": 15000, "card": 30000, "count": 2}
    detail = await client.get(f"{SALES}/{body['items'][0]['id']}")
    assert detail.status_code == 200
    assert detail.json()["lines"][0]["qty"] == "2.000"


async def test_cashier_sells_and_sees_only_own_sales_but_cannot_void(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    owner_sale = (await client.post(SALES, json=sale_body(rice))).json()
    await add_user(db_session, owner, "sam", [Role.CASHIER])
    assert (await login(client, "sam")).status_code == 200
    mine = await client.post(SALES, json=sale_body(rice, "1"))
    assert mine.status_code == 201
    listed = (await client.get(SALES)).json()
    assert [x["id"] for x in listed["items"]] == [mine.json()["id"]]
    assert (await client.get(f"{SALES}/{owner_sale['id']}")).status_code == 404
    void = await client.post(f"{SALES}/{mine.json()['id']}/void", json={"reason": "mistake"})
    assert void.status_code == 403


@pytest.mark.parametrize("role", [Role.PICKER, Role.COURIER, Role.OPERATOR])
async def test_non_selling_roles_are_refused_everywhere(client, owner, db_session, role):
    rice = await stocked(client, db_session, owner)
    sale = (await client.post(SALES, json=sale_body(rice))).json()
    await add_user(db_session, owner, "ali", [role])
    assert (await login(client, "ali")).status_code == 200
    assert (await client.post(SALES, json=sale_body(rice))).status_code == 403
    assert (await client.get(SALES)).status_code == 403
    assert (await client.get(f"{SALES}/{sale['id']}")).status_code == 403
    void = await client.post(f"{SALES}/{sale['id']}/void", json={"reason": "mistake"})
    assert void.status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {"client_id": "nope", "payment_method": "cash", "lines": [{"product_id": None}]},
        {"client_id": str(uuid.uuid4()), "payment_method": "cheque", "lines": []},
        {"client_id": str(uuid.uuid4()), "payment_method": "cash", "lines": []},
    ],
)
async def test_bad_sale_bodies_are_rejected_with_422(client, owner, body):
    assert (await client.post(SALES, json=body)).status_code == 422


async def test_bad_qty_values_are_rejected_with_422(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    for qty in ["NaN", "Infinity", "0", "-1", "1.2345"]:
        response = await client.post(SALES, json=sale_body(rice, qty))
        assert response.status_code == 422, qty
    assert await on_hand(db_session, owner, rice) == Decimal("10.000")


async def test_bad_sale_id_is_rejected_before_the_query(client, owner):
    assert (await client.get(f"{SALES}/not-a-uuid")).status_code == 422
    assert (await client.get(f"{SALES}/{uuid.uuid4()}")).status_code == 404
