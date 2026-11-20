from decimal import Decimal

import pytest

from app.core.inventory.entities import Availability
from app.core.voice.intake import (
    PendingMatch,
    ask_picker,
    picked_lines,
    route_reason,
)
from app.core.voice.matching import (
    Candidate,
    FakeLlmMatcher,
    LineMatch,
    LlmPick,
    MatchResult,
)
from app.core.voice.parsing import LlmRejected, LlmUnavailable, ParseResult, RequestedItem

D = Decimal


def cand(pid, score="0.40"):
    return Candidate(pid, pid, pid, "piece", D(1), False, 1000, Availability.IN, D(score), ())


def unknown(phrase):
    pool = (cand(f"{phrase}-a"), cand(f"{phrase}-b", "0.30"))
    return LineMatch(RequestedItem(phrase, D("1"), None), "unknown", pool, None, D("1"), pool=pool)


def sure(phrase):
    top = cand(f"{phrase}-a", "0.95")
    return LineMatch(RequestedItem(phrase, D("1"), None), "sure", (top,), top.product_id, D("1"))


def pending(lines, picker, max_picks=5):
    parse = ParseResult("order", tuple(line.item for line in lines), "uz", "rule")
    result = MatchResult(tuple(lines), D("0"), "operator")
    return PendingMatch(None, parse, result, picker, D("0.85"), D("0.6"), max_picks)


async def test_picker_is_asked_for_at_most_llm_max_picks_lines_and_the_rest_stay_unknown():
    picker = FakeLlmMatcher({p: LlmPick(f"{p}-a", D("0.9")) for p in ("one", "two", "three")})
    lines = await picked_lines(
        pending([unknown("one"), unknown("two"), unknown("three")], picker, 2)
    )
    assert [call[0] for call in picker.calls] == ["one", "two"]
    assert [line.status for line in lines] == ["choice", "choice", "unknown"]


async def test_picker_is_not_called_when_every_line_is_sure_or_choice():
    picker = FakeLlmMatcher()
    choice = LineMatch(RequestedItem("x", None, None), "choice", (), None, None)
    await picked_lines(pending([sure("a"), choice], picker))
    assert picker.calls == []


@pytest.mark.parametrize(
    "error", [LlmUnavailable(message="down"), LlmRejected(message="no"), TimeoutError()]
)
async def test_ask_picker_keeps_the_line_unknown_on_provider_errors(error):
    assert await ask_picker(FakeLlmMatcher(error=error), "uz", unknown("one")) is None


async def test_ask_picker_lets_programming_errors_escape():
    with pytest.raises(RuntimeError):
        await ask_picker(FakeLlmMatcher(error=RuntimeError("bug")), "uz", unknown("one"))


@pytest.mark.parametrize(
    ("intent", "route", "lines", "reason"),
    [
        ("remove", "operator", [], "remove_pending"),
        ("order", "propose", [sure("a")], "proposal_pending"),
        ("order", "operator", [unknown("a")], "unknown_items"),
        ("order", "operator", [sure("a")], "low_confidence"),
        ("question", "chat", [], "chat_message"),
    ],
)
def test_route_reason(intent, route, lines, reason):
    assert route_reason(MatchResult(tuple(lines), D("0"), route), intent) == reason
