import uuid

import pytest

from app.core.accounts.entities import Role
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f106_stock_ledger_db import seed
from tests.integration.test_f107_receiving_api import add_product, on_hand
from tests.integration.test_f109_stocktake_db import build

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

URL = "/api/admin/stocktakes"


@pytest.fixture
async def owner(client, store_id):
    assert (await login(client)).status_code == 200
    return store_id


async def test_count_review_and_post_through_the_api(client, owner, db_session):
    rice = await add_product(db_session, owner)
    started = await client.post(URL, json={"scope": "all"})
    assert started.status_code == 201, started.text
    sid = started.json()["stocktake"]["id"]
    assert started.json()["lines"][0]["expected"] == "0.000"
    assert started.json()["lines"][0]["step"] == "0.001"
    assert isinstance(started.json()["lines"][0]["is_weighed"], bool)
    added = await client.post(f"{URL}/{sid}/lines/{rice}/add", json={"delta": "1"})
    assert (added.status_code, added.json()["counted"]) == (200, "1.000")
    put = await client.put(f"{URL}/{sid}/lines/{rice}", json={"counted": "3.5"})
    assert (put.json()["counted"], put.json()["difference"]) == ("3.500", "3.500")
    review = (await client.get(f"{URL}/{sid}")).json()
    assert review["summary"]["counted_lines"] == 1
    posted = await client.post(f"{URL}/{sid}/post")
    assert posted.json()["stocktake"]["status"] == "posted"
    assert str(await on_hand(db_session, owner, rice)) == "3.500"
    listed = (await client.get(URL)).json()
    assert [s["number"] for s in listed["items"]] == [1]
    again = await client.post(f"{URL}/{sid}/post")
    assert (again.status_code, again.json()["code"]) == (409, "stocktake.not_counting")


async def test_bad_inputs_are_rejected_at_the_edge(client, owner, db_session):
    rice = await add_product(db_session, owner)
    sid = (await client.post(URL, json={"scope": "all"})).json()["stocktake"]["id"]
    assert (
        await client.put(f"{URL}/{sid}/lines/{rice}", json={"counted": "-1"})
    ).status_code == 422
    assert (
        await client.put(f"{URL}/{sid}/lines/{rice}", json={"counted": "NaN"})
    ).status_code == 422
    assert (await client.get(f"{URL}/not-a-uuid")).status_code == 422
    assert (await client.get(f"{URL}?cursor=abc")).json()["code"] == "stocktake.invalid_cursor"
    assert (await client.get(f"{URL}/{uuid.uuid4()}")).json()["code"] == "stocktake.not_found"
    other = await client.post(f"{URL}/{sid}/lines/{uuid.uuid4()}/add", json={"delta": "1"})
    assert other.json()["code"] == "stocktake.product_out_of_scope"
    open_again = await client.post(URL, json={"scope": "all"})
    assert (open_again.status_code, open_again.json()["code"]) == (409, "stocktake.already_open")


async def test_picker_gets_403(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    assert (await login(client, "sam")).status_code == 200
    assert (await client.get(URL)).status_code == 403
    assert (await client.post(URL, json={"scope": "all"})).status_code == 403


async def test_list_items_carry_counted_and_total_lines(client, owner, db_session):
    rice = await add_product(db_session, owner)
    sid = (await client.post(URL, json={"scope": "all"})).json()["stocktake"]["id"]
    await client.put(f"{URL}/{sid}/lines/{rice}", json={"counted": "2"})
    item = (await client.get(URL)).json()["items"][0]
    assert (item["counted_lines"], item["total_lines"], item["category_name"]) == (1, 1, None)
    review = (await client.get(f"{URL}/{sid}")).json()
    assert "lines_without_cost" in review["summary"]


async def test_other_store_stocktake_is_404_for_get_put_and_post(client, owner, db_session):
    other_store, (product,) = await seed(db_session, 1)
    sid = (await build(db_session).start(other_store, None, "all")).stocktake.id
    responses = [
        await client.get(f"{URL}/{sid}"),
        await client.put(f"{URL}/{sid}/lines/{product}", json={"counted": "1"}),
        await client.post(f"{URL}/{sid}/post"),
    ]
    assert [(r.status_code, r.json()["code"]) for r in responses] == [
        (404, "stocktake.not_found")
    ] * 3
