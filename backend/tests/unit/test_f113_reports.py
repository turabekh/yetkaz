from datetime import date
from decimal import Decimal

import pytest

from app.core.reports.entities import SalesAggregate
from app.core.reports.errors import ReportCursorInvalid, ReportRangeInvalid
from app.core.reports.export import BOM, CsvLang, cell_text, headers, write_csv
from app.core.reports.service import parse_offset, resolve_range

TODAY = date(2026, 1, 1)


def test_default_range_is_last_seven_days_including_today_in_tashkent():
    r = resolve_range(None, None, TODAY)
    assert (r.start, r.end) == (date(2025, 12, 26), TODAY)
    assert r.start_at.isoformat() == "2025-12-26T00:00:00+05:00"
    assert r.end_at.isoformat() == "2026-01-02T00:00:00+05:00"


@pytest.mark.parametrize(
    ("start", "end", "field"),
    [
        ("2026-01-02", "2026-01-01", "from"),
        ("2025-01-01", "2026-01-02", "to"),
        ("2026-1-1", None, "from"),
        ("2026-02-30", None, "from"),
        ("\uff12\uff10\uff12\uff16-01-01", None, "from"),
        (None, "9999-12-31", "to"),
    ],
)
def test_invalid_ranges_are_rejected_with_report_range_invalid(start, end, field):
    with pytest.raises(ReportRangeInvalid) as info:
        resolve_range(start, end, TODAY)
    assert info.value.code == "report.range_invalid"
    assert field in (info.value.fields or {})


def test_range_of_exactly_366_days_is_allowed():
    r = resolve_range("2025-01-01", "2026-01-01", TODAY)
    assert (r.end - r.start).days + 1 == 366


def test_from_only_runs_to_today():
    assert resolve_range("2025-12-01", None, TODAY).end == TODAY


@pytest.mark.parametrize("cursor", ["-1", "abc", "1" * 17, "9007199254740993"])
def test_bad_cursor_is_rejected(cursor):
    with pytest.raises(ReportCursorInvalid):
        parse_offset(cursor)


def test_margin_is_revenue_minus_cost_when_every_line_has_cost():
    assert SalesAggregate(revenue=10000, cost=6000, lines=2).margin == 4000


def test_margin_is_null_when_any_line_lacks_cost():
    assert SalesAggregate(revenue=10000, cost=6000, lines=2, lines_without_cost=1).margin is None


def test_csv_has_bom_semicolons_crlf_and_decimal_comma():
    text = write_csv(["A", "B", "C"], [[Decimal("3.5"), 12000, None]])
    assert text.startswith(BOM)
    assert text[len(BOM) :] == "A;B;C\r\n3,500;12000;\r\n"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=SUM(A1)", "'=SUM(A1)"),
        ("+1", "'+1"),
        ("-x", "'-x"),
        ("@cmd", "'@cmd"),
        ("\tx", "'\tx"),
        ("\rx", "'\rx"),
        ("Anor", "Anor"),
        (-500, "-500"),
        (Decimal("-1.5"), "-1,500"),
    ],
)
def test_csv_cells_neutralise_formula_prefixes_only_in_text(value, expected):
    assert cell_text(value) == expected


def test_csv_quotes_cells_containing_delimiter():
    assert write_csv(["n"], [["a;b"]]).endswith('"a;b"\r\n')


def test_csv_doubles_quote_characters_inside_a_quoted_name():
    assert write_csv(["n"], [['Anor "Zara"']]).endswith('"Anor ""Zara"""\r\n')


def test_csv_quotes_a_name_containing_a_newline_as_one_cell():
    text = write_csv(["n", "m"], [["Anor\nBanan", 1]])
    assert text[len(BOM) :] == 'n;m\r\n"Anor\nBanan";1\r\n'


def test_csv_headers_follow_requested_language():
    keys = ["date", "revenue"]
    assert headers(keys, CsvLang.EN) == ["Date", "Revenue (so'm)"]
    assert headers(keys, CsvLang.UZ) == ["Sana", "Tushum (so'm)"]
    assert headers(keys, CsvLang.RU) == ["Дата", "Выручка (сум)"]
