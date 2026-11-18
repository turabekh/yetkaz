from decimal import Decimal

import pytest

from app.core.catalog.csv_import import COLUMNS, parse, template_csv

HEADER = "name_uz,name_ru,unit,price,opening_qty,barcode,category"


def codes(parsed) -> list[tuple[int, str | None, str]]:
    return [(e.row, e.column, e.code) for e in parsed.errors]


@pytest.mark.parametrize(
    ("data", "price", "qty"),
    [
        (f"{HEADER}\nNon,Хлеб,piece,4 000,2,,\n".encode(), 4000, Decimal("2")),
        (f"\ufeff{HEADER}\nNon,Хлеб,piece,4000,,,\n".encode(), 4000, None),
        (
            "name_uz;name_ru;unit;price;opening_qty\nNon;Хлеб;kg;12\u202f500;1,5\n".encode(),
            12500,
            Decimal("1.5"),
        ),
        ("name_uz;name_ru;unit;price\nNon;Хлеб;piece;900\n".encode("cp1251"), 900, None),
    ],
)
def test_parser_reads_encodings_delimiters_decimal_comma_and_thousand_spaces(data, price, qty):
    parsed = parse(data)
    assert parsed.errors == []
    row = parsed.rows[0]
    assert row.fields["name_ru"] == "Хлеб"
    assert row.fields["price"] == price
    assert row.opening_qty == qty


def test_unknown_and_missing_columns_are_header_errors():
    parsed = parse(b"Name_UZ,colour,unit\nNon,red,piece\n")
    assert codes(parsed) == [
        (1, "colour", "import.unknown_column"),
        (1, "name_ru", "import.missing_column"),
        (1, "price", "import.missing_column"),
    ]


@pytest.mark.parametrize(
    ("line", "column", "code"),
    [
        ("Non,Hleb,piece,12.5,,,", "price", "import.price_invalid"),
        ("Non,Hleb,piece,100,0,,", "opening_qty", "import.opening_qty_invalid"),
        ("Non,Hleb,piece,100,1.2345,,", "opening_qty", "import.opening_qty_invalid"),
        ("Non,Hleb,piece,100,,,A / B / C / D", "category", "import.category_too_deep"),
    ],
)
def test_bad_cells_are_row_errors_with_column(line, column, code):
    assert codes(parse(f"{HEADER}\n{line}\n".encode())) == [(2, column, code)]


def test_duplicate_name_and_barcode_inside_file_are_row_errors_and_empty_lines_skipped():
    data = (
        f"{HEADER}\nNon,Hleb,piece,1,,111,\n\n NON ,Hleb,piece,1,,222,\nSut,Moloko,l,1,,111|333,\n"
    )
    parsed = parse(data.encode())
    assert len(parsed.rows) == 3
    assert codes(parsed) == [
        (4, "name_uz", "import.duplicate_name"),
        (5, "barcode", "import.duplicate_barcode"),
    ]
    assert parsed.rows[2].barcodes == ["111", "333"]


def test_template_parses_back_cleanly_with_every_column():
    data = template_csv()
    assert data.startswith("\ufeff".encode())
    parsed = parse(data)
    assert parsed.errors == []
    assert len(parsed.rows) == 2
    assert data.decode("utf-8-sig").splitlines()[0] == ",".join(COLUMNS)


@pytest.mark.parametrize(
    ("line", "column", "code"),
    [
        ("Non,Hleb,piece,100,,,A //B", "category", "import.category_invalid"),
        ("Non,Hleb,piece,100,1000000000,,", "opening_qty", "import.opening_qty_invalid"),
        ("Non,Hleb,piece,100,-1,,", "opening_qty", "import.opening_qty_invalid"),
        ("Non,Hleb,piece,100,,,,x", None, "import.too_many_cells"),
        ("Non,Hleb,piece,100,,", None, "import.too_few_cells"),
    ],
)
def test_more_bad_cells_are_row_errors(line, column, code):
    assert codes(parse(f"{HEADER}\n{line}\n".encode())) == [(2, column, code)]


def test_bool_and_cost_cells_are_validated():
    data = "name_uz,name_ru,unit,price,is_weighed,cost\nNon,Hleb,kg,100,maybe,12.5\n"
    assert codes(parse(data.encode())) == [
        (2, "is_weighed", "import.bool_invalid"),
        (2, "cost", "import.cost_invalid"),
    ]


def test_duplicate_header_column_is_a_header_error():
    parsed = parse(b"name_uz,name_ru,unit,price,price\nNon,Hleb,piece,1,2\n")
    assert codes(parsed) == [(1, None, "import.duplicate_column")]


@pytest.mark.parametrize(
    "data", [b"", b"\n\n", f"{HEADER}\n".encode(), f"{HEADER}\n,,,\n".encode()]
)
def test_empty_file_and_header_only_file_are_import_empty(data):
    assert codes(parse(data)) == [(1, None, "import.empty")]


def test_more_than_5000_rows_is_too_many_rows():
    lines = "".join(f"P{i},R{i},piece,1,,,\n" for i in range(5001))
    parsed = parse(f"{HEADER}\n{lines}".encode())
    assert parsed.too_many_rows is True
    assert codes(parsed)[-1] == (5002, None, "import.too_many_rows")


def test_semicolon_separates_barcodes_in_a_comma_file():
    parsed = parse(f"{HEADER}\nNon,Hleb,piece,1,,111;222,\n".encode())
    assert parsed.errors == []
    assert parsed.rows[0].barcodes == ["111", "222"]


@pytest.mark.parametrize(
    "data",
    [
        b"\x98",
        b"PK\x03\x04\x14\x00\x06\x00\x08\x00\x00\x00!\x00",
        b"name_uz\x00,name_ru\n",
    ],
)
def test_undecodable_or_binary_upload_is_encoding_invalid(data):
    assert codes(parse(data)) == [(1, None, "import.encoding_invalid")]


def test_utf16_file_with_bom_is_decoded():
    parsed = parse("name_uz;name_ru;unit;price\nNon;Хлеб;piece;900\n".encode("utf-16"))
    assert parsed.errors == []
    assert parsed.rows[0].fields["name_ru"] == "Хлеб"


def test_empty_trailing_header_column_is_ignored_unless_it_has_data():
    ok = parse(b"name_uz;name_ru;unit;price;\nNon;Hleb;piece;900;\n")
    assert ok.errors == []
    assert ok.rows[0].fields["price"] == 900
    bad = parse(b"name_uz;name_ru;unit;price;\nNon;Hleb;piece;900;x\n")
    assert codes(bad) == [(2, None, "import.too_many_cells")]


def test_a_cell_over_the_csv_field_limit_is_malformed_not_a_crash():
    data = ("name_uz,name_ru,unit,price\n" + "a" * 200_000 + ",b,piece,100\n").encode()
    result = parse(data)
    assert [(e.row, e.code) for e in result.errors] == [(2, "import.malformed")]
