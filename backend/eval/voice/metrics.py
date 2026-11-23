import re
from dataclasses import dataclass, field
from decimal import Decimal

from app.core.catalog.search import UZ_APOSTROPHE, normalise_search_text
from app.core.voice.parsing import AMBIGUOUS_UZ_NUMBERS, NUMBER_WORDS

NON_WORD = re.compile(r"[^\w\s]")


def plain_words(text: str) -> list[str]:
    folded = text.lower().replace("\u0451", "\u0435")
    plain = normalise_search_text(folded).replace(UZ_APOSTROPHE, "")
    return NON_WORD.sub(" ", plain).split()


DIGIT_FOR_WORD: dict[str, str] = {
    word: str(value)
    for table in (NUMBER_WORDS, AMBIGUOUS_UZ_NUMBERS)
    for name, value in table.items()
    for word in plain_words(name)
}


def wer_words(text: str) -> list[str]:
    return [DIGIT_FOR_WORD.get(word, word) for word in plain_words(text)]


def word_errors(reference: str, hypothesis: str) -> tuple[int, int]:
    ref, hyp = wer_words(reference), wer_words(hypothesis)
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        previous, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            current = min(row[j] + 1, row[j - 1] + 1, previous + (r != h))
            previous, row[j] = row[j], current
    return row[len(hyp)], len(ref)


def word_error_rate(reference: str, hypothesis: str) -> float:
    errors, words = word_errors(reference, hypothesis)
    if words == 0:
        return 0.0 if not wer_words(hypothesis) else 1.0
    return errors / words


@dataclass(frozen=True)
class ExpectedItem:
    product: str
    qty: Decimal
    unit: str


@dataclass(frozen=True)
class SureLine:
    product: str
    qty: Decimal


@dataclass
class SampleResult:
    sample_id: str
    provider: str
    expected: tuple[ExpectedItem, ...]
    transcript: str = ""
    word_errors: int = 0
    reference_words: int = 0
    latency_ms: float = 0.0
    sure: tuple[SureLine, ...] = ()
    error: str | None = None

    @property
    def recalled(self) -> int:
        names = {line.product for line in self.sure}
        return sum(1 for item in self.expected if item.product in names)

    @property
    def wrong(self) -> int:
        expected = {item.product for item in self.expected}
        return sum(1 for line in self.sure if line.product not in expected)

    @property
    def qty_errors(self) -> int:
        wanted = {item.product: item.qty for item in self.expected}
        return sum(
            1 for line in self.sure if line.product in wanted and line.qty != wanted[line.product]
        )


@dataclass
class ProviderReport:
    provider: str
    results: list[SampleResult] = field(default_factory=list)

    @property
    def ok(self) -> list[SampleResult]:
        return [r for r in self.results if r.error is None]

    @property
    def failures(self) -> int:
        return len(self.results) - len(self.ok)

    @property
    def wer(self) -> float:
        words = sum(r.reference_words for r in self.ok)
        return sum(r.word_errors for r in self.ok) / words if words else 0.0

    @property
    def item_recall(self) -> float:
        expected = sum(len(r.expected) for r in self.results)
        return sum(r.recalled for r in self.ok) / expected if expected else 0.0

    @property
    def sure_lines(self) -> int:
        return sum(len(r.sure) for r in self.ok)

    @property
    def wrong_product_rate(self) -> float:
        sure = sum(len(r.sure) for r in self.ok)
        return sum(r.wrong for r in self.ok) / sure if sure else 0.0

    @property
    def qty_error_rate(self) -> float:
        right = sum(len(r.sure) - r.wrong for r in self.ok)
        return sum(r.qty_errors for r in self.ok) / right if right else 0.0

    @property
    def latency_avg_ms(self) -> float:
        values = [r.latency_ms for r in self.ok]
        return sum(values) / len(values) if values else 0.0

    @property
    def latency_p95_ms(self) -> float:
        values = sorted(r.latency_ms for r in self.ok)
        if not values:
            return 0.0
        return values[min(len(values) - 1, round(0.95 * (len(values) - 1)))]

    def summary(self) -> dict:
        return {
            "provider": self.provider,
            "samples": len(self.results),
            "failures": self.failures,
            "sure_lines": self.sure_lines,
            "wer": round(self.wer, 4),
            "item_recall": round(self.item_recall, 4),
            "wrong_product_rate": round(self.wrong_product_rate, 4),
            "qty_error_rate": round(self.qty_error_rate, 4),
            "latency_avg_ms": round(self.latency_avg_ms, 1),
            "latency_p95_ms": round(self.latency_p95_ms, 1),
        }
