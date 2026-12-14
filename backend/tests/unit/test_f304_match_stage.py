from decimal import Decimal

import pytest

from app.core.inventory.entities import Availability
from app.core.voice.intake import (
    PendingMatch,
    VoiceAudioService,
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


@pytest.mark.parametrize("confidence", ["0.75", "0.60", "0.50"])
async def test_a_cautious_pick_becomes_a_choice_with_the_picked_product_first(confidence):
    picker = FakeLlmMatcher({"qatiq": LlmPick("qatiq-b", D(confidence))})
    job = PendingMatch(
        None,
        ParseResult("order", (RequestedItem("qatiq", D("1"), None),), "uz", "rule"),
        MatchResult((unknown("qatiq"),), D("0"), "operator"),
        picker,
    )
    [line] = await picked_lines(job)
    assert (line.status, line.chosen) == ("choice", None)
    assert [c.product_id for c in line.candidates] == ["qatiq-b", "qatiq-a"]
    assert "llm" in line.candidates[0].sources


async def test_a_pick_under_the_default_minimum_leaves_the_line_unknown():
    picker = FakeLlmMatcher({"qatiq": LlmPick("qatiq-b", D("0.49"))})
    job = PendingMatch(
        None,
        ParseResult("order", (RequestedItem("qatiq", D("1"), None),), "uz", "rule"),
        MatchResult((unknown("qatiq"),), D("0"), "operator"),
        picker,
    )
    [line] = await picked_lines(job)
    assert line.status == "unknown"


class StubSettings:
    def __init__(self, partial):
        self.partial = partial

    async def get(self, key, store_id):
        assert key == "voice.propose_partial"
        return self.partial


class NoOpenProposal:
    async def mergeable_for(self, store_id, customer_id, channel):
        return None


class StubRequest:
    user_id = "u1"
    channel = "app"


@pytest.mark.parametrize(
    ("lines", "partial", "intent", "proposed"),
    [
        (["choice", "unknown", "unknown"], True, "order", True),
        (["sure", "unknown"], True, "order", True),
        (["unknown", "unknown", "unknown"], True, "order", False),
        (["choice", "unknown"], False, "order", False),
        (["sure", "unknown"], True, "remove", False),
    ],
)
async def test_a_request_is_proposed_when_at_least_one_line_matched(
    lines, partial, intent, proposed
):
    service = VoiceAudioService(
        None, None, StubSettings(partial), None, None, None, None, proposals=NoOpenProposal()
    )
    matched = tuple(
        LineMatch(RequestedItem(f"p{i}", D("1"), None), status, (), None, D("1"))
        for i, status in enumerate(lines)
    )
    result = MatchResult(matched, D("0.3"), "operator")
    assert await service.proposes("s1", StubRequest(), result, intent) is proposed
