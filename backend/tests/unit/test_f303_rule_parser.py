import asyncio
from decimal import Decimal

import pytest

from app.core.voice.parsing import (
    FakeLlmOrderParser,
    LlmRejected,
    LlmUnavailable,
    ParseContext,
    ParseResult,
    RequestedItem,
    RuleOrderParser,
)

D = Decimal
OPEN = ParseContext(open_proposal=True)

CASES = [
    ("ikki kilo kartoshka", "order", [("kartoshka", "2", "kg")]),
    ("bir litr sut", "order", [("sut", "1", "l")]),
    ("to\u2018rtta non", "order", [("non", "4", "piece")]),
    ("yarim kilo go'sht", "order", [("go\u02bbsht", "0.5", "kg")]),
    ("пол кило сыра", "order", [("сыра", "0.5", "kg")]),
    ("две пачки масла", "order", [("масла", "2", "pack")]),
    ("o\u2018n ikki tuxum", "order", [("tuxum", "12", None)]),
    ("o\u2018n ikkita tuxum", "order", [("tuxum", "12", "piece")]),
    ("yigirma besh dona tuxum", "order", [("tuxum", "25", "piece")]),
    ("ikkita qatiq", "order", [("qatiq", "2", "piece")]),
    ("bitta non", "order", [("non", "1", "piece")]),
    ("bir yarim kilo olma", "order", [("olma", "1.5", "kg")]),
    ("ikki yarim litr ayron", "order", [("ayron", "2.5", "l")]),
    ("chorak kilo qora murch", "order", [("qora murch", "0.25", "kg")]),
    ("uch chorak kilo pishloq", "order", [("pishloq", "0.75", "kg")]),
    ("besh yuz gramm kolbasa", "order", [("kolbasa", "0.5", "kg")]),
    ("yuz ellik gramm choy", "order", [("choy", "0.15", "kg")]),
    ("250 ml qaymoq", "order", [("qaymoq", "0.25", "l")]),
    ("1,5 kg guruch", "order", [("guruch", "1.5", "kg")]),
    ("2.5 kg shakar", "order", [("shakar", "2.5", "kg")]),
    ("3 ta non", "order", [("non", "3", "piece")]),
    ("4ta banan", "order", [("banan", "4", "piece")]),
    ("kartoshka ikki kilo", "order", [("kartoshka", "2", "kg")]),
    (
        "kartoshka ikki kilo sut bir litr",
        "order",
        [("kartoshka", "2", "kg"), ("sut", "1", "l")],
    ),
    (
        "ikki kilo kartoshka bir litr sut",
        "order",
        [("kartoshka", "2", "kg"), ("sut", "1", "l")],
    ),
    (
        "ikki kilo kartoshka, bir litr sut va to\u2018rtta non",
        "order",
        [("kartoshka", "2", "kg"), ("sut", "1", "l"), ("non", "4", "piece")],
    ),
    ("non 2, sut 1", "order", [("non", "2", None), ("sut", "1", None)]),
    ("non va sut", "order", [("non", None, None), ("sut", None, None)]),
    (
        "menga iltimos ikki kilo piyoz kerak",
        "order",
        [("piyoz", "2", "kg")],
    ),
    ("ikki quti sharbat", "order", [("sharbat", "2", "pack")]),
    ("bir pachka choy", "order", [("choy", "1", "pack")]),
    ("bir shisha suv", "order", [("suv", "1", "piece")]),
    ("bir kilogramm un", "order", [("un", "1", "kg")]),
    ("один литр молока", "order", [("молока", "1", "l")]),
    ("полтора литра кефира", "order", [("кефира", "1.5", "l")]),
    ("полкило творога", "order", [("творога", "0.5", "kg")]),
    ("половину арбуза", "order", [("арбуза", "0.5", None)]),
    ("два \u0441 половиной кило картошки", "order", [("картошки", "2.5", "kg")]),
    ("двести грамм сыра", "order", [("сыра", "0.2", "kg")]),
    ("двадцать пять яиц", "order", [("яиц", "25", None)]),
    ("пару лимонов", "order", [("лимонов", "2", None)]),
    ("три штуки хлеба", "order", [("хлеба", "3", "piece")]),
    ("пять бутылок воды", "order", [("воды", "5", "piece")]),
    ("одну упаковку чая", "order", [("чая", "1", "pack")]),
    (
        "мне пожалуйста два кило картошки и литр молока",
        "order",
        [("картошки", "2", "kg"), ("молока", "1", "l")],
    ),
    (
        "хлеб, молоко, сметана",
        "order",
        [("хлеб", None, None), ("молоко", None, None), ("сметана", None, None)],
    ),
    (
        "ikki kilo картошка и bir litr sut",
        "order",
        [("картошка", "2", "kg"), ("sut", "1", "l")],
    ),
    ("2 кг лука", "order", [("лука", "2", "kg")]),
    ("0,5 л масла", "order", [("масла", "0.5", "l")]),
    ("kartoshka bormi?", "question", [("kartoshka", None, None)]),
    ("non qancha turadi", "question", [("non", None, None)]),
    ("сколько стоит молоко", "question", [("молоко", None, None)]),
    ("есть ли свежий хлеб", "question", [("свежий хлеб", None, None)]),
    ("yetkazib berasizlarmi?", "question", []),
    ("sutni olib tashla", "remove", [("sutni", None, None)]),
    ("non kerak emas", "remove", [("non", None, None)]),
    ("убери молоко", "remove", [("молоко", None, None)]),
    ("сметану не надо", "remove", [("сметану", None, None)]),
    ("salom", "other", []),
    ("assalomu alaykum", "other", []),
    ("здравствуйте спасибо", "other", []),
    ("", "other", []),
    ("ээ ну", "other", []),
    ("... !", "other", []),
]

ADD_CASES = [
    ("yana bir kilo kartoshka", "add", [("kartoshka", "1", "kg")]),
    ("ещё два хлеба", "add", [("хлеба", "2", None)]),
    ("добавь молоко", "add", [("молоко", None, None)]),
]


def expected(rows):
    return tuple(
        RequestedItem(phrase, D(qty).quantize(D("0.001")) if qty else None, unit)
        for phrase, qty, unit in rows
    )


@pytest.mark.parametrize(("text", "intent", "rows"), CASES, ids=[c[0] or "empty" for c in CASES])
def test_rule_parser_reads_uz_ru_numbers_units_and_lists(text, intent, rows):
    result = RuleOrderParser().parse_text(text)
    assert result.intent == intent
    assert result.items == expected(rows)
    assert result.parser == "rule"


def test_rule_parser_table_has_at_least_forty_phrases():
    assert len(CASES) + len(ADD_CASES) >= 40


@pytest.mark.parametrize(("text", "intent", "rows"), ADD_CASES, ids=[c[0] for c in ADD_CASES])
def test_add_words_mean_add_when_a_proposal_is_open(text, intent, rows):
    result = RuleOrderParser().parse_text(text, OPEN)
    assert result.intent == intent
    assert result.items == expected(rows)


@pytest.mark.parametrize(("text", "intent", "rows"), ADD_CASES, ids=[c[0] for c in ADD_CASES])
def test_add_words_mean_order_without_an_open_proposal(text, intent, rows):
    result = RuleOrderParser().parse_text(text)
    assert result.intent == "order"
    assert result.items == expected(rows)


def test_grams_and_millilitres_never_leave_the_parser():
    result = RuleOrderParser().parse_text("300 g pishloq, 750 ml sharbat")
    assert [(i.qty, i.unit) for i in result.items] == [(D("0.300"), "kg"), (D("0.750"), "l")]


def test_quantities_are_decimals_with_three_places():
    item = RuleOrderParser().parse_text("1,25 kg olma").items[0]
    assert isinstance(item.qty, Decimal)
    assert item.qty.as_tuple().exponent == -3


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("ikki kilo kartoshka", "uz"),
        ("два кило картошки", "ru"),
        ("ikki kilo картошки и молока", "ru"),
    ],
)
def test_language_follows_the_dominant_script(text, language):
    assert RuleOrderParser().parse_text(text).language == language


def test_empty_text_keeps_the_context_language():
    result = RuleOrderParser().parse_text("", ParseContext(language="ru"))
    assert result.language == "ru"


def test_rule_parser_satisfies_the_async_port():
    result = asyncio.run(RuleOrderParser().parse("bir litr sut", ParseContext()))
    assert result.items == (RequestedItem("sut", D("1.000"), "l"),)


def test_fake_llm_parser_returns_scripted_results_and_records_calls():
    fake = FakeLlmOrderParser()
    scripted = ParseResult("order", (RequestedItem("non", D("2.000"), "piece"),), "uz", "llm")
    fake.next_result(scripted)
    fake.next_error(LlmUnavailable())
    fake.next_error(LlmRejected())
    context = ParseContext(open_proposal=True, language="uz")
    assert asyncio.run(fake.parse("ikki non", context)) == scripted
    with pytest.raises(LlmUnavailable):
        asyncio.run(fake.parse("x", context))
    with pytest.raises(LlmRejected):
        asyncio.run(fake.parse("y", context))
    assert asyncio.run(fake.parse("z", context)).intent == "other"
    assert [call[0] for call in fake.calls] == ["ikki non", "x", "y", "z"]


def test_llm_errors_have_stable_codes():
    assert LlmUnavailable().code == "voice.llm_unavailable"
    assert LlmUnavailable.status == 503
    assert LlmRejected().code == "voice.llm_rejected"
    assert LlmRejected.status == 422


def expected_with_notes(rows):
    return tuple(
        RequestedItem(
            phrase,
            D(qty).quantize(D("0.001")) if qty else None,
            unit,
            note,
        )
        for phrase, qty, unit, note in rows
    )


REVIEW_CASES = [
    ("Sut 3,2% bir litr", "order", [("sut 3,2%", "1", "l", None)], True),
    ("bir litr sut 3,2%", "order", [("sut 3,2%", "1", "l", None)], True),
    ("beshta 1,5 litrli suv", "order", [("1,5 litrli suv", "5", "piece", None)], True),
    ("Bir dona Pepsi 2 litr", "order", [("pepsi 2 litr", "1", "piece", None)], False),
    ("Coca-Cola 1,5 l ikkita", "order", [("coca-cola", "1.5", "l", "ikkita")], False),
    (
        "\u0441\u043a\u043e\u043b\u044c\u043a\u043e"
        " \u0443 \u0432\u0430\u0441 "
        "\u044f\u0438\u0446, \u0434\u0430\u0439\u0442\u0435 \u0434\u0435\u0441\u044f\u0442\u044c",
        "order",
        [("\u044f\u0438\u0446", "10", None, None)],
        True,
    ),
    ("1/2 kilo sut", "order", [("sut", "0.5", "kg", None)], True),
    ("2-3 kilo olma", "order", [("olma", "2", "kg", "2-3 kilo")], False),
    ("ikki-uch kilo olma", "order", [("olma", "2", "kg", "ikki-uch kilo")], False),
    ("1 kg 500 g go'sht", "order", [("go\u02bbsht", "1.5", "kg", None)], True),
    ("bir kilo 200 gramm go'sht", "order", [("go\u02bbsht", "1.2", "kg", None)], True),
    ("0 kg non", "order", [("non", None, None, "0 kg")], False),
    ("20000 kg non", "order", [("non", None, None, "20000 kg")], False),
    (
        "besh ming so'mlik go'sht",
        "order",
        [("go\u02bbsht", None, None, "besh ming so\u02bbmlik")],
        False,
    ),
    ("ming so'mlik non", "order", [("non", None, None, "ming so\u02bbmlik")], False),
    ("10 000 сум хлеб", "order", [("хлеб", None, None, "10 000 сум")], False),
    ("на 5000 сум хлеба", "order", [("хлеба", None, None, "5000 сум")], False),
    (
        "non. sut. tuxum.",
        "order",
        [("non", None, None, None), ("sut", None, None, None), ("tuxum", None, None, None)],
        True,
    ),
    (
        "ikki kilo kartoshka. bir litr sut.",
        "order",
        [("kartoshka", "2", "kg", None), ("sut", "1", "l", None)],
        True,
    ),
    ("ikki kilo kartoshka!", "order", [("kartoshka", "2", "kg", None)], True),
    (
        "kerakli narsalar: non, sut",
        "order",
        [("non", None, None, None), ("sut", None, None, None)],
        True,
    ),
    ("молоко не жирное два литра", "order", [("молоко не жирное", "2", "l", None)], True),
    ("не забудьте хлеб", "order", [("хлеб", None, None, None)], True),
    (
        "два кило картошки, не забудьте хлеб",
        "order",
        [("картошки", "2", "kg", None), ("хлеб", None, None, None)],
        False,
    ),
    ("есть молоко? два литра", "order", [("молоко", "2", "l", None)], True),
    ("uchta ikki litrli coca cola", "order", [("ikki litrli coca cola", "3", "piece", None)], True),
    ("ikki litrlik suv", "order", [("ikki litrlik suv", None, None, None)], True),
    ("Sut 3,2 foizli bir litr", "order", [("sut 3,2 foizli", "1", "l", None)], True),
    ("yarimta non", "order", [("non", "0.5", None, None)], True),
    ("ikki yarimta non", "order", [("non", "2.5", None, None)], True),
    ("полкилограмма мяса", "order", [("мяса", "0.5", "kg", None)], True),
    ("пол-литра молока", "order", [("молока", "0.5", "l", None)], True),
    ("bitta ham non", "order", [("non", "1", "piece", None)], True),
    ("ikkita non ham", "order", [("non", "2", "piece", None)], True),
    ("7up ikkita", "order", [("7up", "2", "piece", None)], True),
    ("ikki kilo un 1-nav", "order", [("un 1-nav", "2", "kg", None)], True),
    (
        "1.5\u043a\u0433 \u043a\u0430\u0440\u0442\u043e\u0448\u043a\u0438",
        "order",
        [("\u043a\u0430\u0440\u0442\u043e\u0448\u043a\u0438", "1.5", "kg", None)],
        True,
    ),
    ("икки кило картошка", "order", [("картошка", "2", "kg", None)], True),
    ("учта нон", "order", [("нон", "3", "piece", None)], True),
    ("беш дона тухум", "order", [("тухум", "5", "piece", None)], True),
    ("on ikki tuxum", "order", [("tuxum", "12", None, None)], True),
    ("ottiz besh tuxum", "order", [("tuxum", "35", None, None)], True),
    ("tort", "order", [("tort", None, None, None)], True),
    ("tort kilo", "order", [("tort", "1", "kg", None)], True),
    ("дюжину яиц", "order", [("яиц", "12", None, None)], True),
    (
        "juda yaxshi sifatli katta qizil olma",
        "order",
        [("juda yaxshi sifatli katta qizil olma", None, None, None)],
        False,
    ),
    ("ИККИ КИЛО", "other", [], False),
    ("nima gap", "other", [], True),
    ("rahmat, hammasi", "other", [], True),
    ("ok", "other", [], True),
    ("xo'p", "other", [], True),
    ("yetkazib bering", "other", [], True),
    ("kerak emas", "remove", [], True),
]


@pytest.mark.parametrize(
    ("text", "intent", "rows", "confident"), REVIEW_CASES, ids=[c[0] for c in REVIEW_CASES]
)
def test_rule_parser_keeps_quantities_sizes_money_and_sentences(text, intent, rows, confident):
    result = RuleOrderParser().parse_text(text)
    assert result.intent == intent
    assert result.items == expected_with_notes(rows)
    assert result.confident is confident


@pytest.mark.parametrize(
    ("text", "kept", "removed"),
    [
        ("лук не надо, картошки два кило", ("картошки", "2", "kg"), ("лук", None, None)),
        ("kartoshka kerak emas, piyoz ikki kilo", ("piyoz", "2", "kg"), ("kartoshka", None, None)),
    ],
)
def test_negated_items_are_dropped_from_an_order_and_listed_as_removed(text, kept, removed):
    result = RuleOrderParser().parse_text(text)
    assert result.intent == "order"
    assert result.items == expected([kept])
    assert result.removed == expected([removed])


def test_mixed_polarity_with_an_open_proposal_adds_the_rest_and_lists_removed():
    result = RuleOrderParser().parse_text("лук не надо, картошки два кило", OPEN)
    assert result.intent == "add"
    assert result.items == expected([("картошки", "2", "kg")])
    assert result.removed == expected([("лук", None, None)])


def test_only_negated_items_mean_remove_with_or_without_a_proposal():
    for context in (ParseContext(), OPEN):
        result = RuleOrderParser().parse_text("сметану не надо", context)
        assert result.intent == "remove"
        assert result.items == expected([("сметану", None, None)])
        assert result.removed == ()


def test_a_question_mark_with_a_quantity_is_an_order_not_a_question():
    assert RuleOrderParser().parse_text("non bormi? ikkita").intent == "order"
    assert RuleOrderParser().parse_text("non bormi?").intent == "question"


def test_parse_result_defaults_to_confident_with_nothing_removed():
    result = ParseResult("order", (), None, "llm")
    assert result.confident is True
    assert result.removed == ()
