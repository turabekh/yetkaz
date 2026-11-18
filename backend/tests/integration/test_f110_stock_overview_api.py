import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.core.accounts.entities import Role
from app.core.ids import new_id
from app.infra.db.models import ProductBarcodeRow, ProductRow, StoreRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f107_receiving_api import add_line, add_product, new_draft

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

STOCK = "/api/admin/stock"
ADJUSTMENTS = "/api/admin/stock/adjustments"
WRITEOFFS = "/api/admin/stock/writeoffs"
RECEIPTS = "/api/admin/receipts"


def history_url(product_id: str) -> str:
    return f"{STOCK}/{product_id}/movements"


@pytest.fixture
async def owner(client, store_id):
    response = await login(client)
    assert response.status_code == 200
    return store_id


async def adjust(client, product_id: str, qty: str, note: str = "x") -> None:
    response = await client.post(
        ADJUSTMENTS, json={"product_id": product_id, "qty": qty, "note": note}
    )
    assert response.status_code == 201, response.text


async def configure(db_session, product_id: str, **values) -> None:
    await db_session.execute(update(ProductRow).where(ProductRow.id == product_id).values(**values))
    await db_session.flush()


async def stock(client, **params) -> dict:
    response = await client.get(STOCK, params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
async def shelf(client, owner, db_session):
    names = {}
    names["anor"] = await add_product(db_session, owner, "Anor")
    names["banan"] = await add_product(db_session, owner, "Banan")
    names["choy"] = await add_product(db_session, owner, "Choy")
    names["dolma"] = await add_product(db_session, owner, "Dolma")
    names["ekin"] = await add_product(db_session, owner, "Ekin")
    names["fanta"] = await add_product(db_session, owner, "Fanta")
    await adjust(client, names["anor"], "10")
    await configure(db_session, names["anor"], last_cost=1000, shelf_location="A1")
    await adjust(client, names["banan"], "2")
    await configure(db_session, names["banan"], low_stock_threshold=Decimal("2"), last_cost=500)
    await adjust(client, names["choy"], "-1.5")
    await configure(db_session, names["choy"], last_cost=2000)
    await adjust(client, names["ekin"], "4.250")
    await configure(db_session, names["fanta"], active=False)
    for key, product_id in names.items():
        await configure(db_session, product_id, search_text=f"{key} {key}-ru")
    return names


async def test_stock_page_lists_active_products_with_levels_value_and_status(
    client, shelf, db_session
):
    body = await stock(client)
    assert [i["name_uz"] for i in body["items"]] == ["Anor", "Banan", "Choy", "Dolma", "Ekin"]
    anor = body["items"][0]
    assert anor == {
        "product_id": shelf["anor"],
        "name_uz": "Anor",
        "name_ru": "Anor-ru",
        "unit": "kg",
        "shelf_location": "A1",
        "on_hand": "10.000",
        "reserved": "0.000",
        "available": "10.000",
        "threshold": None,
        "effective_threshold": "0.000",
        "value": 10000,
        "status": "in",
    }
    by_name = {i["name_uz"]: i for i in body["items"]}
    assert (by_name["Banan"]["status"], by_name["Banan"]["threshold"]) == ("low", "2.000")
    assert (by_name["Choy"]["status"], by_name["Choy"]["value"]) == ("negative", None)
    assert (by_name["Dolma"]["on_hand"], by_name["Dolma"]["status"]) == ("0.000", "out")
    assert (by_name["Ekin"]["value"], by_name["Ekin"]["status"]) == (None, "in")
    assert body["next_cursor"] is None


async def test_stock_summary_counts_whole_store_and_sums_value_of_costed_stock(client, shelf):
    expected = {
        "products": 5,
        "low": 1,
        "out": 1,
        "negative": 1,
        "stock_value": 10000 + 1000,
        "products_without_cost": 2,
    }
    assert (await stock(client))["summary"] == expected
    assert (await stock(client, filter="low", q="zzz"))["summary"] == expected


async def test_stock_filters_low_out_negative_search_and_category_in_sql(client, shelf, db_session):
    async def names(**params) -> list[str]:
        return [i["name_uz"] for i in (await stock(client, **params))["items"]]

    assert await names(filter="low") == ["Banan"]
    assert await names(filter="out") == ["Dolma"]
    assert await names(filter="negative") == ["Choy"]
    assert await names(q="ana") == ["Banan"]
    assert await names(q="ANOR-RU") == ["Anor"]
    assert await names(category_id=str(uuid.uuid4())) == []


async def test_low_default_setting_is_used_when_product_has_no_threshold(client, shelf):
    response = await client.put("/api/admin/settings/inventory.low_default", json={"value": "5"})
    assert response.status_code == 200, response.text
    body = await stock(client, filter="low")
    assert [(i["name_uz"], i["effective_threshold"]) for i in body["items"]] == [
        ("Banan", "2.000"),
        ("Ekin", "5.000"),
    ]
    assert body["summary"]["low"] == 2


async def test_stock_pages_with_keyset_cursor_within_a_filter(client, shelf):
    first = await stock(client, limit=2)
    assert [i["name_uz"] for i in first["items"]] == ["Anor", "Banan"]
    second = await stock(client, limit=2, cursor=first["next_cursor"])
    assert [i["name_uz"] for i in second["items"]] == ["Choy", "Dolma"]
    third = await stock(client, limit=2, cursor=second["next_cursor"])
    assert ([i["name_uz"] for i in third["items"]], third["next_cursor"]) == (["Ekin"], None)
    instock = await stock(client, filter="out", limit=1)
    assert instock["next_cursor"] is None


@pytest.mark.parametrize(
    "params",
    [
        {"filter": "in"},
        {"cursor": "abc"},
        {"category_id": "x"},
        {"limit": 0},
        {"limit": 201},
        {"q": "x" * 101},
    ],
)
async def test_bad_stock_params_are_422(client, owner, params):
    assert (await client.get(STOCK, params=params)).status_code == 422


async def test_history_is_newest_first_with_exact_running_balance_across_pages(
    client, owner, db_session, clock
):
    rice = await add_product(db_session, owner)
    for qty in ["5", "-1.5", "2.25", "-0.75", "10"]:
        await adjust(client, rice, qty)
    first = await client.get(history_url(rice), params={"limit": 2})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["product"] == {
        "id": rice,
        "name_uz": "Guruch",
        "name_ru": "Guruch-ru",
        "unit": "kg",
        "on_hand": "15.000",
    }
    rest = (await client.get(history_url(rice), params={"cursor": body["next_cursor"]})).json()
    rows = body["items"] + rest["items"]
    assert [(r["qty"], r["balance_after"]) for r in rows] == [
        ("10.000", "15.000"),
        ("-0.750", "5.000"),
        ("2.250", "5.750"),
        ("-1.500", "3.500"),
        ("5.000", "5.000"),
    ]
    assert rest["next_cursor"] is None


async def test_movements_in_one_transaction_keep_insert_order(client, owner, db_session):
    rice = await add_product(db_session, owner, "Guruch")
    flour = await add_product(db_session, owner, "Un")
    draft = await new_draft(client)
    await add_line(client, draft["id"], rice, "1", 1000)
    await add_line(client, draft["id"], flour, "2", 1000)
    await add_line(client, draft["id"], rice, "3", 1000)
    assert (await client.post(f"{RECEIPTS}/{draft['id']}/post")).status_code == 200
    rows = (await client.get(history_url(rice))).json()["items"]
    assert [(r["qty"], r["balance_after"]) for r in rows] == [
        ("3.000", "4.000"),
        ("1.000", "1.000"),
    ]


async def test_history_items_carry_type_user_and_document_link(client, owner, db_session):
    rice = await add_product(db_session, owner)
    draft = await new_draft(client)
    await add_line(client, draft["id"], rice, "4", 9000, expiry_date="2027-01-31")
    await client.post(f"{RECEIPTS}/{draft['id']}/post")
    reversed_ = await client.post(f"{RECEIPTS}/{draft['id']}/reverse", json={"reason": "xato"})
    counter = reversed_.json()
    await adjust(client, rice, "3", "topildi")
    lost = await client.post(WRITEOFFS, json={"product_id": rice, "qty": "1", "reason": "lost"})
    writeoff_id = lost.json()["document"]["id"]
    items = (await client.get(history_url(rice))).json()["items"]
    assert [(i["type"], i["document"]["kind"]) for i in items] == [
        ("writeoff", "writeoff"),
        ("adjust", "adjustment"),
        ("adjust", "receipt_reversal"),
        ("receipt", "receipt"),
    ]
    receipt = items[3]
    assert receipt["document"] == {
        "kind": "receipt",
        "id": draft["id"],
        "label": f"Receipt #{draft['number']}",
        "link": f"/admin/receipts/{draft['id']}",
        "number": draft["number"],
        "ref_type": "receipt",
    }
    assert (receipt["unit_cost"], receipt["expiry_date"]) == (9000, "2027-01-31")
    assert items[2]["document"] == {
        "kind": "receipt_reversal",
        "id": counter["id"],
        "label": f"Receipt reversal #{counter['number']}",
        "link": f"/admin/receipts/{counter['id']}",
        "number": counter["number"],
        "ref_type": "receipt_reversal",
    }
    assert items[1]["note"] == "topildi"
    assert items[0]["document"] == {
        "kind": "writeoff",
        "id": writeoff_id,
        "label": "Write-off",
        "link": None,
        "number": None,
        "ref_type": "writeoff",
    }
    assert all(i["user"] and i["user"]["id"] and i["user"]["username"] for i in items)


async def test_history_of_product_never_moved_is_empty_with_zero_on_hand(client, owner, db_session):
    rice = await add_product(db_session, owner)
    body = (await client.get(history_url(rice))).json()
    assert (body["product"]["on_hand"], body["items"], body["next_cursor"]) == ("0.000", [], None)


async def test_history_of_other_store_or_unknown_product_is_404(client, owner, db_session):
    other = StoreRow(id=new_id(), name="Boshqa", slug=f"other-{uuid.uuid4().hex[:8]}")
    db_session.add(other)
    await db_session.flush()
    foreign = await add_product(db_session, other.id, "Begona")
    for product_id in [foreign, str(uuid.uuid4())]:
        response = await client.get(history_url(product_id))
        assert (response.status_code, response.json()["code"]) == (
            404,
            "inventory.product_not_found",
        )
    assert (await client.get(history_url("nope"))).status_code == 422
    for cursor in ["0", "abc", str(2**53)]:
        response = await client.get(history_url(foreign), params={"cursor": cursor})
        assert response.status_code == 422


async def test_other_store_products_never_appear_on_the_stock_page(client, owner, db_session):
    other = StoreRow(id=new_id(), name="Boshqa", slug=f"other-{uuid.uuid4().hex[:8]}")
    db_session.add(other)
    await db_session.flush()
    await add_product(db_session, other.id, "Begona")
    body = await stock(client)
    assert "Begona" not in [i["name_uz"] for i in body["items"]]


async def test_stock_routes_are_403_for_a_picker(client, store_id, db_session):
    rice = await add_product(db_session, store_id)
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    assert (await client.get(STOCK)).status_code == 403
    assert (await client.get(history_url(rice))).status_code == 403


async def test_history_user_is_the_actor_who_posted(client, owner, db_session, clock):
    rice = await add_product(db_session, owner)
    clock.advance(timedelta(seconds=1))
    await adjust(client, rice, "1")
    item = (await client.get(history_url(rice))).json()["items"][0]
    assert item["user"]["id"] is not None
    assert item["user"]["username"] == "zara"


async def test_stock_cursor_after_a_200_character_cyrillic_name_pages_on(client, owner, db_session):
    long_name = ("Ж" + chr(0x2018)) * 100
    first_id = await add_product(db_session, owner, "Ж")
    await configure(db_session, first_id, name_uz=long_name)
    second_id = await add_product(db_session, owner, "Я")
    first = await stock(client, limit=1)
    assert [i["product_id"] for i in first["items"]] == [first_id]
    assert len(first["next_cursor"]) > 600
    second = await stock(client, limit=1, cursor=first["next_cursor"])
    assert ([i["product_id"] for i in second["items"]], second["next_cursor"]) == (
        [second_id],
        None,
    )


async def test_stock_search_also_matches_an_exact_barcode(client, shelf, owner, db_session):
    db_session.add(
        ProductBarcodeRow(id=new_id(), store_id=owner, product_id=shelf["dolma"], code="4780001")
    )
    await db_session.flush()
    assert [i["name_uz"] for i in (await stock(client, q="4780001"))["items"]] == ["Dolma"]
    assert (await stock(client, q="478000"))["items"] == []
