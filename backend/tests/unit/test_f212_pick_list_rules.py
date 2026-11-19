import pytest

from app.core.fulfilment.picking import first_name, shelf_key, zone_of

SORT_CASES = [
    (["A-10", "A-2", "B-1", None, "a-3"], ["A-2", "a-3", "A-10", "B-1", None]),
    (["C-1", "", "B-12", "B-3-2", "B-3-10"], ["B-3-2", "B-3-10", "B-12", "C-1", ""]),
    (["10", "9", "Muz"], ["9", "10", "Muz"]),
]


@pytest.mark.parametrize(("shelves", "expected"), SORT_CASES)
def test_shelves_sort_naturally_and_lines_without_a_shelf_come_last(shelves, expected):
    assert sorted(shelves, key=shelf_key) == expected


ZONE_CASES = [("A-12", "A"), ("Muzlatgich-3", "Muzlatgich"), ("B", "B"), (None, None), ("  ", None)]


@pytest.mark.parametrize(("shelf", "zone"), ZONE_CASES)
def test_zone_is_the_shelf_prefix_before_the_first_dash(shelf, zone):
    assert zone_of(shelf) == zone


def test_customer_first_name_is_the_first_word_of_the_full_name():
    assert first_name("Ali Valiyev") == "Ali"
    assert first_name(None) is None
