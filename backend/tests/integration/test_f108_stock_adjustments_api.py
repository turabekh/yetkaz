import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.accounts.entities import Role
from app.core.ids import new_id
from app.infra.db.models import StockDocumentRow, StockMovementRow, StoreRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f107_receiving_api import add_product, audit_actions, on_hand

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

WRITEOFFS = "/api/admin/stock/writeoffs"
ADJUSTMENTS = "/api/admin/stock/adjustments"
DOCUMENTS = "/api/admin/stock/documents"


@pytest.fixture
async def owner(client, store_id):
    response = await login(client)
    assert response.status_code == 200
    return store_id


async def movements(db_session, product_id: str) -> list[StockMovementRow]:
    rows = await db_session.scalars(
        select(StockMovementRow)
        .where(StockMovementRow.product_id == product_id)
        .order_by(StockMovementRow.created_at, StockMovementRow.id)
    )
    return list(rows)


async def stocked(client, db_session, store: str, qty: str = "10") -> str:
    rice = await add_product(db_session, store)
    response = await client.post(ADJUSTMENTS, json={"product_id": rice, "qty": qty, "note": "open"})
    assert response.status_code == 201, response.text
    return rice


async def test_write_off_returns_document_and_level_and_posts_a_negative_movement(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner)
    response = await client.post(
        WRITEOFFS, json={"product_id": rice, "qty": "2.5", "reason": "damaged", "note": "wet"}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["level"] == {
        "product_id": rice,
        "on_hand": "7.500",
        "reserved": "0.000",
        "available": "7.500",
    }
    document = body["document"]
    assert (document["kind"], document["qty"], document["reason"], document["note"]) == (
        "writeoff",
        "-2.500",
        "damaged",
        "wet",
    )
    last = (await movements(db_session, rice))[-1]
    assert (last.type, last.qty, last.ref_type, last.ref_id) == (
        "writeoff",
        Decimal("-2.500"),
        "writeoff",
        document["id"],
    )
    assert last.user_id == document["created_by"] is not None
    assert await on_hand(db_session, owner, rice) == Decimal("7.500")
    row = await db_session.get(StockDocumentRow, document["id"])
    assert (row.store_id, row.product_id, row.kind) == (owner, rice, "writeoff")


@pytest.mark.parametrize(("qty", "after"), [("1.25", "11.250"), ("-3", "7.000")])
async def test_adjust_up_or_down_posts_a_signed_adjust_movement(
    client, owner, db_session, qty, after
):
    rice = await stocked(client, db_session, owner)
    response = await client.post(
        ADJUSTMENTS, json={"product_id": rice, "qty": qty, "note": "recount"}
    )
    assert response.status_code == 201, response.text
    assert response.json()["level"]["on_hand"] == after
    last = (await movements(db_session, rice))[-1]
    assert (last.type, last.ref_type, last.ref_id) == (
        "adjust",
        "adjustment",
        response.json()["document"]["id"],
    )
    assert last.qty == Decimal(qty)


async def test_write_off_and_adjust_write_audit_rows_with_on_hand_before_and_after(
    client, owner, db_session, store_id
):
    rice = await stocked(client, db_session, owner)
    await client.post(WRITEOFFS, json={"product_id": rice, "qty": "1", "reason": "expired"})
    rows = [r for r in await audit_actions(db_session, "stock.", store_id) if r.entity_id == rice]
    assert [r.action for r in rows] == ["stock.adjust", "stock.writeoff"]
    assert (rows[0].after["on_hand_before"], rows[0].after["on_hand_after"]) == ("0.000", "10.000")
    writeoff = rows[1]
    assert (writeoff.entity, writeoff.entity_id) == ("product", rice)
    assert writeoff.actor_id is not None
    assert writeoff.after["name_uz"] == "Guruch"
    assert (writeoff.after["reason"], writeoff.after["qty"]) == ("expired", "-1.000")
    assert (writeoff.after["on_hand_before"], writeoff.after["on_hand_after"]) == (
        "10.000",
        "9.000",
    )


async def test_rule_errors_map_to_stable_codes(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    other = await client.post(WRITEOFFS, json={"product_id": rice, "qty": "1", "reason": "other"})
    assert (other.status_code, other.json()["code"]) == (422, "stock.note_required")
    blank = await client.post(ADJUSTMENTS, json={"product_id": rice, "qty": "1", "note": "  "})
    assert (blank.status_code, blank.json()["code"]) == (422, "stock.note_required")
    zero = await client.post(ADJUSTMENTS, json={"product_id": rice, "qty": "0", "note": "x"})
    assert (zero.status_code, zero.json()["code"]) == (422, "stock.qty_invalid")
    places = await client.post(
        WRITEOFFS, json={"product_id": rice, "qty": "1.0001", "reason": "lost"}
    )
    assert (places.status_code, places.json()["code"]) == (422, "stock.qty_invalid")
    assert await on_hand(db_session, owner, rice) == Decimal("10.000")


@pytest.mark.parametrize(
    ("url", "patch"),
    [
        (WRITEOFFS, {"qty": "0"}),
        (WRITEOFFS, {"qty": "-1"}),
        (WRITEOFFS, {"qty": "NaN"}),
        (WRITEOFFS, {"qty": "Infinity"}),
        (WRITEOFFS, {"qty": "1000000000"}),
        (WRITEOFFS, {"reason": "stolen"}),
        (WRITEOFFS, {"note": "x" * 501}),
        (WRITEOFFS, {"product_id": "not-a-uuid"}),
        (WRITEOFFS, {"extra": 1}),
        (ADJUSTMENTS, {"qty": "-1000000000"}),
        (ADJUSTMENTS, {"qty": "-Infinity"}),
        (ADJUSTMENTS, {"note": None}),
        (ADJUSTMENTS, {"reason": "lost"}),
    ],
)
async def test_bad_input_is_422_and_posts_nothing(client, owner, db_session, url, patch):
    rice = await add_product(db_session, owner)
    base = {"product_id": rice, "qty": "1", "note": "n"}
    if url == WRITEOFFS:
        base["reason"] = "lost"
    response = await client.post(url, json={**base, **patch})
    assert response.status_code == 422, response.text
    assert await movements(db_session, rice) == []


@pytest.mark.parametrize("role", [Role.PICKER, Role.OPERATOR, Role.CASHIER])
async def test_non_admin_roles_get_403_on_both_posts_and_the_list(
    client, store_id, db_session, role
):
    rice = await add_product(db_session, store_id)
    await add_user(db_session, store_id, "sam", [role])
    await login(client, "sam")
    calls = [
        client.post(WRITEOFFS, json={"product_id": rice, "qty": "1", "reason": "lost"}),
        client.post(ADJUSTMENTS, json={"product_id": rice, "qty": "1", "note": "x"}),
        client.get(DOCUMENTS),
    ]
    assert [(await c).status_code for c in calls] == [403, 403, 403]
    assert await movements(db_session, rice) == []


async def test_admin_role_may_write_off(client, store_id, db_session):
    rice = await add_product(db_session, store_id)
    await add_user(db_session, store_id, "ali", [Role.ADMIN])
    await login(client, "ali")
    response = await client.post(WRITEOFFS, json={"product_id": rice, "qty": "1", "reason": "lost"})
    assert response.status_code == 201, response.text


async def test_product_of_another_store_is_404(client, owner, db_session):
    other = StoreRow(id=new_id(), name="Boshqa", slug=f"other-{uuid.uuid4().hex[:8]}")
    db_session.add(other)
    await db_session.flush()
    foreign = await add_product(db_session, other.id, "Begona")
    for url, body in [
        (WRITEOFFS, {"product_id": foreign, "qty": "1", "reason": "lost"}),
        (ADJUSTMENTS, {"product_id": foreign, "qty": "1", "note": "x"}),
        (WRITEOFFS, {"product_id": str(uuid.uuid4()), "qty": "1", "reason": "lost"}),
    ]:
        response = await client.post(url, json=body)
        assert (response.status_code, response.json()["code"]) == (
            404,
            "inventory.product_not_found",
        )
    assert await movements(db_session, foreign) == []


async def test_documents_list_filters_pages_and_validates_params(client, owner, db_session, clock):
    rice = await stocked(client, db_session, owner)
    clock.advance(timedelta(seconds=1))
    lost = await client.post(WRITEOFFS, json={"product_id": rice, "qty": "1", "reason": "lost"})
    flour = await add_product(db_session, owner, "Un")
    clock.advance(timedelta(seconds=1))
    up = await client.post(ADJUSTMENTS, json={"product_id": flour, "qty": "2", "note": "found"})
    newest, middle = up.json()["document"]["id"], lost.json()["document"]["id"]

    async def ids(**params) -> list[str]:
        response = await client.get(DOCUMENTS, params=params)
        assert response.status_code == 200, response.text
        return [d["id"] for d in response.json()["items"]]

    everything = await ids()
    assert everything[:2] == [newest, middle]
    assert len(everything) == 3
    assert await ids(kind="writeoff") == [middle]
    assert await ids(product_id=flour) == [newest]
    page = await client.get(DOCUMENTS, params={"limit": 2})
    assert page.json()["next_cursor"] == middle
    assert await ids(limit=2, cursor=page.json()["next_cursor"]) == [everything[2]]
    for params in [
        {"cursor": "abc"},
        {"product_id": "x"},
        {"kind": "sale"},
        {"limit": 0},
        {"limit": 201},
    ]:
        assert (await client.get(DOCUMENTS, params=params)).status_code == 422


def levels_url(product_id: str) -> str:
    return f"/api/admin/stock/levels/{product_id}"


async def test_level_endpoint_returns_current_level_of_a_stocked_product(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    await client.post(WRITEOFFS, json={"product_id": rice, "qty": "1.5", "reason": "lost"})
    response = await client.get(levels_url(rice))
    assert response.status_code == 200, response.text
    assert response.json() == {
        "product_id": rice,
        "on_hand": "8.500",
        "reserved": "0.000",
        "available": "8.500",
    }


async def test_level_endpoint_returns_zero_for_a_product_never_moved(client, owner, db_session):
    rice = await add_product(db_session, owner)
    response = await client.get(levels_url(rice))
    assert response.status_code == 200, response.text
    assert response.json() == {
        "product_id": rice,
        "on_hand": "0.000",
        "reserved": "0.000",
        "available": "0.000",
    }


async def test_level_endpoint_is_404_for_unknown_or_other_store_product(client, owner, db_session):
    other = StoreRow(id=new_id(), name="Boshqa", slug=f"other-{uuid.uuid4().hex[:8]}")
    db_session.add(other)
    await db_session.flush()
    foreign = await add_product(db_session, other.id, "Begona")
    for product_id in [foreign, str(uuid.uuid4())]:
        response = await client.get(levels_url(product_id))
        assert (response.status_code, response.json()["code"]) == (
            404,
            "inventory.product_not_found",
        )
    assert (await client.get(levels_url("not-a-uuid"))).status_code == 422


async def test_level_endpoint_is_403_for_a_picker(client, store_id, db_session):
    rice = await add_product(db_session, store_id)
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    assert (await client.get(levels_url(rice))).status_code == 403


async def test_documents_list_items_carry_product_names_and_unit(client, owner, db_session):
    rice = await stocked(client, db_session, owner)
    created = await client.post(
        WRITEOFFS, json={"product_id": rice, "qty": "1", "reason": "damaged"}
    )
    assert (created.json()["document"]["name_uz"], created.json()["document"]["unit"]) == (
        "Guruch",
        "kg",
    )
    response = await client.get(DOCUMENTS, params={"product_id": rice})
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert len(items) == 2
    for item in items:
        assert (item["name_uz"], item["name_ru"], item["unit"]) == ("Guruch", "Guruch-ru", "kg")


async def stock_document_count(db_session) -> int:
    return len(list(await db_session.scalars(select(StockDocumentRow.id))))


async def test_write_off_beyond_on_hand_is_409_when_negative_stock_is_off_and_writes_nothing(
    client, owner, db_session
):
    rice = await stocked(client, db_session, owner, "2")
    setting = await client.put(
        "/api/admin/settings/inventory.allow_negative", json={"value": False}
    )
    assert setting.status_code == 200, setting.text
    documents_before = await stock_document_count(db_session)
    movements_before = len(await movements(db_session, rice))
    writeoffs_before = len(await audit_actions(db_session, "stock.writeoff"))
    response = await client.post(WRITEOFFS, json={"product_id": rice, "qty": "3", "reason": "lost"})
    assert (response.status_code, response.json()["code"]) == (
        409,
        "inventory.negative_not_allowed",
    )
    assert await stock_document_count(db_session) == documents_before
    assert len(await movements(db_session, rice)) == movements_before
    assert len(await audit_actions(db_session, "stock.writeoff")) == writeoffs_before
    assert await on_hand(db_session, owner, rice) == Decimal("2.000")
