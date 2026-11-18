from decimal import Decimal

import pytest

from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.catalog.entities import AliasSource, Category, ProductAlias, Unit
from app.core.catalog.errors import (
    ProductAliasInvalid,
    ProductCategoryNotFound,
    ProductFieldInvalid,
    ProductNameInvalid,
    ProductNameTaken,
    ProductNotFound,
    ProductPriceInvalid,
    ProductShelfInvalid,
    ProductStepInvalid,
    ProductThresholdInvalid,
    ProductUnitInvalid,
    ProductWeighedUnit,
)
from app.core.catalog.fakes import (
    InMemoryCategoryRepo,
    InMemoryProductAliasRepo,
    InMemoryProductBarcodeRepo,
    InMemoryProductRepo,
)
from app.core.catalog.products import ProductService
from app.core.clock import FixedClock
from app.core.ids import new_id

STORE = new_id()


class World:
    def __init__(self) -> None:
        self.products = InMemoryProductRepo()
        self.aliases = InMemoryProductAliasRepo()
        self.categories = InMemoryCategoryRepo()
        self.audit_repo = InMemoryAuditRepo()
        self.service = ProductService(
            self.products,
            self.aliases,
            self.categories,
            AuditService(self.audit_repo, FixedClock()),
            InMemoryProductBarcodeRepo(),
        )

    async def add(self, name: str = "Non", **extra):
        data = {"name_uz": name, "name_ru": f"{name}-ru", "unit": "piece", "price": 4000, **extra}
        return await self.service.create(STORE, data)

    async def category(self, name: str, parent_id: str | None = None) -> Category:
        category = Category(new_id(), STORE, name, f"{name}-ru", parent_id)
        await self.categories.add(category)
        return category

    def entries(self, action: str):
        return [e for e in self.audit_repo.rows if e.action == action]


@pytest.fixture
def world() -> World:
    return World()


async def test_create_stores_every_field_with_three_place_quantities(world):
    shelf = await world.category("Sut")
    detail = await world.add(
        "Pishloq",
        unit="kg",
        step="0.25",
        is_weighed=True,
        price=85000,
        category_id=shelf.id,
        shelf_location="  A-3 ",
        track_expiry=True,
        low_stock_threshold=Decimal("2.5"),
        active=False,
    )
    product = detail.product
    assert (product.unit, product.step, product.is_weighed, product.price) == (
        Unit.KG,
        Decimal("0.250"),
        True,
        85000,
    )
    assert (product.shelf_location, product.low_stock_threshold) == ("A-3", Decimal("2.500"))
    assert (product.track_expiry, product.active, product.category_id) == (True, False, shelf.id)
    assert world.entries("product.create")[0].after["price"] == 85000


async def test_names_are_trimmed_and_both_required(world):
    detail = await world.add("  Qora   non ")
    assert detail.product.name_uz == "Qora non"
    with pytest.raises(ProductNameInvalid):
        await world.service.create(
            STORE, {"name_uz": "x", "name_ru": "   ", "unit": "piece", "price": 1}
        )
    with pytest.raises(ProductFieldInvalid):
        await world.service.create(STORE, {"name_uz": "x", "unit": "piece", "price": 1})


@pytest.mark.parametrize(
    ("extra", "error"),
    [
        ({"unit": "box"}, ProductUnitInvalid),
        ({"step": "0"}, ProductStepInvalid),
        ({"step": "-1"}, ProductStepInvalid),
        ({"step": "0.0005"}, ProductStepInvalid),
        ({"step": 0.5}, ProductStepInvalid),
        ({"step": "NaN"}, ProductStepInvalid),
        ({"is_weighed": True}, ProductWeighedUnit),
        ({"unit": "pack", "is_weighed": True}, ProductWeighedUnit),
        ({"price": -1}, ProductPriceInvalid),
        ({"price": 10.5}, ProductPriceInvalid),
        ({"price": "100"}, ProductPriceInvalid),
        ({"price": True}, ProductPriceInvalid),
        ({"price": 2**53}, ProductPriceInvalid),
        ({"low_stock_threshold": "-1"}, ProductThresholdInvalid),
        ({"shelf_location": "x" * 65}, ProductShelfInvalid),
        ({"category_id": new_id()}, ProductCategoryNotFound),
        ({"aliases": ["ok", " "]}, ProductAliasInvalid),
        ({"aliases": [f"a{i}" for i in range(51)]}, ProductAliasInvalid),
        ({"active": "yes"}, ProductFieldInvalid),
    ],
)
async def test_invalid_fields_raise_coded_errors(world, extra, error):
    with pytest.raises(error):
        await world.add(**extra)
    assert world.products.rows == {}


async def test_weighed_is_allowed_for_kg_and_litre(world):
    assert (await world.add("Guruch", unit="kg", is_weighed=True)).product.is_weighed
    assert (await world.add("Sut", unit="l", is_weighed=True)).product.is_weighed


async def test_duplicate_uzbek_name_is_name_taken(world):
    await world.add("Non")
    with pytest.raises(ProductNameTaken):
        await world.add("Non")


async def test_update_edits_every_field_and_records_only_changed_fields(world):
    created = (await world.add("Non")).product
    shelf = await world.category("Ichimlik")
    changes = {
        "name_uz": "Suv",
        "name_ru": "Вода",
        "unit": "l",
        "step": "0.5",
        "is_weighed": True,
        "category_id": shelf.id,
        "shelf_location": "B-1",
        "track_expiry": True,
        "low_stock_threshold": "3",
        "active": False,
    }
    updated = (await world.service.update(STORE, created.id, changes)).product
    assert (updated.name_uz, updated.unit, updated.step, updated.category_id) == (
        "Suv",
        Unit.LITRE,
        Decimal("0.500"),
        shelf.id,
    )
    entry = world.entries("product.update")[0]
    assert set(entry.after) == set(changes)
    assert entry.before["name_uz"] == "Non"
    assert "price" not in entry.after
    assert world.entries("product.price") == []


async def test_price_change_writes_a_separate_price_audit_row(world):
    created = (await world.add("Non", price=4000)).product
    await world.service.update(STORE, created.id, {"price": 4500})
    price = world.entries("product.price")
    assert [(e.before, e.after) for e in price] == [({"price": 4000}, {"price": 4500})]
    assert world.entries("product.update")[0].after == {"price": 4500}


async def test_no_op_update_writes_nothing(world):
    created = (await world.add("Non", aliases=["bulka"])).product
    before = len(world.audit_repo.rows)
    await world.service.update(STORE, created.id, {"name_uz": " Non ", "price": 4000})
    await world.service.update(STORE, created.id, {"aliases": ["Bulka"]})
    assert len(world.audit_repo.rows) == before


async def test_clearing_category_and_threshold_with_null(world):
    shelf = await world.category("Non")
    created = (await world.add("Non", category_id=shelf.id, low_stock_threshold="1")).product
    updated = (
        await world.service.update(
            STORE, created.id, {"category_id": None, "low_stock_threshold": None}
        )
    ).product
    assert (updated.category_id, updated.low_stock_threshold) == (None, None)


async def test_null_for_required_field_on_update_is_rejected(world):
    created = (await world.add("Non")).product
    with pytest.raises(ProductNameInvalid):
        await world.service.update(STORE, created.id, {"name_uz": None})
    with pytest.raises(ProductStepInvalid):
        await world.service.update(STORE, created.id, {"step": None})


async def test_update_of_unknown_or_other_store_product_is_not_found(world):
    created = (await world.add("Non")).product
    with pytest.raises(ProductNotFound):
        await world.service.update(new_id(), created.id, {"price": 1})
    with pytest.raises(ProductNotFound):
        await world.service.get(STORE, new_id())


async def test_search_text_is_built_from_names_and_aliases_with_apostrophes_unified(world):
    detail = await world.add("O'rik", aliases=["Ўрик", "o`rik quruq", "O\u2019RIK  QURUQ"])
    assert [a.text for a in detail.aliases] == ["Ўрик", "o`rik quruq"]
    assert detail.product.search_text == "o\u02bbrik o\u02bbrik-ru ўрик o\u02bbrik quruq"


async def test_alias_change_replaces_manual_set_and_keeps_learned(world):
    created = (await world.add("Non", aliases=["bulka", "lepyoshka"])).product
    learned = ProductAlias(new_id(), STORE, created.id, "nonchik", AliasSource.LEARNED, 4)
    await world.aliases.add(learned)
    detail = await world.service.update(STORE, created.id, {"aliases": ["lepyoshka", "patir"]})
    texts = sorted((a.text, a.source.value) for a in detail.aliases)
    assert texts == [("lepyoshka", "manual"), ("nonchik", "learned"), ("patir", "manual")]
    assert "patir" in detail.product.search_text
    assert "bulka" not in detail.product.search_text
    assert "nonchik" in detail.product.search_text
    entry = world.entries("product.update")[0]
    assert entry.before["aliases"] == ["bulka", "lepyoshka"]
    assert entry.after["aliases"] == ["lepyoshka", "patir"]


async def test_rename_recomputes_search_text(world):
    created = (await world.add("Non")).product
    updated = (await world.service.update(STORE, created.id, {"name_ru": "Хлеб"})).product
    assert updated.search_text == "non хлеб"


def names(page) -> list[str]:
    return [p.name_uz for p in page.items]


async def test_list_filters_by_words_category_descendants_and_status(world):
    drinks = await world.category("Ichimlik")
    water = await world.category("Suv", drinks.id)
    other = await world.category("Non")
    await world.add("Coca-Cola", category_id=drinks.id)
    await world.add("Nestle suv", category_id=water.id)
    await world.add("Qora non", category_id=other.id, active=False)
    assert names(await world.service.list(STORE, category_id=drinks.id)) == [
        "Coca-Cola",
        "Nestle suv",
    ]
    assert names(await world.service.list(STORE, status="inactive")) == ["Qora non"]
    assert names(await world.service.list(STORE, status="active", query="  SUV nestle")) == [
        "Nestle suv"
    ]
    page = await world.service.list(STORE, limit=1, offset=1)
    assert (names(page), page.total) == (["Nestle suv"], 3)


async def test_uzbek_name_clash_ignores_case(world):
    await world.add("Non")
    with pytest.raises(ProductNameTaken):
        await world.add("NON")
