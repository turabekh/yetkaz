from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, Protocol

from app.core.catalog.customer_search import SearchTerms, search_terms
from app.core.catalog.entities import AliasSource, Product
from app.core.catalog.search import UZ_APOSTROPHE, normalise_search_text
from app.core.clock import Clock
from app.core.inventory.entities import Availability
from app.core.inventory.ports import SettingsReader
from app.core.orders.placement import OrderStatus
from app.core.voice.parsing import ParseResult, RequestedItem

LineStatus = Literal["sure", "choice", "unknown"]
Route = Literal["propose", "operator", "chat"]
Source = Literal["alias", "trigram", "history", "llm"]

SCORE_PLACES = Decimal("0.001")
QTY_PLACES = Decimal("0.001")
ZERO = Decimal("0")
ONE = Decimal("1")
MANUAL_ALIAS_SCORE = Decimal("0.97")
LEARNED_ALIAS_SCORE = Decimal("0.90")
LEARNED_HIT_BONUS = Decimal("0.005")
LEARNED_HIT_CAP = 10
PARTIAL_ALIAS_SCORE = Decimal("0.80")
HISTORY_BOOST = Decimal("0.10")
FREQUENT_BOOST = Decimal("0.05")
FREQUENT_ORDERS = 3
UNIT_MISMATCH_PENALTY = Decimal("0.15")
OUT_OF_STOCK_PENALTY = Decimal("0.05")
# AI-CONTEXT: score weights are pinned by the F-304 fixed-case tests; tune thresholds instead.
KEEP_CANDIDATES = 5
SHOW_CANDIDATES = 3
TRIGRAM_LIMIT = 10
ALIAS_LIMIT = 50
CHOICE_MAX = 3
UNIT_MISMATCH_NOTE = "unit_mismatch"
OUT_OF_STOCK_NOTE = "out_of_stock"
COUNTABLE_UNITS = frozenset({"piece", "pack"})
CHOICE_WEIGHT = Decimal("0.75")
LLM_PICK_MIN = Decimal("0.50")
LLM_SURE_MIN = Decimal("0.85")
LLM_PICK_SCORE = Decimal("0.85")
LLM_SURE_BASE = Decimal("0.6")
TRIGRAM_CAP = Decimal("0.85")
MIN_FRAGMENT = 3
LLM_CANDIDATES = 10
SOURCE_ORDER: tuple[Source, ...] = ("alias", "trigram", "history", "llm")


@dataclass(frozen=True)
class AliasHit:
    product: Product
    text: str
    source: AliasSource
    hits: int


@dataclass(frozen=True)
class TrigramHit:
    product: Product
    similarity: Decimal


class CandidateRepo(Protocol):
    async def alias_hits(
        self, store_id: str, phrase: str, words: Sequence[str], limit: int
    ) -> list[AliasHit]: ...

    async def trigram_hits(
        self, store_id: str, terms: SearchTerms, min_similarity: Decimal, limit: int
    ) -> list[TrigramHit]: ...

    async def purchase_counts(
        self,
        store_id: str,
        customer_id: str,
        since: datetime,
        excluded_status: str,
        product_ids: Collection[str],
    ) -> dict[str, int]: ...


class AvailabilityReader(Protocol):
    async def availability_for(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, Availability]: ...


@dataclass(frozen=True)
class MatchThresholds:
    sure: Decimal = Decimal("0.80")
    gap: Decimal = Decimal("0.15")
    choice_min: Decimal = Decimal("0.45")
    choice_spread: Decimal = Decimal("0.15")
    auto: Decimal = Decimal("0.70")


@dataclass(frozen=True)
class Candidate:
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    step: Decimal
    is_weighed: bool
    price: int
    availability: Availability
    score: Decimal
    sources: tuple[Source, ...]


@dataclass(frozen=True)
class LineMatch:
    item: RequestedItem
    status: LineStatus
    candidates: tuple[Candidate, ...]
    chosen: str | None
    qty: Decimal | None
    notes: tuple[str, ...] = ()
    pool: tuple[Candidate, ...] = ()


@dataclass(frozen=True)
class MatchResult:
    lines: tuple[LineMatch, ...]
    confidence: Decimal
    route: Route


@dataclass
class _Draft:
    product: Product
    base: Decimal
    sources: set[Source] = field(default_factory=set)


def clamp(score: Decimal) -> Decimal:
    return max(ZERO, min(ONE, score)).quantize(SCORE_PLACES, ROUND_HALF_UP)


def alias_score(phrase: str, hit: AliasHit) -> Decimal | None:
    alias = normalise_search_text(hit.text)
    if not alias:
        return None
    if alias == phrase:
        if hit.source == AliasSource.MANUAL:
            return MANUAL_ALIAS_SCORE
        return LEARNED_ALIAS_SCORE + min(hit.hits, LEARNED_HIT_CAP) * LEARNED_HIT_BONUS
    phrase_words, alias_words = set(phrase.split(" ")), set(alias.split(" "))
    if alias_words <= phrase_words or phrase_words <= alias_words:
        return PARTIAL_ALIAS_SCORE
    return None


def unit_value(product: Product | Candidate) -> str:
    return product.unit if isinstance(product.unit, str) else product.unit.value


def unit_compatible(unit: str | None, product: Product | Candidate) -> bool:
    if unit is None or unit == unit_value(product):
        return True
    if unit in COUNTABLE_UNITS and unit_value(product) in COUNTABLE_UNITS:
        return True
    return unit == "kg" and product.is_weighed


def history_boost(orders: int) -> Decimal:
    if orders <= 0:
        return ZERO
    return HISTORY_BOOST + (FREQUENT_BOOST if orders >= FREQUENT_ORDERS else ZERO)


def adjusted_score(
    base: Decimal, orders: int, unit_ok: bool, availability: Availability
) -> Decimal:
    score = base + history_boost(orders)
    if not unit_ok:
        score -= UNIT_MISMATCH_PENALTY
    if availability == Availability.OUT:
        score -= OUT_OF_STOCK_PENALTY
    return clamp(score)


def classify(
    candidates: Sequence[Candidate], thresholds: MatchThresholds
) -> tuple[LineStatus, tuple[Candidate, ...]]:
    if not candidates:
        return "unknown", ()
    top = candidates[0].score
    second = candidates[1].score if len(candidates) > 1 else ZERO
    if top >= thresholds.sure and top - second >= thresholds.gap:
        return "sure", tuple(candidates[:SHOW_CANDIDATES])
    close = [
        c
        for c in candidates
        if c.score >= thresholds.choice_min and top - c.score <= thresholds.choice_spread
    ]
    if 2 <= len(close) <= CHOICE_MAX:
        return "choice", tuple(close)
    return "unknown", tuple(candidates[:SHOW_CANDIDATES])


def normalise_qty(
    item: RequestedItem, product: Product | Candidate
) -> tuple[Decimal, tuple[str, ...]]:
    if item.qty is None:
        return product.step, ()
    if not unit_compatible(item.unit, product):
        return item.qty.quantize(QTY_PLACES), (UNIT_MISMATCH_NOTE,)
    if product.is_weighed:
        return item.qty.quantize(QTY_PLACES), ()
    steps = (item.qty / product.step).quantize(ONE, ROUND_HALF_UP)
    return (max(steps, ONE) * product.step).quantize(QTY_PLACES), ()


def request_confidence(
    lines: Sequence[LineMatch], transcript_confidence: Decimal | None
) -> Decimal:
    if not lines:
        return ZERO
    transcript = ONE if transcript_confidence is None else Decimal(str(transcript_confidence))
    sure = sum(1 for line in lines if line.status == "sure")
    choice = sum(1 for line in lines if line.status == "choice")
    weighted = Decimal(sure) + CHOICE_WEIGHT * Decimal(choice)
    return clamp(weighted / Decimal(len(lines)) * transcript)


def route_for(
    intent: str, lines: Sequence[LineMatch], confidence: Decimal, thresholds: MatchThresholds
) -> Route:
    if intent in ("question", "other"):
        return "chat"
    if intent == "remove" or not lines:
        return "operator"
    if any(line.status == "unknown" for line in lines):
        return "operator"
    if confidence < thresholds.auto:
        return "operator"
    return "propose"


def lookup_words(phrase: str) -> list[str]:
    words: list[str] = []
    for word in phrase.split(" "):
        fragment = max(word.split(UZ_APOSTROPHE), key=len)
        if len(fragment) >= MIN_FRAGMENT and fragment not in words:
            words.append(fragment)
    return words


@dataclass
class CatalogMatcher:
    repo: CandidateRepo
    inventory: AvailabilityReader
    settings: SettingsReader
    clock: Clock

    async def thresholds(self, store_id: str) -> MatchThresholds:
        async def read(key: str) -> Decimal:
            return Decimal(str(await self.settings.get(key, store_id)))

        return MatchThresholds(
            sure=await read("voice.match_sure"),
            gap=await read("voice.match_gap"),
            choice_min=await read("voice.match_choice_min"),
            choice_spread=await read("voice.match_choice_spread"),
            auto=await read("voice.auto_threshold"),
        )

    async def match(
        self,
        store_id: str,
        customer_id: str | None,
        parsed: ParseResult,
        transcript_confidence: Decimal | None,
    ) -> MatchResult:
        thresholds = await self.thresholds(store_id)
        lines: list[LineMatch] = []
        if parsed.intent not in ("question", "other"):
            for item in parsed.items:
                lines.append(await self.match_item(store_id, customer_id, item, thresholds))
        confidence = request_confidence(lines, transcript_confidence)
        route = route_for(parsed.intent, lines, confidence, thresholds)
        return MatchResult(tuple(lines), confidence, route)

    async def drafts(self, store_id: str, phrase: str) -> dict[str, _Draft]:
        drafts: dict[str, _Draft] = {}

        def add(product: Product, score: Decimal, source: Source) -> None:
            draft = drafts.setdefault(product.id, _Draft(product, ZERO))
            draft.base = max(draft.base, score)
            draft.sources.add(source)

        for hit in await self.repo.alias_hits(store_id, phrase, lookup_words(phrase), ALIAS_LIMIT):
            score = alias_score(phrase, hit)
            if score is not None:
                add(hit.product, score, "alias")
        min_similarity = Decimal(
            str(await self.settings.get("catalog.search_min_similarity", store_id))
        )
        terms = search_terms(phrase)
        for trigram in await self.repo.trigram_hits(store_id, terms, min_similarity, TRIGRAM_LIMIT):
            add(trigram.product, min(trigram.similarity, TRIGRAM_CAP), "trigram")
        return drafts

    async def match_item(
        self,
        store_id: str,
        customer_id: str | None,
        item: RequestedItem,
        thresholds: MatchThresholds,
    ) -> LineMatch:
        phrase = normalise_search_text(item.phrase)
        drafts = await self.drafts(store_id, phrase) if phrase else {}
        ids = list(drafts)
        orders: dict[str, int] = {}
        if customer_id is not None and ids:
            days = int(await self.settings.get("catalog.buy_again_days", store_id))
            orders = await self.repo.purchase_counts(
                store_id,
                customer_id,
                self.clock.now() - timedelta(days=days),
                OrderStatus.CANCELLED.value,
                ids,
            )
        availability = await self.inventory.availability_for(store_id, ids) if ids else {}
        candidates: list[Candidate] = []
        for draft in drafts.values():
            product = draft.product
            sources = set(draft.sources)
            count = orders.get(product.id, 0)
            if count > 0:
                sources.add("history")
            state = availability.get(product.id, Availability.OUT)
            candidates.append(
                Candidate(
                    product.id,
                    product.name_uz,
                    product.name_ru,
                    product.unit.value,
                    product.step,
                    product.is_weighed,
                    product.price,
                    state,
                    adjusted_score(draft.base, count, unit_compatible(item.unit, product), state),
                    tuple(s for s in SOURCE_ORDER if s in sources),
                )
            )
        candidates.sort(
            key=lambda c: (-c.score, c.availability == Availability.OUT, c.name_uz, c.product_id)
        )
        status, shown = classify(candidates[:KEEP_CANDIDATES], thresholds)
        if status == "unknown":
            return LineMatch(
                item, status, shown, None, item.qty, pool=tuple(candidates[:LLM_CANDIDATES])
            )
        if status != "sure":
            return LineMatch(item, status, shown, None, item.qty)
        return sure_line(item, shown)

    async def finish(
        self,
        store_id: str,
        parsed: ParseResult,
        lines: Sequence[LineMatch],
        transcript_confidence: Decimal | None,
    ) -> MatchResult:
        thresholds = await self.thresholds(store_id)
        confidence = request_confidence(lines, transcript_confidence)
        return MatchResult(
            tuple(lines), confidence, route_for(parsed.intent, lines, confidence, thresholds)
        )


def sure_line(item: RequestedItem, shown: tuple[Candidate, ...]) -> LineMatch:
    qty, notes = normalise_qty(item, shown[0])
    if shown[0].availability == Availability.OUT:
        notes = (*notes, OUT_OF_STOCK_NOTE)
    if notes:
        return LineMatch(item, "choice", shown, None, item.qty, notes)
    return LineMatch(item, "sure", shown, shown[0].product_id, qty, notes)


@dataclass(frozen=True)
class LlmPick:
    product_id: str | None
    confidence: Decimal


class LlmProductPicker(Protocol):
    name: str

    async def pick(
        self, phrase: str, language: str | None, candidates: Sequence[Candidate]
    ) -> LlmPick: ...


def apply_pick(
    line: LineMatch,
    pick: LlmPick | None,
    pick_min: Decimal = LLM_PICK_MIN,
    sure_base: Decimal = LLM_SURE_BASE,
    sure_min: Decimal = LLM_SURE_MIN,
) -> LineMatch:
    if line.status != "unknown" or pick is None or not isinstance(pick.product_id, str):
        return line
    if not isinstance(pick.confidence, Decimal) or not pick.confidence.is_finite():
        return line
    if pick.confidence < pick_min:
        return line
    picked = next((c for c in line.pool if c.product_id == pick.product_id), None)
    if picked is None:
        return line
    top = replace(
        picked,
        score=clamp(max(picked.score, LLM_PICK_SCORE)),
        sources=tuple(s for s in SOURCE_ORDER if s in {*picked.sources, "llm"}),
    )
    rest = tuple(c for c in line.pool if c.product_id != pick.product_id)
    shown = (top, *rest[: SHOW_CANDIDATES - 1])
    if picked.score >= sure_base and pick.confidence >= sure_min:
        return sure_line(line.item, shown)
    return LineMatch(line.item, "choice", shown, None, line.item.qty)


@dataclass
class FakeLlmMatcher:
    answers: dict[str, LlmPick] = field(default_factory=dict)
    error: Exception | None = None
    calls: list[tuple[str, str | None, tuple[str, ...]]] = field(default_factory=list)
    name: str = "fake"

    async def pick(
        self, phrase: str, language: str | None, candidates: Sequence[Candidate]
    ) -> LlmPick:
        self.calls.append((phrase, language, tuple(c.product_id for c in candidates)))
        if self.error is not None:
            raise self.error
        return self.answers.get(phrase, LlmPick(None, ZERO))
