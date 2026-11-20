import re
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Literal, Protocol, cast

from app.core.catalog.search import normalise_search_text
from app.core.errors import DomainError

Intent = Literal["order", "add", "remove", "question", "other"]
ParsedUnit = Literal["piece", "kg", "l", "pack"]
INTENTS: tuple[str, ...] = ("order", "add", "remove", "question", "other")
PARSED_UNITS: tuple[str, ...] = ("piece", "kg", "l", "pack")
THOUSANDTH = Decimal("0.001")


@dataclass(frozen=True)
class RequestedItem:
    phrase: str
    qty: Decimal | None
    unit: ParsedUnit | None
    note: str | None = None


@dataclass(frozen=True)
class ParseContext:
    open_proposal: bool = False
    language: str | None = None


@dataclass(frozen=True)
class ParseResult:
    intent: Intent
    items: tuple[RequestedItem, ...]
    language: str | None
    parser: str
    removed: tuple[RequestedItem, ...] = ()
    confident: bool = True


class OrderParser(Protocol):
    name: str

    async def parse(self, text: str, context: ParseContext) -> ParseResult: ...


class LlmOrderParser(Protocol):
    name: str
    model: str | None

    async def parse(self, text: str, context: ParseContext) -> ParseResult: ...


class LlmUnavailable(DomainError):
    code = "voice.llm_unavailable"
    status = 503
    default_message = "The order parser is temporarily unavailable."


class LlmRejected(DomainError):
    code = "voice.llm_rejected"
    status = 422
    default_message = "The order parser could not read this message."


@dataclass
class FakeLlmOrderParser:
    name: str = "fake"
    model: str | None = None
    script: list[ParseResult | Exception] = field(default_factory=list)
    calls: list[tuple[str, ParseContext]] = field(default_factory=list)

    def next_result(self, result: ParseResult) -> None:
        self.script.append(result)

    def next_error(self, error: Exception) -> None:
        self.script.append(error)

    async def parse(self, text: str, context: ParseContext) -> ParseResult:
        self.calls.append((text, context))
        if not self.script:
            return ParseResult("other", (), context.language, "llm")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


A = chr(0x02BB)

UZ_NUMBERS: dict[str, int] = {
    "bir": 1,
    "ikki": 2,
    "uch": 3,
    f"to{A}rt": 4,
    "besh": 5,
    "olti": 6,
    "yetti": 7,
    "sakkiz": 8,
    f"to{A}qqiz": 9,
    f"o{A}n": 10,
    "yigirma": 20,
    f"o{A}ttiz": 30,
    "qirq": 40,
    "ellik": 50,
    "oltmish": 60,
    "yetmish": 70,
    "sakson": 80,
    f"to{A}qson": 90,
    "yuz": 100,
    "ming": 1000,
    "бир": 1,
    "икки": 2,
    "уч": 3,
    "тўрт": 4,
    "турт": 4,
    "беш": 5,
    "олти": 6,
    "етти": 7,
    "саккиз": 8,
    "тўққиз": 9,
    "ўн": 10,
    "йигирма": 20,
    "ўттиз": 30,
    "қирқ": 40,
    "эллик": 50,
    "юз": 100,
    "минг": 1000,
}

AMBIGUOUS_UZ_NUMBERS: dict[str, int] = {"on": 10, "tort": 4, "toqqiz": 9, "ottiz": 30, "toqson": 90}

RU_NUMBERS: dict[str, int] = {
    "один": 1,
    "одна": 1,
    "одну": 1,
    "одно": 1,
    "два": 2,
    "две": 2,
    "три": 3,
    "четыре": 4,
    "пять": 5,
    "шесть": 6,
    "семь": 7,
    "восемь": 8,
    "девять": 9,
    "десять": 10,
    "одиннадцать": 11,
    "двенадцать": 12,
    "тринадцать": 13,
    "четырнадцать": 14,
    "пятнадцать": 15,
    "шестнадцать": 16,
    "семнадцать": 17,
    "восемнадцать": 18,
    "девятнадцать": 19,
    "двадцать": 20,
    "тридцать": 30,
    "сорок": 40,
    "пятьдесят": 50,
    "шестьдесят": 60,
    "семьдесят": 70,
    "восемьдесят": 80,
    "девяносто": 90,
    "сто": 100,
    "двести": 200,
    "триста": 300,
    "четыреста": 400,
    "пятьсот": 500,
    "шестьсот": 600,
    "семьсот": 700,
    "восемьсот": 800,
    "девятьсот": 900,
    "тысяча": 1000,
    "тысячу": 1000,
    "пару": 2,
    "пара": 2,
    "дюжина": 12,
    "дюжину": 12,
}

NUMBER_WORDS: dict[str, int] = {**UZ_NUMBERS, **RU_NUMBERS}

FRACTION_WORDS: dict[str, Decimal] = {
    "yarim": Decimal("0.5"),
    "ярим": Decimal("0.5"),
    "chorak": Decimal("0.25"),
    "пол": Decimal("0.5"),
    "половина": Decimal("0.5"),
    "половину": Decimal("0.5"),
    "полтора": Decimal("1.5"),
    "полторы": Decimal("1.5"),
}

UNIT_WORDS: dict[str, str] = {
    "kilo": "kg",
    "kg": "kg",
    "kilogramm": "kg",
    "kilogram": "kg",
    "кило": "kg",
    "кг": "kg",
    "килограмм": "kg",
    "килограмма": "kg",
    "килограммов": "kg",
    "gramm": "g",
    "gram": "g",
    "g": "g",
    "gr": "g",
    "грамм": "g",
    "грамма": "g",
    "граммов": "g",
    "\u0433\u0440": "g",
    "\u0433": "g",
    "litr": "l",
    "l": "l",
    "литр": "l",
    "литра": "l",
    "литров": "l",
    "л": "l",
    "ml": "ml",
    "millilitr": "ml",
    "мл": "ml",
    "миллилитров": "ml",
    "dona": "piece",
    "дона": "piece",
    "та": "piece",
    "ta": "piece",
    "tta": "piece",
    "shisha": "piece",
    "штук": "piece",
    "штука": "piece",
    "штуки": "piece",
    "штуку": "piece",
    "шт": "piece",
    "бутылка": "piece",
    "бутылки": "piece",
    "бутылку": "piece",
    "бутылок": "piece",
    "pachka": "pack",
    "quti": "pack",
    "пачка": "pack",
    "пачки": "pack",
    "пачку": "pack",
    "пачек": "pack",
    "упаковка": "pack",
    "упаковки": "pack",
    "упаковку": "pack",
    "коробка": "pack",
    "коробки": "pack",
    "коробку": "pack",
}

SEPARATOR_WORDS = frozenset({"va", "и", "ham", "yana", "ещё", "еще", "также", "потом", "keyin"})

FILLER_WORDS = frozenset(
    {
        "menga",
        "bizga",
        "iltimos",
        "kerak",
        "bering",
        "beringlar",
        "bersangiz",
        "yuboring",
        "keltiring",
        "olib",
        "keling",
        f"qo{A}shing",
        f"qo{A}sh",
        "salom",
        "assalomu",
        "alaykum",
        "rahmat",
        "xop",
        "mayli",
        "endi",
        "ham",
        "eee",
        "ee",
        "yetkazib",
        "qiling",
        "qilib",
        f"bo{A}lsa",
        "hammasi",
        "ok",
        "ок",
        f"xo{A}p",
        "nima",
        "gap",
        "kerakli",
        "narsalar",
        f"qo{A}ying",
        "\u0443",
        "вас",
        "на",
        "что",
        "забудьте",
        "забудь",
        "unutmang",
        "mmm",
        "hmm",
        "мне",
        "нам",
        "пожалуйста",
        "нужно",
        "нужна",
        "нужен",
        "нужны",
        "надо",
        "хочу",
        "хотел",
        "хотела",
        "бы",
        "дайте",
        "привезите",
        "добавь",
        "добавьте",
        "заказать",
        "можно",
        "привет",
        "здравствуйте",
        "спасибо",
        "ну",
        "вот",
        "э",
        "ээ",
        "эээ",
    }
)

QUESTION_WORDS = frozenset(
    {
        "bormi",
        "bor",
        "berasizlarmi",
        "berasizmi",
        "mi",
        "qancha",
        "necha",
        "pul",
        "turadi",
        "narxi",
        "nechpul",
        "есть",
        "ли",
        "сколько",
        "стоит",
        "стоят",
        "почём",
        "почем",
        "цена",
        "какая",
    }
)

NEGATION = "\x00neg"
DROP = "\x00drop"

NEGATION_SINGLE = frozenset(
    {
        "tashla",
        "tashlang",
        "tashlab",
        "kerakmas",
        f"o{A}chir",
        f"o{A}chiring",
        f"o{A}chirib",
        "убери",
        "уберите",
        "удали",
        "удалите",
        "убрать",
        "удалить",
    }
)
NEGATION_PAIRS: dict[tuple[str, str], str] = {
    ("kerak", "emas"): NEGATION,
    ("не", "надо"): NEGATION,
    ("не", "нужно"): NEGATION,
    ("не", "нужен"): NEGATION,
    ("не", "нужна"): NEGATION,
    ("не", "нужны"): NEGATION,
    ("не", "забудьте"): DROP,
    ("не", "забудь"): DROP,
}

MONEY_WORDS = frozenset(
    {
        f"so{A}m",
        f"so{A}mlik",
        f"so{A}mga",
        "som",
        "somlik",
        "sum",
        "сум",
        "сума",
        "сумов",
        "сумлик",
        "сўм",
        "сўмлик",
    }
)
HALF_UNITS: dict[str, str] = {"полкило": "kg", "полкилограмма": "kg", "поллитра": "l"}
HALF_COUNTERS = frozenset({"yarimta", "яримта"})
SIZE_WORD = re.compile(
    r"(?:litr|kilo|kilogramm|gramm|gram|kg|l|ml|gr|foiz)li[k]?|foiz"
    r"|(?:\u043b\u0438\u0442\u0440|\u0433\u0440\u0430\u043c\u043c|\u043a\u0438\u043b\u043e\u0433\u0440\u0430\u043c\u043c)\u043e\u0432(?:\u044b\u0439|\u0430\u044f|\u0443\u044e|\u043e\u0439|\u043e\u0435|\u044b\u0435|\u044b\u0445)"
)
MAX_QTY = Decimal(10000)
MAX_CONFIDENT_WORDS = 5
QUESTION_PATTERN = re.compile(
    r"\?|\bbormi\b|\bbor mi\b|\bqancha\b|\bnecha pul\b|\bnechpul\b|\bnarxi\b"
    r"|есть ли|сколько|почём|почем|какая цена"
)
ADD_PATTERN = re.compile(
    rf"\byana\b|\u0435\u0449\u0451|"
    rf"\b\u0435\u0449\u0435\b|\u0434\u043e\u0431\u0430\u0432|\bqo{A}sh"
)
TOKEN = re.compile(
    r"\d{1,3}(?: \d{3})+(?![\d.,])"
    r"|\d+(?:[.,]\d+)?-[^\W\d_]+"
    r"|\d+(?:/\d+|[.,]\d+)?[^\W\d_]*"
    r"|[^\W\d_]+(?:-[^\W\d_]+)*"
    r"|[-,;\n.!?:%]"
)
NUMBER_TOKEN = re.compile(r"\d+(?:[.,]\d+)?|\d{1,3}(?: \d{3})+|\d+/\d+")
GLUED = re.compile(r"(\d+(?:/\d+|[.,]\d+)?)(-?)([^\W\d_]+)")
PUNCTUATION = frozenset({",", ";", "\n", ".", "!", "?", ":"})
CYRILLIC = re.compile(r"[\u0430-\u044f\u0451]")
LATIN = re.compile(r"[a-z]")


def _is_number(token: str) -> bool:
    return NUMBER_TOKEN.fullmatch(token) is not None


def _decimal(token: str) -> Decimal:
    if "/" in token:
        top, bottom = token.split("/")
        return Decimal(top) / Decimal(bottom) if int(bottom) else Decimal(0)
    return Decimal(token.replace(" ", "").replace(",", "."))


def _split_counter(token: str) -> int | None:
    if token in ("bitta", "битта"):
        return 1
    for suffix in ("tta", "ta", "тта", "та"):
        stem = token[: -len(suffix)]
        if token.endswith(suffix) and stem:
            if stem in UZ_NUMBERS:
                return UZ_NUMBERS[stem]
            if stem in AMBIGUOUS_UZ_NUMBERS:
                return AMBIGUOUS_UZ_NUMBERS[stem]
    return None


def _number_word(tokens: list[str], i: int) -> int | None:
    token = tokens[i]
    if token in NUMBER_WORDS:
        return NUMBER_WORDS[token]
    if token in AMBIGUOUS_UZ_NUMBERS and i + 1 < len(tokens):
        following = tokens[i + 1]
        if (
            following in NUMBER_WORDS
            or following in AMBIGUOUS_UZ_NUMBERS
            or _split_counter(following) is not None
        ):
            return AMBIGUOUS_UZ_NUMBERS[token]
    return None


def _is_quantity_start(tokens: list[str], i: int) -> bool:
    token = tokens[i]
    return (
        _is_number(token)
        or _number_word(tokens, i) is not None
        or token in FRACTION_WORDS
        or token in HALF_UNITS
        or token in HALF_COUNTERS
        or _split_counter(token) is not None
    )


def _add_number(current: int, value: int) -> int | None:
    if value == 100 and current < 10:
        return max(current, 1) * 100
    if value == 1000:
        return max(current, 1) * 1000
    if current == 0:
        return value
    if current % 100 == 0 and value < 100:
        return current + value
    if current % 10 == 0 and value < 10:
        return current + value
    return None


def _raw(tokens: list[str], start: int, end: int) -> str:
    return " ".join(tokens[start:end]).replace(" - ", "-")


def _size_end(tokens: list[str], i: int) -> int | None:
    j = i
    if _is_number(tokens[j]):
        j += 1
    else:
        while j < len(tokens) and (
            _number_word(tokens, j) is not None or tokens[j] in FRACTION_WORDS
        ):
            j += 1
    if j == i:
        return None
    if j < len(tokens) and tokens[j] == "-":
        j += 1
    if j < len(tokens) and SIZE_WORD.fullmatch(tokens[j]):
        return j + 1
    return None


@dataclass
class _Quantity:
    qty: Decimal | None
    unit: str | None
    end: int
    note: str | None = None
    doubtful: bool = False


def _base(qty: Decimal | None, unit: str | None) -> tuple[Decimal | None, str | None]:
    if unit == "g":
        return (qty / 1000 if qty is not None else None), "kg"
    if unit == "ml":
        return (qty / 1000 if qty is not None else None), "l"
    return qty, unit


def _read_number(tokens: list[str], i: int) -> tuple[Decimal | None, str | None, int]:
    whole = 0
    seen = False
    while i < len(tokens):
        token = tokens[i]
        if _is_number(token) and not seen:
            return _decimal(token), None, i + 1
        counter = _split_counter(token)
        if counter is not None:
            combined = _add_number(whole, counter)
            if combined is None:
                break
            return Decimal(combined), "piece", i + 1
        value = _number_word(tokens, i)
        if value is None:
            break
        combined = _add_number(whole, value)
        if combined is None:
            break
        whole, seen = combined, True
        i += 1
    return (Decimal(whole) if seen else None), None, i


def _read_quantity(tokens: list[str], start: int) -> _Quantity:
    qty, unit, i = _read_number(tokens, start)
    if (
        qty is not None
        and i + 1 < len(tokens)
        and tokens[i] == "-"
        and _is_quantity_start(tokens, i + 1)
    ):
        upper = _read_quantity(tokens, i + 1)
        if upper.qty is not None:
            unit = upper.unit or unit
            return _Quantity(qty, unit, upper.end, _raw(tokens, start, upper.end), True)
    while i < len(tokens):
        token = tokens[i]
        if token in MONEY_WORDS and qty is not None:
            return _Quantity(None, None, i + 1, _raw(tokens, start, i + 1), True)
        if token in HALF_UNITS:
            qty = (qty or Decimal(1)) * Decimal("0.5")
            unit = HALF_UNITS[token]
        elif token in HALF_COUNTERS:
            qty = (qty or Decimal(0)) + Decimal("0.5")
        elif token in ("yarim", "ярим", "половиной") or (
            token == "\u0441"
            and i + 1 < len(tokens)
            and tokens[i + 1] == "п\u043eл\u043eвин\u043eй"
        ):
            if token == "\u0441":
                i += 1
            qty = (qty + Decimal("0.5")) if qty is not None else Decimal("0.5")
        elif token == "chorak":
            qty = (qty * Decimal("0.25")) if qty is not None else Decimal("0.25")
        elif token in FRACTION_WORDS and qty is None:
            qty = FRACTION_WORDS[token]
        elif token in UNIT_WORDS and unit in (None, "piece"):
            unit = UNIT_WORDS[token]
            if qty is None:
                qty = Decimal(1)
        else:
            break
        i += 1
    qty, unit = _base(qty, unit)
    if qty is not None and not (Decimal(0) < qty <= MAX_QTY):
        return _Quantity(None, None, i, _raw(tokens, start, i), True)
    return _Quantity(qty, unit, i)


def _split_token(token: str) -> list[str]:
    glued = GLUED.fullmatch(token)
    if glued:
        number, dash, letters = glued.groups()
        if letters in UNIT_WORDS or letters in MONEY_WORDS or SIZE_WORD.fullmatch(letters):
            return [number, "-", letters] if dash else [number, letters]
        return [token]
    if "-" in token and not token.startswith("-"):
        parts = token.split("-")
        if all(part in NUMBER_WORDS for part in parts):
            return [parts[0], "-", *parts[1:]] if len(parts) == 2 else parts
        if parts[0] == "пол" and len(parts) == 2:
            return ["пол", parts[1]]
    return [token]


def _tokens(text: str) -> list[str]:
    out: list[str] = []
    for token in TOKEN.findall(text):
        if token == "%" and out and _is_number(out[-1]):
            out[-1] = f"{out[-1]}%"
            continue
        out.extend(_split_token(token))
    marked: list[str] = []
    i = 0
    while i < len(out):
        pair = (out[i], out[i + 1]) if i + 1 < len(out) else None
        if pair in NEGATION_PAIRS:
            marked.append(NEGATION_PAIRS[pair])
            i += 2
            continue
        marked.append(NEGATION if out[i] in NEGATION_SINGLE else out[i])
        i += 1
    return marked


def _language(text: str, fallback: str | None) -> str | None:
    cyr = len(CYRILLIC.findall(text))
    lat = len(LATIN.findall(text))
    if cyr == 0 and lat == 0:
        return fallback
    return "ru" if cyr > lat else "uz"


@dataclass
class _Draft:
    words: list[str] = field(default_factory=list)
    qty: Decimal | None = None
    unit: str | None = None
    quantified: bool = False
    qty_after_words: bool = False
    note: str | None = None
    raw: str = ""
    negated: bool = False

    def item(self) -> RequestedItem:
        qty = self.qty.quantize(THOUSANDTH) if self.qty is not None else None
        return RequestedItem(
            " ".join(self.words), qty, cast(ParsedUnit | None, self.unit), self.note
        )


@dataclass
class _Built:
    item: RequestedItem
    negated: bool


@dataclass
class _Reading:
    built: list[_Built] = field(default_factory=list)
    doubtful: bool = False
    negation_seen: bool = False


def _join_note(first: str | None, second: str) -> str:
    return f"{first}; {second}" if first else second


def _attach_orphan(reading: _Reading, draft: _Draft) -> None:
    reading.doubtful = reading.doubtful or draft.note is not None
    if not reading.built:
        reading.doubtful = True
        return
    previous = reading.built[-1]
    item = previous.item
    if item.qty is None and draft.qty is not None and item.note is None:
        qty = draft.qty.quantize(THOUSANDTH)
        unit = cast(ParsedUnit | None, draft.unit)
        previous.item = RequestedItem(item.phrase, qty, unit, item.note)
        return
    reading.doubtful = True
    if draft.qty is not None and draft.unit in ("kg", "l") and item.unit in (None, "piece"):
        previous.item = RequestedItem(f"{item.phrase} {draft.raw}", item.qty, item.unit, item.note)
        return
    note = _join_note(item.note, draft.raw)
    previous.item = RequestedItem(item.phrase, item.qty, item.unit, note)


def _read_items(tokens: list[str], skip: frozenset[str]) -> _Reading:
    reading = _Reading()
    draft = _Draft()

    def close() -> None:
        nonlocal draft
        if draft.words:
            reading.built.append(_Built(draft.item(), draft.negated))
        elif draft.quantified:
            _attach_orphan(reading, draft)
        draft = _Draft()

    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token == NEGATION:
            draft.negated = True
            reading.negation_seen = True
            i += 1
            continue
        if token in PUNCTUATION:
            if draft.words or reading.built:
                close()
            i += 1
            continue
        if token in SEPARATOR_WORDS:
            if draft.words:
                close()
            i += 1
            continue
        size_end = _size_end(tokens, i)
        if size_end is not None:
            if draft.qty_after_words:
                close()
            draft.words.append(_raw(tokens, i, size_end))
            i = size_end
            continue
        if _is_quantity_start(tokens, i) or token in UNIT_WORDS:
            quantity = _read_quantity(tokens, i)
            if quantity.end == i:
                i += 1
                continue
            raw = _raw(tokens, i, quantity.end)
            i = quantity.end
            if (
                draft.quantified
                and not draft.words
                and draft.qty is not None
                and quantity.qty is not None
                and draft.unit in ("kg", "l")
                and quantity.unit == draft.unit
            ):
                draft.qty += quantity.qty
                draft.raw = f"{draft.raw} {raw}"
                continue
            if draft.quantified:
                close()
            draft.qty, draft.unit, draft.note = quantity.qty, quantity.unit, quantity.note
            draft.quantified, draft.raw = True, raw
            draft.qty_after_words = bool(draft.words)
            reading.doubtful = reading.doubtful or quantity.doubtful
            continue
        if token in skip or token == DROP or token == "-" or token == "%":
            i += 1
            continue
        if draft.qty_after_words:
            close()
        draft.words.append(token)
        i += 1
    close()
    return reading


def _confident(reading: _Reading, items: list[RequestedItem]) -> bool:
    if reading.doubtful:
        return False
    if any(len(item.phrase.split()) > MAX_CONFIDENT_WORDS for item in items):
        return False
    with_qty = [item.qty is not None for item in items]
    return all(with_qty) or not any(with_qty)


class RuleOrderParser:
    name = "rule"

    def parse_text(self, text: str, context: ParseContext | None = None) -> ParseResult:
        context = context or ParseContext()
        normalised = normalise_search_text(text.replace("\n", " , "))
        reading = _read_items(_tokens(normalised), FILLER_WORDS | QUESTION_WORDS)
        positive = [b.item for b in reading.built if not b.negated]
        negated = [b.item for b in reading.built if b.negated]
        language = _language(normalised, context.language)
        confident = _confident(reading, positive)
        if negated and not positive:
            return ParseResult("remove", tuple(negated), language, self.name, (), confident)
        if reading.negation_seen and not reading.built:
            return ParseResult("remove", (), language, self.name, (), confident)
        intent: Intent
        quantified = any(item.qty is not None or item.unit is not None for item in positive)
        if QUESTION_PATTERN.search(normalised) and not quantified:
            intent = "question"
        elif not positive:
            intent = "other"
        elif context.open_proposal and (negated or ADD_PATTERN.search(normalised)):
            intent = "add"
        else:
            intent = "order"
        return ParseResult(intent, tuple(positive), language, self.name, tuple(negated), confident)

    async def parse(self, text: str, context: ParseContext) -> ParseResult:
        return self.parse_text(text, context)


WORD = re.compile(r"\w+")


def word_tokens(text: str) -> set[str]:
    return set(WORD.findall(normalise_search_text(text)))


def grounded(result: ParseResult, text: str, context: ParseContext) -> ParseResult:
    said = word_tokens(text)

    def keep(items: tuple[RequestedItem, ...]) -> tuple[RequestedItem, ...]:
        return tuple(item for item in items if word_tokens(item.phrase) & said)

    downgrade = result.intent == "add" and not context.open_proposal
    intent: Intent = "order" if downgrade else result.intent
    return replace(result, intent=intent, items=keep(result.items), removed=keep(result.removed))
