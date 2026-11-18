import uuid

import pytest

from app.core.accounts.entities import Role
from app.core.ids import new_id
from app.infra.db.models import ProductRow, StoreRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f102_products_api import create

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

SEARCH = "/api/staff/products"


@pytest.fixture
async def owner(client, store_id):
    assert (await login(client)).status_code == 200
    return store_id


@pytest.mark.parametrize("role", [Role.CASHIER, Role.PICKER])
async def test_cashier_and_picker_search_active_products_ordered_by_name(
    client, owner, db_session, role
):
    sut = await create(client, "Sut")
    non = await create(client, "Non", barcodes=["0042"])
    await add_user(db_session, owner, "sam", [role])
    assert (await login(client, "sam")).status_code == 200
    response = await client.get(SEARCH)
    assert response.status_code == 200, response.text
    assert [p["id"] for p in response.json()["items"]] == [non["id"], sut["id"]]
    assert response.json()["items"][0] == {
        "id": non["id"],
        "name_uz": "Non",
        "name_ru": "Non-ru",
        "unit": "piece",
        "step": "1.000",
        "is_weighed": False,
        "price": 4000,
        "active": True,
        "photo": None,
    }


async def test_inactive_products_are_excluded(client, owner):
    active = await create(client, "Non")
    await create(client, "Non eski", active=False)
    items = (await client.get(SEARCH, params={"q": "non"})).json()["items"]
    assert [p["id"] for p in items] == [active["id"]]


async def test_exact_barcode_finds_the_product(client, owner):
    await create(client, "Sut")
    non = await create(client, "Non", barcodes=["4780000000024"])
    items = (await client.get(SEARCH, params={"q": "4780000000024"})).json()["items"]
    assert [p["id"] for p in items] == [non["id"]]


@pytest.mark.parametrize(
    "variant", ["o'rik", "O`RIK", "o" + chr(0x02BB) + "r", "o" + chr(0x2019) + "rik"]
)
async def test_apostrophe_variants_match_the_same_product(client, owner, variant):
    await create(client, "Non")
    orik = await create(client, "O" + chr(0x02BB) + "rik quruq")
    items = (await client.get(SEARCH, params={"q": variant})).json()["items"]
    assert [p["id"] for p in items] == [orik["id"]]


async def test_limit_caps_the_number_of_items(client, owner):
    for name in ("Anor", "Banan", "Olma"):
        await create(client, name)
    items = (await client.get(SEARCH, params={"limit": 2})).json()["items"]
    assert [p["name_uz"] for p in items] == ["Anor", "Banan"]


@pytest.mark.parametrize("limit", ["0", "51", "-1", "abc", str(2**53)])
async def test_out_of_bounds_limit_is_rejected_with_422(client, owner, limit):
    assert (await client.get(SEARCH, params={"limit": limit})).status_code == 422


async def test_too_long_query_is_rejected_with_422(client, owner):
    assert (await client.get(SEARCH, params={"q": "a" * 201})).status_code == 422


async def test_anonymous_search_gets_401(client, store_id):
    assert (await client.get(SEARCH)).status_code == 401


async def test_other_store_products_are_not_returned(client, owner, db_session):
    other = StoreRow(id=new_id(), name="Boshqa", slug=f"other-{uuid.uuid4().hex[:8]}")
    db_session.add(other)
    await db_session.flush()
    db_session.add(
        ProductRow(
            id=new_id(),
            store_id=other.id,
            name_uz="Non begona",
            name_ru="Хлеб",
            unit="piece",
            step=1,
            is_weighed=False,
            price=1,
            track_expiry=False,
            active=True,
            search_text="non begona",
        )
    )
    await db_session.flush()
    mine = await create(client, "Non")
    items = (await client.get(SEARCH, params={"q": "non"})).json()["items"]
    assert [p["id"] for p in items] == [mine["id"]]
