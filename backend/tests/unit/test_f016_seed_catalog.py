from collections import Counter
from decimal import Decimal

import pytest

from app.core.catalog.entities import Category, Product, Unit
from app.core.catalog.search import normalise_search_text
from app.core.catalog.seeding import (
    CatalogSeeder,
    DemoCategory,
    all_demo_products,
    demo_product_from_dict,
)
from app.seed import load_demo_catalog

UZ = chr(0x02BB)
WRONG_APOSTROPHES = tuple(chr(code) for code in (0x27, 0x2018, 0x2019, 0x60, 0x02BC))


class InMemoryCategories:
    def __init__(self) -> None:
        self.rows: list[Category] = []

    async def find(self, store_id, parent_id, name_uz):
        for row in self.rows:
            if (row.store_id, row.parent_id, row.name_uz) == (store_id, parent_id, name_uz):
                return row
        return None

    async def add(self, category):
        self.rows.append(category)


class InMemoryProducts:
    def __init__(self) -> None:
        self.rows: list[Product] = []

    async def find_by_name(self, store_id, name_uz):
        for row in self.rows:
            if (row.store_id, row.name_uz) == (store_id, name_uz):
                return row
        return None

    async def add(self, product):
        self.rows.append(product)


def walk(categories: tuple[DemoCategory, ...]):
    for category in categories:
        yield category
        yield from walk(category.children)


@pytest.fixture(scope="module")
def catalog():
    return load_demo_catalog()


@pytest.fixture(scope="module")
def products(catalog):
    return all_demo_products(catalog)


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        ((f"Go{UZ}sht",), f"go{UZ}sht"),
        (("Go'sht",), f"go{UZ}sht"),
        ((f"Go{chr(0x2018)}sht",), f"go{UZ}sht"),
        ((f"Go{chr(0x2019)}sht",), f"go{UZ}sht"),
        (("Go`sht",), f"go{UZ}sht"),
        ((f"Go{chr(0x00B4)}sht",), f"go{UZ}sht"),
        ((f"Go{chr(0x02BC)}sht",), f"go{UZ}sht"),
        (("  Qizil   olma ", "Яблоки  КРАСНЫЕ"), "qizil olma яблоки красные"),
        (("Sut", None, ""), "sut"),
    ],
)
def test_search_text_lowercases_unifies_apostrophes_and_collapses_spaces(parts, expected):
    assert normalise_search_text(*parts) == expected


def test_demo_catalog_has_about_forty_products_in_about_eight_categories(catalog, products):
    assert 36 <= len(products) <= 48
    assert 7 <= len(list(walk(catalog))) <= 12
    assert any(category.children for category in catalog)


def test_demo_products_cover_piece_kg_litre_and_pack(products):
    units = Counter(product.unit for product in products)
    assert set(units) == {Unit.PIECE, Unit.KG, Unit.LITRE, Unit.PACK}
    assert all(count >= 2 for count in units.values())


def test_weighed_demo_products_are_kg_with_a_fractional_step(products):
    weighed = [product for product in products if product.is_weighed]
    assert weighed
    assert all(product.unit is Unit.KG for product in weighed)
    assert all(product.step < 1 for product in weighed)
    assert all(product.step == product.step.quantize(Decimal("0.001")) for product in products)


def test_demo_products_share_words_to_exercise_matching(products):
    words = Counter(
        word for product in products for word in set(normalise_search_text(product.name_uz).split())
    )
    shared = {"sut", "non", "olma", "guruch", f"yog{UZ}i", "sovuni", "choy"}
    groups = {word for word in shared if words[word] >= 2}
    assert len(groups) >= 5


def test_demo_names_are_filled_in_uzbek_and_russian_and_unique(catalog, products):
    for item in [*walk(catalog), *products]:
        assert item.name_uz.strip()
        assert item.name_ru.strip()
        assert any("Ѐ" <= ch <= "ӿ" for ch in item.name_ru)
    assert len({product.name_uz for product in products}) == len(products)


def test_uzbek_demo_names_use_the_modifier_letter_apostrophe_only(catalog, products):
    names = [item.name_uz for item in [*walk(catalog), *products]]
    assert any(UZ in name for name in names)
    assert not [name for name in names if any(mark in name for mark in WRONG_APOSTROPHES)]


def test_demo_prices_are_positive_integer_som(products):
    assert all(type(product.price) is int and product.price > 0 for product in products)


@pytest.mark.parametrize("price", [0, -1, 1.5, "1000", True])
def test_demo_product_rejects_a_price_that_is_not_positive_integer_som(price):
    with pytest.raises(ValueError, match="price"):
        demo_product_from_dict({"name_uz": "Sut", "name_ru": "Молоко", "unit": "l", "price": price})


async def test_catalog_seeder_creates_everything_once_and_nothing_on_a_second_run(catalog):
    categories, products = InMemoryCategories(), InMemoryProducts()
    seeder = CatalogSeeder(categories, products)
    first = await seeder.seed("store-1", catalog)
    second = await seeder.seed("store-1", catalog)
    assert first.categories_created == len(list(walk(catalog)))
    assert first.products_created == len(all_demo_products(catalog))
    assert (second.categories_created, second.products_created) == (0, 0)
    assert len(products.rows) == first.products_created


async def test_catalog_seeder_nests_children_and_builds_search_text(catalog):
    categories, products = InMemoryCategories(), InMemoryProducts()
    await CatalogSeeder(categories, products).seed("store-1", catalog)
    roots = {row.id for row in categories.rows if row.parent_id is None}
    assert any(row.parent_id in roots for row in categories.rows)
    apple = next(row for row in products.rows if row.name_uz == "Qizil olma")
    assert apple.search_text == "qizil olma яблоки красные"
    assert apple.is_weighed
    assert apple.unit is Unit.KG
