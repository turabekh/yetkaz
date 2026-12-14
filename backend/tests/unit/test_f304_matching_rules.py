from decimal import Decimal

import pytest

from app.core.catalog.entities import AliasSource, Product, Unit
from app.core.clock import FixedClock
from app.core.inventory.entities import Availability
from app.core.inventory.fakes import FakeSettings
from app.core.voice.matching import (
    AliasHit,
    Candidate,
    CatalogMatcher,
    LineMatch,
    LlmPick,
    MatchThresholds,
    TrigramHit,
    adjusted_score,
    alias_score,
    apply_pick,
    classify,
    lookup_words,
    normalise_qty,
    request_confidence,
    route_for,
    unit_compatible,
)
from app.core.voice.parsing import ParseResult, RequestedItem

D = Decimal
T = MatchThresholds()


def product(pid="p1", unit=Unit.PIECE, step="1", weighed=False, name="Sut"):
    return Product(pid, "s1", name, name, unit, D(step), weighed, 10000, name.lower())


def cand(score, pid="p"):
    return Candidate(pid, pid, pid, "piece", D(1), False, 1000, Availability.IN, D(score), ())


def item(qty=None, unit=None, phrase="sut"):
    return RequestedItem(phrase, None if qty is None else D(qty), unit)


def line(status):
    return LineMatch(item(), status, (), None, None)


@pytest.mark.parametrize(
    ("text", "source", "hits", "expected"),
    [
        ("sut", AliasSource.MANUAL, 0, "0.97"),
        ("SUT", AliasSource.LEARNED, 0, "0.90"),
        ("sut", AliasSource.LEARNED, 4, "0.920"),
        ("sut", AliasSource.LEARNED, 40, "0.950"),
        ("sut quyma", AliasSource.MANUAL, 0, "0.80"),
        ("non", AliasSource.MANUAL, 0, None),
    ],
)
def test_alias_scores_exact_manual_learned_with_hits_and_containment(text, source, hits, expected):
    score = alias_score("sut", AliasHit(product(), text, source, hits))
    assert score == (None if expected is None else D(expected))


@pytest.mark.parametrize(
    ("base", "orders", "unit_ok", "availability", "expected"),
    [
        ("0.700", 0, True, Availability.IN, "0.700"),
        ("0.700", 1, True, Availability.IN, "0.800"),
        ("0.700", 3, True, Availability.IN, "0.850"),
        ("0.950", 5, True, Availability.IN, "1.000"),
        ("0.900", 0, False, Availability.IN, "0.750"),
        ("0.900", 0, True, Availability.OUT, "0.850"),
        ("0.100", 0, False, Availability.OUT, "0.000"),
    ],
)
def test_adjusted_score_applies_history_unit_and_stock_with_fixed_numbers(
    base, orders, unit_ok, availability, expected
):
    assert adjusted_score(D(base), orders, unit_ok, availability) == D(expected)


@pytest.mark.parametrize(
    ("scores", "status", "shown"),
    [
        ([], "unknown", 0),
        (["0.950"], "sure", 1),
        (["0.800", "0.650"], "sure", 2),
        (["0.800", "0.651"], "choice", 2),
        (["0.900", "0.850", "0.800"], "choice", 3),
        (["0.900", "0.850", "0.800", "0.780"], "unknown", 3),
        (["0.600", "0.500"], "choice", 2),
        (["0.600"], "unknown", 1),
        (["0.440", "0.430"], "unknown", 2),
        (["0.700", "0.400"], "unknown", 2),
        (["0.900", "0.900"], "choice", 2),
    ],
)
def test_classification_sure_choice_unknown_on_fixed_scores(scores, status, shown):
    got, candidates = classify([cand(s, f"p{i}") for i, s in enumerate(scores)], T)
    assert (got, len(candidates)) == (status, shown)


def test_thresholds_change_classification():
    candidates = [cand("0.750", "a"), cand("0.500", "b")]
    assert classify(candidates, T)[0] == "unknown"
    assert classify(candidates, MatchThresholds(sure=D("0.70")))[0] == "sure"


@pytest.mark.parametrize(
    ("unit", "prod", "ok"),
    [
        (None, product(), True),
        ("piece", product(), True),
        ("pack", product(), True),
        ("kg", product(), False),
        ("kg", product(unit=Unit.KG, weighed=True), True),
        ("kg", product(unit=Unit.PIECE, weighed=True), True),
        ("l", product(unit=Unit.KG), False),
    ],
)
def test_unit_compatibility(unit, prod, ok):
    assert unit_compatible(unit, prod) is ok


@pytest.mark.parametrize(
    ("qty", "unit", "prod", "expected", "notes"),
    [
        (None, None, product(step="1"), "1", ()),
        (None, None, product(unit=Unit.KG, step="0.5", weighed=True), "0.500", ()),
        ("2.4", None, product(step="1"), "2.000", ()),
        ("0.2", None, product(step="1"), "1.000", ()),
        ("1.3", "kg", product(unit=Unit.KG, step="0.5"), "1.500", ()),
        ("1.37", "kg", product(unit=Unit.KG, step="0.5", weighed=True), "1.370", ()),
        ("2", "kg", product(step="1"), "2.000", ("unit_mismatch",)),
    ],
)
def test_qty_is_normalised_to_the_product_unit_and_step(qty, unit, prod, expected, notes):
    assert normalise_qty(item(qty, unit), prod) == (D(expected), notes)


@pytest.mark.parametrize(
    ("statuses", "transcript", "expected"),
    [
        (["sure", "sure"], None, "1.000"),
        (["sure", "choice"], None, "0.875"),
        (["choice"], None, "0.750"),
        (["choice"], D("0.9"), "0.675"),
        (["choice", "unknown"], None, "0.375"),
        (["sure", "sure"], D("0.6"), "0.600"),
        (["sure", "sure", "unknown"], D("0.9"), "0.600"),
        ([], None, "0"),
    ],
)
def test_request_confidence_weights_choice_lines_three_quarters_times_transcript(
    statuses, transcript, expected
):
    assert request_confidence([line(s) for s in statuses], transcript) == D(expected)


@pytest.mark.parametrize(
    ("intent", "statuses", "confidence", "route"),
    [
        ("question", [], "0", "chat"),
        ("other", ["sure"], "1", "chat"),
        ("order", [], "0", "operator"),
        ("order", ["sure", "unknown"], "0.9", "operator"),
        ("order", ["sure"], "0.69", "operator"),
        ("order", ["sure"], "0.70", "propose"),
        ("add", ["choice"], "0.9", "propose"),
        ("order", ["choice"], "0.75", "propose"),
        ("order", ["choice"], "0.675", "operator"),
        ("remove", ["sure"], "1", "operator"),
    ],
)
def test_route_decision(intent, statuses, confidence, route):
    assert route_for(intent, [line(s) for s in statuses], D(confidence), T) == route


class FakeCandidates:
    def __init__(self, aliases=(), trigrams=(), counts=None):
        self.aliases, self.trigrams, self.counts = list(aliases), list(trigrams), counts or {}

    async def alias_hits(self, store_id, phrase, words, limit):
        return self.aliases

    async def trigram_hits(self, store_id, terms, min_similarity, limit):
        return self.trigrams

    async def purchase_counts(self, store_id, customer_id, since, excluded_status, product_ids):
        return {p: c for p, c in self.counts.items() if p in product_ids}


class FakeAvailability:
    def __init__(self, out=()):
        self.out = set(out)

    async def availability_for(self, store_id, product_ids):
        return {p: Availability.OUT if p in self.out else Availability.IN for p in product_ids}


SETTINGS = {
    "voice.match_sure": D("0.80"),
    "voice.match_gap": D("0.15"),
    "voice.match_choice_min": D("0.45"),
    "voice.match_choice_spread": D("0.15"),
    "voice.auto_threshold": D("0.70"),
    "catalog.search_min_similarity": D("0.3"),
    "catalog.buy_again_days": 180,
}


def matcher(repo, out=()):
    return CatalogMatcher(repo, FakeAvailability(out), FakeSettings(SETTINGS), FixedClock())


async def test_matcher_merges_sources_per_product_and_boosts_history():
    a, b = product("a", name="Sut"), product("b", name="Sut quyma")
    repo = FakeCandidates(
        trigrams=[TrigramHit(a, D("0.700")), TrigramHit(b, D("0.600"))], counts={"b": 3}
    )
    result = await matcher(repo).match(
        "s1", "c1", ParseResult("order", (item("2"),), "uz", "rule"), None
    )
    first = result.lines[0]
    assert first.candidates[0].product_id == "b"
    assert first.candidates[0].sources == ("trigram", "history")
    assert first.candidates[0].score == D("0.750")
    assert [c.product_id for c in first.candidates] == ["b", "a"]
    assert first.status == "choice"


async def test_matcher_without_customer_skips_history_and_marks_out_of_stock():
    a = product("a")
    repo = FakeCandidates(trigrams=[TrigramHit(a, D("0.950"))], counts={"a": 5})
    result = await matcher(repo, out={"a"}).match(
        "s1", None, ParseResult("order", (item(),), "uz", "rule"), D("0.9")
    )
    assert result.lines[0].status == "choice"
    assert result.lines[0].chosen is None
    assert result.lines[0].candidates[0].score == D("0.800")
    assert result.lines[0].notes == ("out_of_stock",)
    assert result.route == "operator"


async def test_matcher_keeps_the_best_score_and_all_sources_of_one_product():
    a = product("a")
    repo = FakeCandidates(
        aliases=[AliasHit(a, "sut", AliasSource.MANUAL, 0)], trigrams=[TrigramHit(a, D("0.500"))]
    )
    result = await matcher(repo).match(
        "s1", None, ParseResult("order", (item(),), "uz", "rule"), None
    )
    assert result.lines[0].candidates[0].score == D("0.970")
    assert result.lines[0].candidates[0].sources == ("alias", "trigram")
    assert result.lines[0].chosen == "a"


def pool_line(*candidates):
    return LineMatch(
        item("1", None, "sutt"), "unknown", candidates[:3], None, D("1"), pool=candidates
    )


@pytest.mark.parametrize(
    ("base", "confidence", "status", "chosen"),
    [
        ("0.40", "0.90", "choice", None),
        ("0.60", "0.90", "sure", "a"),
        ("0.40", "0.75", "choice", None),
        ("0.40", "0.60", "choice", None),
        ("0.70", "0.75", "choice", None),
        ("0.70", "0.84", "choice", None),
        ("0.70", "0.85", "sure", "a"),
        ("0.40", "0.50", "choice", None),
        ("0.40", "0.49", "unknown", None),
    ],
)
def test_llm_pick_makes_a_choice_unless_the_trigram_was_already_strong(
    base, confidence, status, chosen
):
    line = apply_pick(pool_line(cand(base, "a"), cand("0.30", "b")), LlmPick("a", D(confidence)))
    assert (line.status, line.chosen) == (status, chosen)
    if status != "unknown":
        assert line.candidates[0].product_id == "a"
        assert line.candidates[0].score == D("0.85")
        assert "llm" in line.candidates[0].sources


def test_llm_pick_outside_the_pool_or_null_keeps_the_line_unknown():
    line = pool_line(cand("0.40", "a"))
    assert apply_pick(line, LlmPick("zzz", D("0.99"))) == line
    assert apply_pick(line, LlmPick(None, D("0.99"))) == line
    assert apply_pick(line, None) == line


def test_llm_pick_with_a_non_string_product_id_or_non_decimal_confidence_is_ignored():
    line = pool_line(cand("0.40", "a"))
    assert apply_pick(line, LlmPick(1, D("0.99"))) == line
    assert apply_pick(line, LlmPick("a", 0.99)) == line
    assert apply_pick(line, LlmPick("a", D("NaN"))) == line


def test_llm_pick_limits_come_from_the_caller():
    line = pool_line(cand("0.50", "a"), cand("0.30", "b"))
    assert apply_pick(line, LlmPick("a", D("0.80")), D("0.85"), D("0.6")) == line
    asked = apply_pick(line, LlmPick("a", D("0.80")), D("0.75"), D("0.5"))
    assert (asked.status, asked.chosen) == ("choice", None)
    picked = apply_pick(line, LlmPick("a", D("0.80")), D("0.75"), D("0.5"), D("0.8"))
    assert (picked.status, picked.chosen) == ("sure", "a")


async def test_a_perfect_trigram_tie_is_resolved_by_history_into_a_sure_line():
    a, b = product("a"), product("b")
    repo = FakeCandidates(
        trigrams=[TrigramHit(a, D("1.000")), TrigramHit(b, D("1.000"))], counts={"b": 3}
    )
    result = await matcher(repo).match(
        "s1", "c1", ParseResult("order", (item(),), "uz", "rule"), None
    )
    assert (result.lines[0].status, result.lines[0].chosen) == ("sure", "b")
    assert [c.score for c in result.lines[0].candidates] == [D("1.000"), D("0.850")]


async def test_equal_scores_tie_break_by_name_then_product_id():
    a, b = product("b-id", name="Sut"), product("a-id", name="Sut")
    repo = FakeCandidates(trigrams=[TrigramHit(a, D("0.700")), TrigramHit(b, D("0.700"))])
    result = await matcher(repo).match(
        "s1", None, ParseResult("order", (item(),), "uz", "rule"), None
    )
    assert [c.product_id for c in result.lines[0].candidates] == ["a-id", "b-id"]


async def test_a_sure_line_with_a_unit_mismatch_becomes_a_choice():
    a = product("a")
    repo = FakeCandidates(aliases=[AliasHit(a, "sut", AliasSource.MANUAL, 0)])
    result = await matcher(repo).match(
        "s1", None, ParseResult("order", (item("2", "kg", "sut"),), "uz", "rule"), None
    )
    line = result.lines[0]
    assert (line.status, line.chosen, line.notes) == ("choice", None, ("unit_mismatch",))


def test_lookup_words_skip_fragments_shorter_than_three_letters():
    assert lookup_words("un ga sut") == ["sut"]
