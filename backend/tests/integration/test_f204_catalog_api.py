from decimal import Decimal

import pytest
from sqlalchemy import event

from app.core.ids import new_id
from app.core.inventory.entities import MovementDraft, MovementType, ReservationLine
from app.infra.db.models import ProductPhotoRow, ProductRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import login
from tests.integration.test_f102_products_api import add_category

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

HOME = "/api/catalog/home"
CARD_KEYS = {
    "id",
    "name_uz",
    "name_ru",
    "unit",
    "step",
    "is_weighed",
    "price",
    "availability",
    "photo",
}
STOCK_KEYS = {"on_hand", "reserved", "available", "last_cost", "threshold", "low_stock_threshold"}


def shelf_url(category_id: str) -> str:
    return f"/api/catalog/categories/{category_id}/products"


async def add_product(db_session, store_id, name, category_id, active=True, threshold=None):
    product_id = new_id()
    db_session.add(
        ProductRow(
            id=product_id,
            store_id=store_id,
            category_id=category_id,
            name_uz=name,
            name_ru=f"{name}-ru",
            unit="kg",
            step=Decimal("0.250"),
            is_weighed=True,
            price=12000,
            last_cost=9000,
            active=active,
            low_stock_threshold=threshold,
        )
    )
    await db_session.flush()
    return product_id


async def add_photo(db_session, store_id, product_id, sort=0):
    photo_id = new_id()
    db_session.add(
        ProductPhotoRow(
            id=photo_id,
            store_id=store_id,
            product_id=product_id,
            full_key=f"{photo_id}-full",
            thumb_key=f"{photo_id}-thumb",
            width=10,
            height=10,
            sort=sort,
        )
    )
    await db_session.flush()
    return photo_id


async def receive(application, db_session, store_id, product_id, qty):
    inventory = application.state.inventory_service(db_session)
    await inventory.post(
        store_id, [MovementDraft(product_id, Decimal(qty), MovementType.RECEIPT, "test")]
    )


async def set_setting(application, db_session, store_id, key, value):
    await application.state.settings_service(db_session).set(key, value, store_id)


@pytest.fixture
async def shop(application, db_session, store_id):
    food = await add_category(db_session, store_id, "Oziq")
    dairy = await add_category(db_session, store_id, "Sut", food)
    await add_category(db_session, store_id, "Bo'sh")
    await set_setting(application, db_session, store_id, "inventory.low_default", "2")
    ids = {}
    for name, category, qty in (
        ("Olma", food, "10"),
        ("Anor", food, "1"),
        ("Banan", food, None),
        ("Qatiq", dairy, "5"),
    ):
        ids[name] = await add_product(db_session, store_id, name, category)
        if qty:
            await receive(application, db_session, store_id, ids[name], qty)
    ids["Eski"] = await add_product(db_session, store_id, "Eski", food, active=False)
    await receive(application, db_session, store_id, ids["Eski"], "5")
    return {"food": food, "dairy": dairy, **ids}


async def test_anonymous_guest_gets_home_with_store_name_and_top_level_categories(client, shop):
    response = await client.get(HOME)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, max-age=30"
    body = response.json()
    assert body["store"] == {"name": "Yetkaz"}
    assert body["categories"] == [
        {
            "id": shop["food"],
            "name_uz": "Oziq",
            "name_ru": "Oziq-ru",
            "photo": None,
            "product_count": 4,
        }
    ]


async def test_home_uses_store_name_setting(application, client, db_session, store_id, shop):
    await set_setting(application, db_session, store_id, "store.name", "Ali market")
    assert (await client.get(HOME)).json()["store"] == {"name": "Ali market"}


async def test_category_tile_photo_is_first_active_product_photo_in_subtree(
    client, db_session, store_id, shop
):
    await add_photo(db_session, store_id, shop["Eski"])
    photo_id = await add_photo(db_session, store_id, shop["Qatiq"])
    tile = (await client.get(HOME)).json()["categories"][0]
    assert tile["photo"] == {"thumb_url": f"/api/files/products/{photo_id}/thumb"}
    own = await add_photo(db_session, store_id, shop["Olma"])
    tile = (await client.get(HOME)).json()["categories"][0]
    assert tile["photo"] == {"thumb_url": f"/api/files/products/{own}/thumb"}


async def test_category_view_has_children_and_breadcrumbs(client, shop):
    response = await client.get(f"/api/catalog/categories/{shop['dairy']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["category"] == {
        "id": shop["dairy"],
        "name_uz": "Sut",
        "name_ru": "Sut-ru",
        "parent_id": shop["food"],
    }
    assert body["children"] == []
    assert [c["id"] for c in body["breadcrumbs"]] == [shop["food"], shop["dairy"]]
    top = (await client.get(f"/api/catalog/categories/{shop['food']}")).json()
    assert [c["id"] for c in top["children"]] == [shop["dairy"]]
    assert top["children"][0]["product_count"] == 1


@pytest.mark.parametrize(
    "path",
    [
        "/api/catalog/categories/{id}",
        "/api/catalog/categories/{id}/products",
    ],
)
async def test_missing_category_is_404_catalog_category_not_found(client, shop, path):
    response = await client.get(path.format(id=new_id()))
    assert response.status_code == 404
    assert response.json()["code"] == "catalog.category_not_found"


async def test_garbage_ids_are_rejected_before_any_query(client, shop):
    assert (await client.get("/api/catalog/categories/nope")).status_code == 422
    assert (await client.get("/api/catalog/products/nope")).status_code == 422


async def test_shelf_includes_descendants_orders_available_first_and_hides_inactive(client, shop):
    response = await client.get(shelf_url(shop["food"]))
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert [(i["name_uz"], i["availability"]) for i in items] == [
        ("Olma", "in"),
        ("Qatiq", "in"),
        ("Anor", "low"),
        ("Banan", "out"),
    ]
    assert response.json()["next_cursor"] is None


async def test_cards_never_carry_stock_numbers(client, shop):
    items = (await client.get(shelf_url(shop["food"]))).json()["items"]
    for item in items:
        assert set(item) == CARD_KEYS
        assert not STOCK_KEYS & set(item)
    assert items[0] == {
        "id": shop["Olma"],
        "name_uz": "Olma",
        "name_ru": "Olma-ru",
        "unit": "kg",
        "step": "0.250",
        "is_weighed": True,
        "price": 12000,
        "availability": "in",
        "photo": None,
    }
    detail = (await client.get(f"/api/catalog/products/{shop['Olma']}")).json()["product"]
    assert set(detail) == CARD_KEYS | {"photos", "breadcrumbs"}
    assert not STOCK_KEYS & set(detail)


async def test_product_threshold_overrides_low_default_and_reservations_count(
    application, client, db_session, store_id, shop
):
    pear = await add_product(db_session, store_id, "Nok", shop["dairy"], threshold=Decimal("8"))
    await receive(application, db_session, store_id, pear, "6")
    inventory = application.state.inventory_service(db_session)
    await inventory.reserve(
        store_id, "order", new_id(), [ReservationLine(shop["Qatiq"], Decimal("5"))]
    )
    items = (await client.get(shelf_url(shop["dairy"]))).json()["items"]
    assert [(i["name_uz"], i["availability"]) for i in items] == [("Nok", "low"), ("Qatiq", "out")]


async def test_out_of_stock_products_hidden_when_setting_is_off(
    application, client, db_session, store_id, shop
):
    await set_setting(application, db_session, store_id, "catalog.show_out_of_stock", False)
    names = [i["name_uz"] for i in (await client.get(shelf_url(shop["food"]))).json()["items"]]
    assert names == ["Olma", "Qatiq", "Anor"]


async def test_cursor_paging_walks_every_product_once(client, shop):
    seen, cursor = [], None
    for _ in range(5):
        params = {"limit": 1} | ({"cursor": cursor} if cursor else {})
        body = (await client.get(shelf_url(shop["food"]), params=params)).json()
        seen.extend(i["name_uz"] for i in body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert seen == ["Olma", "Qatiq", "Anor", "Banan"]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 61}, {"cursor": "x" * 1025}])
async def test_out_of_range_paging_params_are_422(client, shop, params):
    assert (await client.get(shelf_url(shop["food"]), params=params)).status_code == 422


async def test_tampered_cursor_is_catalog_cursor_invalid(client, shop):
    response = await client.get(shelf_url(shop["food"]), params={"cursor": "bm9wZQ"})
    assert response.status_code == 422
    assert response.json()["code"] == "catalog.cursor_invalid"


async def test_product_detail_has_photos_and_breadcrumbs(client, db_session, store_id, shop):
    second = await add_photo(db_session, store_id, shop["Qatiq"], sort=1)
    first = await add_photo(db_session, store_id, shop["Qatiq"], sort=0)
    response = await client.get(f"/api/catalog/products/{shop['Qatiq']}")
    assert response.status_code == 200, response.text
    product = response.json()["product"]
    assert product["photo"] == {
        "thumb_url": f"/api/files/products/{first}/thumb",
        "full_url": f"/api/files/products/{first}/full",
    }
    assert [p["full_url"] for p in product["photos"]] == [
        f"/api/files/products/{first}/full",
        f"/api/files/products/{second}/full",
    ]
    assert [c["id"] for c in product["breadcrumbs"]] == [shop["food"], shop["dairy"]]


@pytest.mark.parametrize("which", ["Eski", "missing"])
async def test_inactive_or_missing_product_is_404(client, shop, which):
    product_id = shop.get(which) or new_id()
    response = await client.get(f"/api/catalog/products/{product_id}")
    assert response.status_code == 404
    assert response.json()["code"] == "catalog.product_not_found"


async def test_signed_in_staff_session_also_works(client, shop):
    assert (await login(client)).status_code == 200
    assert (await client.get(HOME)).status_code == 200


async def test_shelf_query_count_does_not_grow_with_products(
    application, client, db_session, store_id, shop
):
    statements = []

    def count(*_args):
        statements.append(1)

    engine = db_session.bind.engine.sync_engine
    event.listen(engine, "before_cursor_execute", count)
    try:
        await client.get(shelf_url(shop["food"]))
        few = len(statements)
        for index in range(10):
            await add_product(db_session, store_id, f"Yangi {index}", shop["food"])
        statements.clear()
        await client.get(shelf_url(shop["food"]))
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(statements) == few
    assert 0 < few <= 10
