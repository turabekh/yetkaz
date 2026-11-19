import statistics
import time
from decimal import Decimal

import pytest
from sqlalchemy import insert, select, text

from app.core.catalog.search import normalise_search_text
from app.core.catalog.seeding import CatalogSeeder
from app.core.ids import new_id
from app.infra.db.models import ProductRow
from app.infra.db.repos.catalog import SqlCategoryRepo, SqlProductRepo
from app.seed import load_demo_catalog
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f204_catalog_api import CARD_KEYS, STOCK_KEYS, receive, set_setting

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

SEARCH = "/api/catalog/search"
OLD_POTATO_RU = (
    "\u0421\u0442\u0430\u0440\u044b\u0439 \u043a\u0430\u0440\u0442\u043e\u0444\u0435\u043b\u044c"
)


async def product_ids(db_session, store_id):
    rows = await db_session.execute(
        select(ProductRow.name_uz, ProductRow.id).where(ProductRow.store_id == store_id)
    )
    return dict(rows.all())


@pytest.fixture
async def catalog(application, db_session, store_id):
    seeder = CatalogSeeder(SqlCategoryRepo(db_session), SqlProductRepo(db_session))
    await seeder.seed(store_id, load_demo_catalog())
    db_session.add(
        ProductRow(
            id=new_id(),
            store_id=store_id,
            name_uz="Kola 1,5 l",
            name_ru="\u041a\u043e\u043b\u0430 1,5 \u043b",
            unit="piece",
            step=Decimal("1"),
            price=14000,
            search_text=normalise_search_text(
                "Kola 1,5 l", "\u041a\u043e\u043b\u0430 1,5 \u043b", "gazli ichimlik"
            ),
        )
    )
    db_session.add(
        ProductRow(
            id=new_id(),
            store_id=store_id,
            name_uz="Eski kartoshka",
            name_ru=OLD_POTATO_RU,
            unit="kg",
            step=Decimal("1"),
            price=1000,
            active=False,
            search_text=normalise_search_text(
                "Eski kartoshka",
                OLD_POTATO_RU,
            ),
        )
    )
    await db_session.flush()
    ids = await product_ids(db_session, store_id)
    for name in ("Kartoshka", "Shakar", "Mol go\u02bbshti", "Obi non"):
        await receive(application, db_session, store_id, ids[name], "20")
    return ids


async def names(client, q, **params):
    response = await client.get(SEARCH, params={"q": q, **params})
    assert response.status_code == 200, response.text
    return [item["name_uz"] for item in response.json()["items"]]


TOP_RESULT_CASES = [
    ("exact name", "Kartoshka", "Kartoshka"),
    ("partial word", "kartosh", "Kartoshka"),
    ("alias", "gazli", "Kola 1,5 l"),
    ("cyrillic name", "\u0441\u0430\u0445\u0430\u0440", "Shakar"),
    ("cyrillic partial", "\u043a\u0430\u0440\u0442\u043e\u0444", "Kartoshka"),
    ("missing apostrophe", "mol goshti", "Mol go\u02bbshti"),
    ("plain apostrophe", "mol go'shti", "Mol go\u02bbshti"),
    ("backtick apostrophe", "mol go`shti", "Mol go\u02bbshti"),
    ("right quote apostrophe", "mol go\u2019shti", "Mol go\u02bbshti"),
    ("modifier apostrophe", "mol go\u02bcshti", "Mol go\u02bbshti"),
    ("typo dropped letter", "kartoska", "Kartoshka"),
    ("typo in tomato", "pomidr", "Pomidor"),
    ("multi word", "qora choy", "Qora choy 100 g"),
    ("upper case", "OBI NON", "Obi non"),
]


@pytest.mark.parametrize(
    ("case", "q", "expected"), TOP_RESULT_CASES, ids=[c[0] for c in TOP_RESULT_CASES]
)
async def test_search_query_table_returns_expected_top_result(client, catalog, case, q, expected):
    found = await names(client, q)
    assert found, case
    assert found[0] == expected, (case, found)


async def test_swapped_letter_typo_finds_shakar_first(client, catalog):
    assert (await names(client, "shakra"))[0] == "Shakar"


async def test_missing_apostrophe_finds_all_meat_products(client, catalog):
    found = await names(client, "goshti")
    assert {"Mol go\u02bbshti", "Qo\u02bby go\u02bbshti", "Tovuq go\u02bbshti"} <= set(found[:3])


@pytest.mark.parametrize("q", ["", " ", "k", " o ", "'", "o%", "a.", "a-"])
async def test_short_query_is_empty_result_not_error(client, catalog, q):
    response = await client.get(SEARCH, params={"q": q})
    assert response.status_code == 200
    assert response.json()["items"] == []


async def test_response_has_normalised_query_and_cards_without_stock_numbers(client, catalog):
    response = await client.get(SEARCH, params={"q": "  Mol  GO'SHTI "})
    body = response.json()
    assert set(body) == {"items", "query"}
    assert body["query"] == "mol go\u02bbshti"
    for item in body["items"]:
        assert set(item) == CARD_KEYS
        assert not STOCK_KEYS & set(item)
    assert body["items"][0]["availability"] == "in"


async def test_inactive_products_are_excluded(client, catalog):
    assert "Eski kartoshka" not in await names(client, "kartoshka")


async def test_available_products_rank_before_out_of_stock_on_equal_match(client, catalog):
    found = await names(client, "non")
    assert found.index("Obi non") < found.index("Patir non")


async def test_out_of_stock_hidden_when_setting_is_off(
    application, client, db_session, store_id, catalog
):
    await set_setting(application, db_session, store_id, "catalog.show_out_of_stock", False)
    found = await names(client, "non")
    assert found == ["Obi non"]


async def test_limit_caps_results_and_out_of_range_limit_is_422(client, catalog):
    assert len(await names(client, "a", limit=1)) == 0
    assert len(await names(client, "sut", limit=2)) == 2
    for bad in (0, 31, "x"):
        assert (await client.get(SEARCH, params={"q": "sut", "limit": bad})).status_code == 422


async def test_overlong_query_is_rejected(client, catalog):
    response = await client.get(SEARCH, params={"q": "a" * 101})
    assert response.status_code == 422
    assert response.json()["code"] == "catalog.search_query_too_long"
    assert (await client.get(SEARCH, params={"q": "a" * 201})).status_code == 422


async def test_like_wildcards_in_query_are_literal(client, catalog):
    assert await names(client, "%%") == []
    assert await names(client, "__") == []


async def test_rate_limit_returns_429_too_many_searches(
    application, client, db_session, store_id, catalog
):
    await set_setting(application, db_session, store_id, "catalog.search_max_per_minute", 3)
    for _ in range(3):
        assert (await client.get(SEARCH, params={"q": "non"})).status_code == 200
    blocked = await client.get(SEARCH, params={"q": "non"})
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "catalog.too_many_searches"
    assert (await client.get("/api/catalog/home")).status_code == 200


async def test_search_throttle_does_not_touch_sign_in_throttle(
    application, client, db_session, store_id, catalog
):
    await set_setting(application, db_session, store_id, "catalog.search_max_per_minute", 1)
    await client.get(SEARCH, params={"q": "non"})
    assert (await client.get(SEARCH, params={"q": "non"})).status_code == 429
    login = await client.post(
        "/api/auth/login", json={"username": "zara", "password": f007.PASSWORD}
    )
    assert login.status_code == 200


QUERIES = [
    "kartoshka",
    "kartoska",
    "sut",
    "goshti",
    "mol go'shti",
    "\u0441\u0430\u0445\u0430\u0440",
    "non",
    "olma",
    "choy",
    "guruch",
    "sovun",
    "pomidr",
    "tuxum",
    "\u043c\u044f\u0441\u043e",
    "kola",
    "qatiq",
    "un",
    "piyoz",
    "makaron",
    "generated 17",
]


async def test_search_stays_under_a_second_with_2000_extra_products(
    application, db_session, store_id, catalog
):
    await db_session.execute(
        insert(ProductRow),
        [
            {
                "id": new_id(),
                "store_id": store_id,
                "name_uz": f"Generated mahsulot {n}",
                "name_ru": f"\u0422\u043e\u0432\u0430\u0440 {n}",
                "unit": "piece",
                "step": Decimal("1"),
                "price": 1000 + n,
                "search_text": normalise_search_text(
                    f"Generated mahsulot {n}", f"\u0422\u043e\u0432\u0430\u0440 {n}"
                ),
            }
            for n in range(2000)
        ],
    )
    await db_session.flush()
    await db_session.execute(select(1).where(ProductRow.store_id == store_id))
    await db_session.execute(text("ANALYZE products"))
    search = application.state.customer_search(db_session)
    await search.search("warm up", ip="198.51.100.1")
    timings = []
    for q in QUERIES:
        started = time.perf_counter()
        await search.search(q, ip="198.51.100.1")
        timings.append(time.perf_counter() - started)
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < 1.0, f"search p95={p95 * 1000:.1f}ms max={max(timings) * 1000:.1f}ms"


async def test_search_p95_under_300ms_on_the_seed_catalog(application, db_session, catalog):
    search = application.state.customer_search(db_session)
    await search.search("warm up", ip="198.51.100.2")
    timings = []
    for q in QUERIES:
        started = time.perf_counter()
        await search.search(q, ip="198.51.100.2")
        timings.append(time.perf_counter() - started)
    p95 = statistics.quantiles(timings, n=20)[-1]
    assert p95 < 0.3, f"search p95={p95 * 1000:.1f}ms max={max(timings) * 1000:.1f}ms"
