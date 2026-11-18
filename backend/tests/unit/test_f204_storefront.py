import pytest

from app.api.catalog.router import ProductCardOut, ProductDetailOut
from app.core.catalog.categories import Tree
from app.core.catalog.entities import Category, ProductPhoto
from app.core.catalog.errors import CatalogCursorInvalid
from app.core.catalog.storefront import (
    ShelfCursor,
    breadcrumbs,
    decode_cursor,
    encode_cursor,
    subtree_ids,
    tiles,
)
from app.core.ids import new_id

STORE = new_id()
FOOD, DAIRY, CHEESE, EMPTY = (new_id() for _ in range(4))
TREE = Tree(
    [
        Category(FOOD, STORE, "Oziq", "Eda", None, 0),
        Category(DAIRY, STORE, "Sut", "Moloko", FOOD, 0),
        Category(CHEESE, STORE, "Pishloq", "Syr", DAIRY, 0),
        Category(EMPTY, STORE, "Bo'sh", "Pusto", None, 1),
    ]
)


def photo(product_id: str) -> ProductPhoto:
    return ProductPhoto(new_id(), STORE, product_id, "f", "t", 1, 1)


def test_product_card_schema_exposes_no_stock_numbers():
    assert set(ProductCardOut.model_fields) == {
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
    forbidden = {"on_hand", "reserved", "available", "last_cost", "threshold"}
    assert not forbidden & set(ProductDetailOut.model_fields)


def test_cursor_round_trips_with_uzbek_names():
    cursor = ShelfCursor(1, "O" + chr(0x02BB) + "rik quruq", new_id())
    assert decode_cursor(encode_cursor(cursor)) == cursor


@pytest.mark.parametrize(
    "raw",
    [
        "!!!",
        encode_cursor(ShelfCursor(3, "Non", new_id())),
        encode_cursor(ShelfCursor(0, "Non", "not-a-uuid")),
        encode_cursor(ShelfCursor(0, "x" * 201, new_id())),
        "WzEsMl0",
    ],
)
def test_tampered_cursors_are_rejected(raw):
    with pytest.raises(CatalogCursorInvalid):
        decode_cursor(raw)


def test_subtree_includes_every_descendant():
    assert subtree_ids(TREE, FOOD) == [FOOD, DAIRY, CHEESE]


def test_breadcrumbs_run_from_root_to_category():
    assert [c.id for c in breadcrumbs(TREE, CHEESE)] == [FOOD, DAIRY, CHEESE]
    assert breadcrumbs(TREE, None) == []


def test_tiles_sum_subtree_counts_and_hide_empty_categories():
    found = tiles(TREE, None, {CHEESE: 2, DAIRY: 1}, {})
    assert [(t.category.id, t.product_count) for t in found] == [(FOOD, 3)]


def test_tile_photo_prefers_own_then_first_descendant():
    deep = photo(new_id())
    own = photo(new_id())
    assert tiles(TREE, None, {CHEESE: 1}, {CHEESE: deep})[0].photo == deep
    assert tiles(TREE, None, {CHEESE: 1}, {CHEESE: deep, FOOD: own})[0].photo == own
    assert tiles(TREE, None, {CHEESE: 1}, {})[0].photo is None
