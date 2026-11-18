import pytest

from app.core.catalog.customer_search import search_terms

CASES = [
    ("Mol GO'SHTI", "mol go\u02bbshti", "mol goshti", ("mol", "goshti")),
    ("  go`sht  go\u2019sht ", "go\u02bbsht go\u02bbsht", "gosht gosht", ("gosht",)),
    (
        "\u0421\u0430\u0445\u0430\u0440",
        "\u0441\u0430\u0445\u0430\u0440",
        "\u0441\u0430\u0445\u0430\u0440",
        ("\u0441\u0430\u0445\u0430\u0440",),
    ),
    ("a b", "a b", "a b", ()),
]


@pytest.mark.parametrize(("raw", "text", "plain", "words"), CASES)
def test_query_is_normalised_two_ways_with_unique_words(raw, text, plain, words):
    terms = search_terms(raw)
    assert (terms.text, terms.plain, terms.words) == (text, plain, words)
