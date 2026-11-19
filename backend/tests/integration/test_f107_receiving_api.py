import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.core.accounts.entities import Role
from app.core.ids import new_id
from app.infra.db.models import (
    AuditLogRow,
    ProductRow,
    ReceiptRow,
    StockLevelRow,
    StockMovementRow,
    StoreRow,
    SupplierRow,
)
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

SUPPLIERS = "/api/admin/suppliers"
RECEIPTS = "/api/admin/receipts"


async def add_product(db_session, store: str, name: str = "Guruch") -> str:
    product_id = new_id()
    db_session.add(
        ProductRow(
            id=product_id,
            store_id=store,
            name_uz=name,
            name_ru=f"{name}-ru",
            unit="kg",
            step=Decimal("0.001"),
            price=15000,
        )
    )
    await db_session.flush()
    return product_id


async def on_hand(db_session, store: str, product_id: str) -> Decimal:
    value = await db_session.scalar(
        select(StockLevelRow.on_hand)
        .where(StockLevelRow.store_id == store, StockLevelRow.product_id == product_id)
        .execution_options(populate_existing=True)
    )
    return value if value is not None else Decimal("0.000")


async def last_cost(db_session, product_id: str) -> int | None:
    return await db_session.scalar(
        select(ProductRow.last_cost)
        .where(ProductRow.id == product_id)
        .execution_options(populate_existing=True)
    )


async def audit_actions(db_session, prefix: str, store_id: str | None = None) -> list[AuditLogRow]:
    query = select(AuditLogRow).where(AuditLogRow.action.like(f"{prefix}%"))
    if store_id is not None:
        query = query.where(AuditLogRow.store_id == store_id)
    rows = await db_session.scalars(query.order_by(AuditLogRow.created_at, AuditLogRow.id))
    return list(rows)


async def new_draft(client, **body) -> dict:
    response = await client.post(RECEIPTS, json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def add_line(client, receipt_id: str, product_id: str, qty="2.5", cost=12000, **extra):
    return await client.post(
        f"{RECEIPTS}/{receipt_id}/lines",
        json={"product_id": product_id, "qty": qty, "unit_cost": cost, **extra},
    )


@pytest.fixture
async def owner(client, store_id):
    response = await login(client)
    assert response.status_code == 200
    return store_id


async def test_supplier_create_list_update_and_name_taken_is_409(client, owner):
    created = await client.post(SUPPLIERS, json={"name": "Ali Savdo", "phone": "+998901234567"})
    assert created.status_code == 201, created.text
    supplier = created.json()
    assert (supplier["name"], supplier["phone"], supplier["active"]) == (
        "Ali Savdo",
        "+998901234567",
        True,
    )
    await client.post(SUPPLIERS, json={"name": "Zara Market"})
    listed = await client.get(SUPPLIERS)
    assert sorted(s["name"] for s in listed.json()["items"]) == ["Ali Savdo", "Zara Market"]
    searched = await client.get(SUPPLIERS, params={"q": "zara"})
    assert [s["name"] for s in searched.json()["items"]] == ["Zara Market"]
    patched = await client.patch(
        f"{SUPPLIERS}/{supplier['id']}", json={"note": "har dushanba", "active": False}
    )
    assert patched.status_code == 200, patched.text
    assert (patched.json()["note"], patched.json()["active"]) == ("har dushanba", False)
    inactive = await client.get(SUPPLIERS, params={"active": "false"})
    assert [s["id"] for s in inactive.json()["items"]] == [supplier["id"]]
    duplicate = await client.post(SUPPLIERS, json={"name": "ali savdo"})
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "supplier.name_taken"
    rename = await client.patch(f"{SUPPLIERS}/{supplier['id']}", json={"name": "ZARA MARKET"})
    assert rename.status_code == 409
    assert rename.json()["code"] == "supplier.name_taken"


async def test_draft_lines_edit_and_get_returns_line_and_receipt_totals(client, owner, db_session):
    rice = await add_product(db_session, owner, "Guruch")
    oil = await add_product(db_session, owner, "Yog")
    supplier = (await client.post(SUPPLIERS, json={"name": "Sam Ulgurji"})).json()
    draft = await new_draft(client, supplier_id=supplier["id"], note="ertalab")
    assert (draft["status"], draft["number"], draft["total"], draft["lines"]) == (
        "draft",
        1,
        0,
        [],
    )
    added = await add_line(client, draft["id"], rice, "2.5", 12000, expiry_date="2027-01-31")
    assert added.status_code == 201, added.text
    second = await add_line(client, draft["id"], oil, "1", 700)
    lines = second.json()["lines"]
    assert [(x["qty"], x["unit_cost"], x["total"]) for x in lines] == [
        ("2.500", 12000, 30000),
        ("1.000", 700, 700),
    ]
    assert lines[0]["expiry_date"] == "2027-01-31"
    assert second.json()["total"] == 30700
    edited = await client.patch(
        f"{RECEIPTS}/{draft['id']}/lines/{lines[0]['id']}",
        json={"qty": "0.333", "unit_cost": 1500, "expiry_date": None},
    )
    assert edited.status_code == 200, edited.text
    first = edited.json()["lines"][0]
    assert (first["qty"], first["total"], first["expiry_date"]) == ("0.333", 500, None)
    removed = await client.delete(f"{RECEIPTS}/{draft['id']}/lines/{lines[1]['id']}")
    assert removed.status_code == 200
    assert [x["id"] for x in removed.json()["lines"]] == [lines[0]["id"]]
    fetched = await client.get(f"{RECEIPTS}/{draft['id']}")
    assert fetched.json()["total"] == 500
    assert (fetched.json()["supplier_id"], fetched.json()["note"]) == (supplier["id"], "ertalab")
    header = await client.patch(f"{RECEIPTS}/{draft['id']}", json={"supplier_id": None})
    assert (header.json()["supplier_id"], header.json()["note"]) == (None, "ertalab")
    assert await on_hand(db_session, owner, rice) == Decimal("0.000")


async def test_post_creates_receipt_movements_levels_and_last_cost(client, owner, db_session):
    rice = await add_product(db_session, owner)
    draft = await new_draft(client)
    await add_line(client, draft["id"], rice, "2.5", 12000, expiry_date="2027-01-31")
    posted = await client.post(f"{RECEIPTS}/{draft['id']}/post")
    assert posted.status_code == 200, posted.text
    assert posted.json()["status"] == "posted"
    assert posted.json()["posted_at"] is not None
    movements = list(
        await db_session.scalars(
            select(StockMovementRow).where(StockMovementRow.product_id == rice)
        )
    )
    assert [(m.type, m.qty, m.ref_type, m.ref_id) for m in movements] == [
        ("receipt", Decimal("2.500"), "receipt", draft["id"])
    ]
    assert await on_hand(db_session, owner, rice) == Decimal("2.500")
    assert await last_cost(db_session, rice) == 12000
    audit = await audit_actions(db_session, "receipt.post")
    assert len(audit) == 1
    assert audit[0].entity_id == draft["id"]


async def test_posting_an_empty_draft_is_422(client, owner):
    draft = await new_draft(client)
    response = await client.post(f"{RECEIPTS}/{draft['id']}/post")
    assert response.status_code == 422
    assert response.json()["code"] == "receipt.empty"


async def test_posted_receipt_is_read_only_409_not_draft(client, owner, db_session):
    rice = await add_product(db_session, owner)
    draft = await new_draft(client)
    line = (await add_line(client, draft["id"], rice)).json()["lines"][0]
    await client.post(f"{RECEIPTS}/{draft['id']}/post")
    base = f"{RECEIPTS}/{draft['id']}"
    attempts = [
        await client.patch(base, json={"note": "x"}),
        await add_line(client, draft["id"], rice),
        await client.patch(f"{base}/lines/{line['id']}", json={"qty": "1"}),
        await client.delete(f"{base}/lines/{line['id']}"),
        await client.delete(base),
        await client.post(f"{base}/post"),
    ]
    assert [(r.status_code, r.json()["code"]) for r in attempts] == [
        (409, "receipt.not_draft")
    ] * len(attempts)
    assert await on_hand(db_session, owner, rice) == Decimal("2.500")


async def test_reverse_returns_counter_document_and_restores_on_hand(client, owner, db_session):
    rice = await add_product(db_session, owner)
    draft = await new_draft(client)
    await add_line(client, draft["id"], rice, "4", 9000)
    await client.post(f"{RECEIPTS}/{draft['id']}/post")
    assert await on_hand(db_session, owner, rice) == Decimal("4.000")
    reversed_ = await client.post(f"{RECEIPTS}/{draft['id']}/reverse", json={"reason": "xato"})
    assert reversed_.status_code == 201, reversed_.text
    counter = reversed_.json()
    assert counter["reverses_id"] == draft["id"]
    assert counter["id"] != draft["id"]
    assert counter["status"] == "posted"
    assert [(x["product_id"], x["qty"]) for x in counter["lines"]] == [(rice, "4.000")]
    assert await on_hand(db_session, owner, rice) == Decimal("0.000")
    original = (await client.get(f"{RECEIPTS}/{draft['id']}")).json()
    assert (original["status"], original["reversed_by_id"]) == ("reversed", counter["id"])
    assert await last_cost(db_session, rice) == 9000
    again = await client.post(f"{RECEIPTS}/{draft['id']}/reverse", json={"reason": "yana"})
    assert (again.status_code, again.json()["code"]) == (409, "receipt.not_reversible")
    of_counter = await client.post(f"{RECEIPTS}/{counter['id']}/reverse", json={"reason": "z"})
    assert (of_counter.status_code, of_counter.json()["code"]) == (409, "receipt.not_reversible")
    audit = await audit_actions(db_session, "receipt.reverse")
    assert len(audit) == 1
    assert audit[0].entity_id == draft["id"]
    assert await on_hand(db_session, owner, rice) == Decimal("0.000")


async def test_reverse_of_a_draft_is_refused_and_reason_is_required(client, owner, db_session):
    rice = await add_product(db_session, owner)
    draft = await new_draft(client)
    await add_line(client, draft["id"], rice)
    refused = await client.post(f"{RECEIPTS}/{draft['id']}/reverse", json={"reason": "x"})
    assert (refused.status_code, refused.json()["code"]) == (409, "receipt.not_reversible")
    empty = await client.post(f"{RECEIPTS}/{draft['id']}/reverse", json={"reason": ""})
    assert empty.status_code == 422


async def test_delete_draft_is_204_then_404(client, owner, db_session):
    rice = await add_product(db_session, owner)
    draft = await new_draft(client)
    await add_line(client, draft["id"], rice)
    deleted = await client.delete(f"{RECEIPTS}/{draft['id']}")
    assert deleted.status_code == 204
    gone = await client.get(f"{RECEIPTS}/{draft['id']}")
    assert (gone.status_code, gone.json()["code"]) == (404, "receipt.not_found")
    assert len(await audit_actions(db_session, "receipt.delete")) == 1


async def test_list_filters_by_status_supplier_and_tashkent_date_range(client, owner, db_session):
    rice = await add_product(db_session, owner)
    supplier = (await client.post(SUPPLIERS, json={"name": "Ali Savdo"})).json()
    plain = await new_draft(client)
    from_ali = await new_draft(client, supplier_id=supplier["id"])
    await add_line(client, from_ali["id"], rice)
    await client.post(f"{RECEIPTS}/{from_ali['id']}/post")
    late_evening_utc = datetime(2026, 3, 1, 20, 30, tzinfo=UTC)
    await db_session.execute(
        update(ReceiptRow).where(ReceiptRow.id == plain["id"]).values(created_at=late_evening_utc)
    )
    await db_session.execute(
        update(ReceiptRow)
        .where(ReceiptRow.id == from_ali["id"])
        .values(created_at=datetime(2026, 3, 1, 10, 0, tzinfo=UTC))
    )

    async def ids(**params) -> list[str]:
        response = await client.get(RECEIPTS, params=params)
        assert response.status_code == 200, response.text
        return [r["id"] for r in response.json()["items"]]

    assert await ids() == [from_ali["id"], plain["id"]]
    assert await ids(status="draft") == [plain["id"]]
    assert await ids(status="posted") == [from_ali["id"]]
    assert await ids(supplier_id=supplier["id"]) == [from_ali["id"]]
    assert await ids(date_from="2026-03-02", date_to="2026-03-02") == [plain["id"]]
    assert await ids(date_from="2026-03-01", date_to="2026-03-01") == [from_ali["id"]]
    page = await client.get(RECEIPTS, params={"limit": 1})
    assert [r["id"] for r in page.json()["items"]] == [from_ali["id"]]
    rest = await ids(limit=1, cursor=page.json()["next_cursor"])
    assert rest == [plain["id"]]
    backwards = await client.get(
        RECEIPTS, params={"date_from": "2026-03-02", "date_to": "2026-03-01"}
    )
    assert (backwards.status_code, backwards.json()["code"]) == (
        422,
        "receipt.invalid_date_range",
    )
    bad_cursor = await client.get(RECEIPTS, params={"cursor": "abc"})
    assert (bad_cursor.status_code, bad_cursor.json()["code"]) == (422, "receipt.invalid_cursor")


async def test_picker_gets_403_on_every_route_family(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    some = str(uuid.uuid4())
    calls = [
        client.get(SUPPLIERS),
        client.post(SUPPLIERS, json={"name": "x"}),
        client.patch(f"{SUPPLIERS}/{some}", json={"name": "x"}),
        client.get(RECEIPTS),
        client.post(RECEIPTS, json={}),
        client.get(f"{RECEIPTS}/{some}"),
        client.patch(f"{RECEIPTS}/{some}", json={"note": "x"}),
        client.delete(f"{RECEIPTS}/{some}"),
        client.post(f"{RECEIPTS}/{some}/lines", json={}),
        client.patch(f"{RECEIPTS}/{some}/lines/{some}", json={}),
        client.delete(f"{RECEIPTS}/{some}/lines/{some}"),
        client.post(f"{RECEIPTS}/{some}/post"),
        client.post(f"{RECEIPTS}/{some}/reverse", json={"reason": "x"}),
    ]
    statuses = [(await call).status_code for call in calls]
    assert statuses == [403] * len(calls)


async def test_other_store_receipt_supplier_and_product_are_404(client, owner, db_session):
    other = StoreRow(id=new_id(), name="Boshqa", slug=f"other-{uuid.uuid4().hex[:8]}")
    db_session.add(other)
    await db_session.flush()
    foreign_product = await add_product(db_session, other.id, "Begona")
    foreign_supplier = SupplierRow(id=new_id(), store_id=other.id, name="Begona Savdo")
    foreign_receipt = ReceiptRow(id=new_id(), store_id=other.id, number=1, status="draft")
    db_session.add_all([foreign_supplier, foreign_receipt])
    await db_session.flush()
    listed = await client.get(SUPPLIERS)
    assert foreign_supplier.id not in [s["id"] for s in listed.json()["items"]]
    receipts = await client.get(RECEIPTS)
    assert foreign_receipt.id not in [r["id"] for r in receipts.json()["items"]]
    base = f"{RECEIPTS}/{foreign_receipt.id}"
    attempts = [
        (await client.patch(f"{SUPPLIERS}/{foreign_supplier.id}", json={"note": "x"}), "supplier"),
        (await client.get(base), "receipt"),
        (await client.patch(base, json={"note": "x"}), "receipt"),
        (await client.delete(base), "receipt"),
        (await client.post(f"{base}/post"), "receipt"),
        (await client.post(f"{base}/reverse", json={"reason": "x"}), "receipt"),
        (await add_line(client, foreign_receipt.id, foreign_product), "receipt"),
    ]
    assert [(r.status_code, r.json()["code"]) for r, _ in attempts] == [
        (404, f"{kind}.not_found") for _, kind in attempts
    ]
    mine = await new_draft(client)
    with_foreign_supplier = await client.post(RECEIPTS, json={"supplier_id": foreign_supplier.id})
    assert (with_foreign_supplier.status_code, with_foreign_supplier.json()["code"]) == (
        404,
        "supplier.not_found",
    )
    foreign_line = await add_line(client, mine["id"], foreign_product)
    assert (foreign_line.status_code, foreign_line.json()["code"]) == (
        404,
        "inventory.product_not_found",
    )


@pytest.mark.parametrize(
    "line",
    [
        {"qty": "0"},
        {"qty": "-1"},
        {"qty": "NaN"},
        {"qty": "Infinity"},
        {"qty": "abc"},
        {"qty": "1000000000"},
        {"unit_cost": -1},
        {"unit_cost": 2**53},
        {"unit_cost": "100"},
        {"unit_cost": 1.5},
        {"product_id": "not-a-uuid"},
        {"expiry_date": "31-01-2027"},
        {"extra": 1},
    ],
)
async def test_bad_line_input_is_422(client, owner, db_session, line):
    rice = await add_product(db_session, owner)
    draft = await new_draft(client)
    body = {"product_id": rice, "qty": "1", "unit_cost": 1000, **line}
    response = await client.post(f"{RECEIPTS}/{draft['id']}/lines", json=body)
    assert response.status_code == 422, response.text
    assert (await client.get(f"{RECEIPTS}/{draft['id']}")).json()["lines"] == []


async def test_max_safe_cost_is_accepted(client, owner, db_session):
    rice = await add_product(db_session, owner)
    draft = await new_draft(client)
    ok = await add_line(client, draft["id"], rice, "1", 2**53 - 1)
    assert ok.status_code == 201, ok.text
    assert ok.json()["total"] == 2**53 - 1


@pytest.mark.parametrize(
    "path",
    [
        f"{RECEIPTS}/not-a-uuid",
        f"{RECEIPTS}/{uuid.uuid4()}/lines/not-a-uuid",
        f"{SUPPLIERS}/not-a-uuid",
    ],
)
async def test_bad_uuid_in_path_is_422(client, owner, path):
    response = await client.patch(path, json={})
    assert response.status_code == 422


async def test_bad_uuid_filters_are_422(client, owner):
    assert (await client.get(RECEIPTS, params={"supplier_id": "x"})).status_code == 422
    assert (await client.get(RECEIPTS, params={"status": "lost"})).status_code == 422
    assert (await client.get(RECEIPTS, params={"limit": 0})).status_code == 422
    assert (await client.get(RECEIPTS, params={"date_from": "2026-13-01"})).status_code == 422


async def test_receipt_list_items_carry_line_count_and_half_so_m_totals(client, owner, db_session):
    rice = await add_product(db_session, owner, "Guruch")
    oil = await add_product(db_session, owner, "Yog")
    draft = await new_draft(client)
    assert (await add_line(client, draft["id"], rice, "0.005", 100)).status_code == 201
    assert (await add_line(client, draft["id"], oil, "0.015", 100)).status_code == 201
    detail = (await client.get(f"{RECEIPTS}/{draft['id']}")).json()
    item = (await client.get(RECEIPTS)).json()["items"][0]
    assert (item["line_count"], item["total"]) == (2, 3)
    assert (detail["line_count"], detail["total"]) == (2, 3)


async def test_inactive_supplier_and_archived_product_are_refused_with_409(
    client, owner, db_session
):
    rice = await add_product(db_session, owner, "Guruch")
    await db_session.execute(update(ProductRow).where(ProductRow.id == rice).values(active=False))
    supplier = (await client.post(SUPPLIERS, json={"name": "Sam Ulgurji"})).json()
    await client.patch(f"{SUPPLIERS}/{supplier['id']}", json={"active": False})
    refused = await client.post(RECEIPTS, json={"supplier_id": supplier["id"]})
    assert (refused.status_code, refused.json()["code"]) == (409, "supplier.inactive")
    draft = await new_draft(client)
    archived = await add_line(client, draft["id"], rice)
    assert (archived.status_code, archived.json()["code"]) == (409, "receipt.product_inactive")


async def test_draft_header_patch_is_audited_as_receipt_update(client, owner, db_session):
    draft = await new_draft(client)
    response = await client.patch(f"{RECEIPTS}/{draft['id']}", json={"note": "kech"})
    assert response.status_code == 200
    rows = await audit_actions(db_session, "receipt.update")
    assert [(r.before, r.after) for r in rows] == [
        ({"supplier_id": None, "note": None}, {"supplier_id": None, "note": "kech"})
    ]
