import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 5000
MAX_PRICE = 2**53 - 1
MAX_CATEGORY_DEPTH = 3
MAX_OPENING_QTY = Decimal("999999999.999")
QTY_PLACES = Decimal("0.001")
BINARY_SIGNATURES = (b"PK\x03\x04", b"\xd0\xcf\x11\xe0", b"%PDF")
UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")
COLUMNS = (
    "name_uz",
    "name_ru",
    "category",
    "unit",
    "step",
    "is_weighed",
    "price",
    "cost",
    "barcode",
    "shelf_location",
    "low_stock_threshold",
    "opening_qty",
)
REQUIRED_COLUMNS = ("name_uz", "name_ru", "unit", "price")
TRUE_WORDS = frozenset({"yes", "1", "true"})
FALSE_WORDS = frozenset({"no", "0", "false"})
DEFAULT_STEPS = {"piece": "1", "pack": "1", "kg": "0.1", "l": "0.1"}
THOUSAND_SEPARATORS = (" ", "\u00a0", "\u202f", "\u2009")
TEMPLATE_ROWS = (
    (
        "Non",
        "Хлеб",
        "Non mahsulotlari",
        "piece",
        "",
        "no",
        "4 000",
        "3000",
        "4780000000017",
        "A1",
        "5",
        "20",
    ),
    ("Olma", "Яблоко", "Meva / Olma", "kg", "0.1", "yes", "18 000", "", "", "B2", "", "12,5"),
)


@dataclass(frozen=True)
class RowError:
    row: int
    column: str | None
    code: str

    def as_dict(self) -> dict[str, Any]:
        return {"row": self.row, "column": self.column, "code": self.code}


@dataclass
class ImportRow:
    line: int
    fields: dict[str, Any] = field(default_factory=dict)
    category_path: list[str] = field(default_factory=list)
    barcodes: list[str] = field(default_factory=list)
    cost: int | None = None
    opening_qty: Decimal | None = None


@dataclass
class ParsedFile:
    rows: list[ImportRow] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    too_many_rows: bool = False


def decode(data: bytes) -> str | None:
    if data.startswith(BINARY_SIGNATURES):
        return None
    try:
        if data.startswith(UTF16_BOMS):
            text = data.decode("utf-16")
        else:
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("cp1251")
    except UnicodeDecodeError:
        return None
    return None if "\x00" in text else text


def detect_delimiter(text: str) -> str:
    header = text.split("\n", 1)[0]
    return ";" if header.count(";") > header.count(",") else ","


def parse_money(value: str) -> int | None:
    for separator in THOUSAND_SEPARATORS:
        value = value.replace(separator, "")
    if not value.isdigit() or not value.isascii():
        return None
    number = int(value)
    return number if number <= MAX_PRICE else None


def parse_decimal(value: str) -> Decimal | None:
    try:
        number = Decimal(value.replace(",", "."))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def parse_bool(value: str) -> bool | None:
    word = value.casefold()
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    return None


def split_barcodes(value: str, delimiter: str) -> list[str]:
    if delimiter == ",":
        value = value.replace(";", "|")
    return [part.strip() for part in value.split("|") if part.strip()]


def read_row(line: int, values: dict[str, str], delimiter: str) -> tuple[ImportRow, list[RowError]]:
    row = ImportRow(line)
    errors: list[RowError] = []
    for name in ("name_uz", "name_ru", "shelf_location"):
        if values.get(name):
            row.fields[name] = values[name]
    if values.get("unit"):
        row.fields["unit"] = values["unit"].casefold()
    for name in ("step", "low_stock_threshold"):
        if values.get(name):
            number = parse_decimal(values[name])
            row.fields[name] = str(number) if number is not None else values[name]
    if values.get("is_weighed"):
        flag = parse_bool(values["is_weighed"])
        if flag is None:
            errors.append(RowError(line, "is_weighed", "import.bool_invalid"))
        else:
            row.fields["is_weighed"] = flag
    if values.get("price"):
        price = parse_money(values["price"])
        if price is None:
            errors.append(RowError(line, "price", "import.price_invalid"))
        else:
            row.fields["price"] = price
    if values.get("cost"):
        row.cost = parse_money(values["cost"])
        if row.cost is None:
            errors.append(RowError(line, "cost", "import.cost_invalid"))
    if values.get("category"):
        row.category_path = [p.strip() for p in values["category"].split("/")]
        if any(not p for p in row.category_path):
            errors.append(RowError(line, "category", "import.category_invalid"))
        elif len(row.category_path) > MAX_CATEGORY_DEPTH:
            errors.append(RowError(line, "category", "import.category_too_deep"))
    if values.get("barcode"):
        row.barcodes = split_barcodes(values["barcode"], delimiter)
    if values.get("opening_qty"):
        qty = parse_decimal(values["opening_qty"])
        if qty is None or qty <= 0 or qty > MAX_OPENING_QTY or qty.quantize(QTY_PLACES) != qty:
            errors.append(RowError(line, "opening_qty", "import.opening_qty_invalid"))
        else:
            row.opening_qty = qty
    return row, errors


def parse(data: bytes) -> ParsedFile:
    result = ParsedFile()
    text = decode(data)
    if text is None:
        result.errors.append(RowError(1, None, "import.encoding_invalid"))
        return result
    delimiter = detect_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        return read_rows(result, reader, delimiter)
    except csv.Error:
        result.errors.append(RowError(max(reader.line_num, 1), None, "import.malformed"))
        return result


def read_rows(result: ParsedFile, reader, delimiter: str) -> ParsedFile:
    header = next(reader, None)
    if header is None or not any(h.strip() for h in header):
        result.errors.append(RowError(1, None, "import.empty"))
        return result
    names = [h.strip().casefold() for h in header]
    named = [n for n in names if n]
    for name in named:
        if name not in COLUMNS:
            result.errors.append(RowError(1, name, "import.unknown_column"))
    for name in REQUIRED_COLUMNS:
        if name not in named:
            result.errors.append(RowError(1, name, "import.missing_column"))
    if len(set(named)) != len(named):
        result.errors.append(RowError(1, None, "import.duplicate_column"))
    if result.errors:
        return result
    needed = max(i for i, n in enumerate(names) if n) + 1
    for cells in reader:
        if not any(c.strip() for c in cells):
            continue
        if len(result.rows) >= MAX_IMPORT_ROWS:
            result.too_many_rows = True
            result.errors.append(RowError(reader.line_num, None, "import.too_many_rows"))
            break
        line = reader.line_num
        extra = [c for i, c in enumerate(cells) if i >= len(names) or not names[i]]
        if any(c.strip() for c in extra):
            result.errors.append(RowError(line, None, "import.too_many_cells"))
            continue
        if len(cells) < needed:
            result.errors.append(RowError(line, None, "import.too_few_cells"))
            continue
        values = {n: c.strip() for n, c in zip(names, cells, strict=False) if n}
        row, errors = read_row(line, values, delimiter)
        result.rows.append(row)
        result.errors.extend(errors)
    if not result.rows and not result.errors:
        result.errors.append(RowError(1, None, "import.empty"))
    mark_duplicates(result)
    return result


def mark_duplicates(result: ParsedFile) -> None:
    names: dict[str, int] = {}
    codes: dict[str, int] = {}
    for row in result.rows:
        name = row.fields.get("name_uz")
        if name:
            key = " ".join(name.split()).casefold()
            if key in names:
                result.errors.append(RowError(row.line, "name_uz", "import.duplicate_name"))
            names.setdefault(key, row.line)
        for code in row.barcodes:
            if code in codes:
                result.errors.append(RowError(row.line, "barcode", "import.duplicate_barcode"))
            codes.setdefault(code, row.line)


def default_step(unit: str) -> str | None:
    return DEFAULT_STEPS.get(unit)


def template_csv() -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    writer.writerows(TEMPLATE_ROWS)
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")
