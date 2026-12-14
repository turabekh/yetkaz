from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from app.core.errors import DomainError
from app.core.settings.service import SettingsService
from app.core.voice.proposals import ProposalService, ProposalView, ViewLine

UZ_ONES = ("nol", "bir", "ikki", "uch", "to'rt", "besh", "olti", "yetti", "sakkiz", "to'qqiz")
UZ_TENS = (
    "",
    "o'n",
    "yigirma",
    "o'ttiz",
    "qirq",
    "ellik",
    "oltmish",
    "yetmish",
    "sakson",
    "to'qson",
)
UZ_SCALES = ((1_000_000_000, "milliard"), (1_000_000, "million"), (1_000, "ming"))
UZ_UNITS = {"kg": "kilo", "l": "litr", "piece": "dona", "pack": "o'ram"}
HALF = Decimal("0.5")
MAX_SPOKEN_LINES = 12
MAX_CACHED = 64


@dataclass(frozen=True)
class SpokenAudio:
    data: bytes
    mime: str


class TextToSpeech(Protocol):
    name: str

    async def speak(self, text: str, language: str) -> SpokenAudio: ...


class TtsUnavailable(DomainError):
    code = "voice.tts_unavailable"
    status = 503
    default_message = "Reading the order aloud is not available right now."


TtsSelector = Callable[[SettingsService, str], Awaitable[TextToSpeech | None]]


def uz_below_thousand(value: int) -> list[str]:
    words: list[str] = []
    hundreds, rest = divmod(value, 100)
    if hundreds:
        words.extend([UZ_ONES[hundreds], "yuz"] if hundreds > 1 else ["bir yuz"])
    tens, ones = divmod(rest, 10)
    if tens:
        words.append(UZ_TENS[tens])
    if ones:
        words.append(UZ_ONES[ones])
    return words


def uz_number(value: int) -> str:
    if value < 0:
        return "minus " + uz_number(-value)
    if value == 0:
        return UZ_ONES[0]
    words: list[str] = []
    rest = value
    for scale, name in UZ_SCALES:
        count, rest = divmod(rest, scale)
        if count:
            words.extend([*uz_below_thousand(count), name])
    words.extend(uz_below_thousand(rest))
    return " ".join(words)


def uz_qty(qty: Decimal) -> str:
    whole = int(qty)
    part = qty - whole
    if part == 0:
        return uz_number(whole)
    if part == HALF:
        return "yarim" if whole == 0 else f"{uz_number(whole)} yarim"
    return f"{qty.normalize():f}".replace(".", ",")


def uz_line(line: ViewLine) -> str:
    qty = uz_qty(line.qty or Decimal(1))
    unit = UZ_UNITS.get(line.unit or "", "")
    return " ".join(part for part in (qty, unit, line.name or line.phrase) if part)


def uz_speech(view: ProposalView) -> str:
    sure = [line for line in view.lines if line.status == "sure"][:MAX_SPOKEN_LINES]
    parts: list[str] = []
    if sure:
        parts.append("Buyurtmangiz: " + ", ".join(uz_line(line) for line in sure) + ".")
    for line in view.lines:
        if line.status == "unknown" and line.phrase:
            parts.append(f"{line.phrase} — buni tushunmadim.")
    if view.unresolved:
        parts.append("Ba'zi mahsulotlarni ekranda tanlang.")
    if not sure:
        return " ".join(parts)
    if view.total is not None:
        parts.append(f"Jami {uz_number(view.total)} so'm.")
    else:
        parts.append(f"Mahsulotlar {uz_number(view.subtotal)} so'm.")
    if view.can_confirm and view.total is not None:
        parts.append("Tasdiqlaysizmi?")
    return " ".join(parts)


def ru_speech(view: ProposalView) -> str:
    sure = [line for line in view.lines if line.status == "sure"][:MAX_SPOKEN_LINES]
    parts: list[str] = []
    if sure:
        items = "; ".join(
            f"{line.name or line.phrase} — {line.qty_text or ''}".strip() for line in sure
        )
        parts.append(f"Ваш заказ: {items}.")
    for line in view.lines:
        if line.status == "unknown" and line.phrase:
            parts.append(f"{line.phrase} — это я не понял.")
    if view.unresolved:
        parts.append("Выберите некоторые товары на экране.")
    if not sure:
        return " ".join(parts)
    if view.total is not None:
        parts.append(f"Итого {view.total} сум.")
    else:
        parts.append(f"Товары {view.subtotal} сум.")
    if view.can_confirm and view.total is not None:
        parts.append("Подтверждаете?")
    return " ".join(parts)


def proposal_speech(view: ProposalView) -> str:
    return ru_speech(view) if view.locale == "ru" else uz_speech(view)


@dataclass
class ReadbackService:
    proposals: ProposalService
    settings: SettingsService
    select: TtsSelector
    cache: dict[tuple[str, str, str], SpokenAudio] = field(default_factory=dict)

    async def speech(
        self, store_id: str, customer_id: str, proposal_id: str, locale: str
    ) -> SpokenAudio:
        proposal = await self.proposals.owned(store_id, customer_id, proposal_id, lock=False)
        key = (proposal.id, proposal.revision, locale)
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        speaker = await self.select(self.settings, store_id)
        if speaker is None:
            raise TtsUnavailable()
        text = proposal_speech(await self.proposals.render(proposal, locale))
        if not text:
            raise TtsUnavailable()
        audio = await speaker.speak(text, locale)
        while len(self.cache) >= MAX_CACHED:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = audio
        return audio
