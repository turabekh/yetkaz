import csv
import io
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from app.core.inventory.entities import QTY_PLACES
from app.core.reports.entities import (
    ReportKind,
    SalesAggregate,
    SalesByCategory,
    SalesByDay,
    SalesByProduct,
    SlowMovers,
    StockValuation,
    TopSellers,
)
from app.core.timezone import STORE_TIME_ZONE

Cell = str | int | Decimal | date | datetime | None
DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
BOM = "﻿"


class CsvLang(StrEnum):
    UZ = "uz"
    RU = "ru"
    EN = "en"


LABELS: dict[str, tuple[str, str, str]] = {
    "date": ("Sana", "Дата", "Date"),
    "sales_count": ("Sotuvlar", "Продажи", "Sales"),
    "revenue": ("Tushum (so'm)", "Выручка (сум)", "Revenue (so'm)"),
    "cost": ("Tannarx (so'm)", "Себестоимость (сум)", "Cost (so'm)"),
    "margin": ("Marja (so'm)", "Маржа (сум)", "Margin (so'm)"),
    "lines": ("Qatorlar", "Строки", "Lines"),
    "lines_without_cost": (
        "Tannarxsiz qatorlar",
        "Строк без себестоимости",
        "Lines without cost",
    ),
    "category": ("Kategoriya", "Категория", "Category"),
    "name_uz": ("Nomi (uz)", "Название (uz)", "Name (uz)"),
    "name_ru": ("Nomi (ru)", "Название (ru)", "Name (ru)"),
    "unit": ("O'lchov", "Ед. изм.", "Unit"),
    "qty": ("Miqdor", "Количество", "Quantity"),
    "on_hand": ("Qoldiq", "Остаток", "On hand"),
    "last_cost": ("Oxirgi tannarx (so'm)", "Последняя себестоимость (сум)", "Last cost (so'm)"),
    "value": ("Qiymati (so'm)", "Стоимость (сум)", "Value (so'm)"),
    "sold_qty": ("Sotilgan miqdor", "Продано", "Sold quantity"),
    "last_sold_at": ("Oxirgi sotuv", "Последняя продажа", "Last sold at"),
    "days_since_last_sale": (
        "Oxirgi sotuvdan beri kunlar",
        "Дней без продаж",
        "Days since last sale",
    ),
    "total": ("Jami", "Итого", "Total"),
    "uncategorised": ("Kategoriyasiz", "Без категории", "Uncategorised"),
}

LANG_INDEX = {CsvLang.UZ: 0, CsvLang.RU: 1, CsvLang.EN: 2}


def label(key: str, lang: CsvLang) -> str:
    return LABELS[key][LANG_INDEX[lang]]


def safe_text(value: str) -> str:
    if value.startswith(DANGEROUS_PREFIXES):
        return "'" + value
    return value


def cell_text(value: Cell) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return safe_text(str(value))
    if isinstance(value, int):
        return str(value)
    if isinstance(value, Decimal):
        return str(value.quantize(QTY_PLACES)).replace(".", ",")
    if isinstance(value, datetime):
        return value.astimezone(STORE_TIME_ZONE).strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.isoformat()
    return safe_text(value)


def write_csv(header: Sequence[str], rows: Iterable[Sequence[Cell]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
    writer.writerow([safe_text(h) for h in header])
    for row in rows:
        writer.writerow([cell_text(c) for c in row])
    return BOM + out.getvalue()


def headers(keys: Sequence[str], lang: CsvLang) -> list[str]:
    return [label(k, lang) for k in keys]


def name_for(name_uz: str | None, name_ru: str | None, lang: CsvLang) -> str | None:
    if lang == CsvLang.RU and name_ru:
        return name_ru
    return name_uz


def money_cells(s: SalesAggregate) -> list[Cell]:
    return [s.revenue, s.margin, s.lines_without_cost]


def sales_by_day_csv(report: SalesByDay, lang: CsvLang) -> str:
    keys = ["date", "sales_count", "revenue", "cost", "margin", "lines_without_cost"]
    rows: list[list[Cell]] = [
        [
            d.date,
            d.sales.sales_count,
            d.sales.revenue,
            d.sales.cost,
            d.sales.margin,
            d.sales.lines_without_cost,
        ]
        for d in report.items
    ]
    t = report.totals
    rows.append(
        [label("total", lang), t.sales_count, t.revenue, t.cost, t.margin, t.lines_without_cost]
    )
    return write_csv(headers(keys, lang), rows)


def sales_by_category_csv(report: SalesByCategory, lang: CsvLang) -> str:
    keys = ["category", "revenue", "cost", "margin", "lines", "lines_without_cost"]
    rows: list[list[Cell]] = []
    for c in report.items:
        name = name_for(c.name_uz, c.name_ru, lang) if c.category_id else None
        s = c.sales
        rows.append(
            [
                name or label("uncategorised", lang),
                s.revenue,
                s.cost,
                s.margin,
                s.lines,
                s.lines_without_cost,
            ]
        )
    t = report.totals
    rows.append([label("total", lang), t.revenue, t.cost, t.margin, t.lines, t.lines_without_cost])
    return write_csv(headers(keys, lang), rows)


PRODUCT_KEYS = ["name_uz", "name_ru", "unit", "qty", "revenue", "margin", "lines_without_cost"]


def product_rows(report: SalesByProduct | TopSellers) -> list[list[Cell]]:
    return [
        [r.product.name_uz, r.product.name_ru, r.product.unit, r.sales.qty, *money_cells(r.sales)]
        for r in report.items
    ]


def sales_by_product_csv(report: SalesByProduct, lang: CsvLang) -> str:
    return write_csv(headers(PRODUCT_KEYS, lang), product_rows(report))


def top_sellers_csv(report: TopSellers, lang: CsvLang) -> str:
    return write_csv(headers(PRODUCT_KEYS, lang), product_rows(report))


def stock_valuation_csv(report: StockValuation, lang: CsvLang) -> str:
    keys = ["name_uz", "name_ru", "unit", "category", "on_hand", "last_cost", "value"]
    rows: list[list[Cell]] = []
    for v in report.items:
        f = v.fact
        category = name_for(f.category_name_uz, f.category_name_ru, lang)
        rows.append(
            [
                f.product.name_uz,
                f.product.name_ru,
                f.product.unit,
                category or label("uncategorised", lang),
                f.on_hand,
                f.last_cost,
                v.value,
            ]
        )
    rows.append([label("total", lang), None, None, None, None, None, report.value])
    return write_csv(headers(keys, lang), rows)


def slow_movers_csv(report: SlowMovers, lang: CsvLang) -> str:
    keys = [
        "name_uz",
        "name_ru",
        "unit",
        "on_hand",
        "sold_qty",
        "last_sold_at",
        "days_since_last_sale",
    ]
    rows: list[list[Cell]] = [
        [
            s.fact.product.name_uz,
            s.fact.product.name_ru,
            s.fact.product.unit,
            s.fact.on_hand,
            s.fact.sold_qty,
            s.fact.last_sold_at,
            s.days_since_last_sale,
        ]
        for s in report.items
    ]
    return write_csv(headers(keys, lang), rows)


def csv_filename(kind: ReportKind, start: date, end: date) -> str:
    return f"yetkaz-{kind.value}-{start.isoformat()}-{end.isoformat()}.csv"
