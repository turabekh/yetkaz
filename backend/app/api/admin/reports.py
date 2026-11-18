from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.api.deps import Reports, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.inventory.entities import QTY_PLACES
from app.core.reports.entities import (
    DEFAULT_TOP,
    MAX_PRODUCT_PAGE,
    MAX_TOP,
    DateRange,
    ProductSalesRow,
    ReportKind,
    SalesAggregate,
    TopOrder,
)
from app.core.reports.export import (
    CsvLang,
    csv_filename,
    sales_by_category_csv,
    sales_by_day_csv,
    sales_by_product_csv,
    slow_movers_csv,
    stock_valuation_csv,
    top_sellers_csv,
)

reports_router = APIRouter(prefix="/api/admin/reports", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
DayParam = Annotated[str | None, Query(max_length=10)]
FromParam = Annotated[str | None, Query(alias="from", max_length=10)]
CursorParam = Annotated[str | None, Query(max_length=16)]


class ReportFormat(StrEnum):
    JSON = "json"
    CSV = "csv"


def qty(value: Decimal) -> str:
    return str(value.quantize(QTY_PLACES))


def range_out(r: DateRange) -> dict[str, str]:
    return {"from": r.start.isoformat(), "to": r.end.isoformat()}


def totals_out(s: SalesAggregate) -> dict[str, Any]:
    return {
        "sales_count": s.sales_count,
        "lines": s.lines,
        "qty": qty(s.qty),
        "revenue": s.revenue,
        "cost_known": s.cost,
        "margin": s.margin,
        "lines_without_cost": s.lines_without_cost,
    }


def product_out(r: ProductSalesRow) -> dict[str, Any]:
    return {
        "product_id": r.product.product_id,
        "name_uz": r.product.name_uz,
        "name_ru": r.product.name_ru,
        "unit": r.product.unit,
        "qty": qty(r.sales.qty),
        "revenue": r.sales.revenue,
        "cost_known": r.sales.cost,
        "margin": r.sales.margin,
        "lines": r.sales.lines,
        "lines_without_cost": r.sales.lines_without_cost,
    }


def csv_response(body: str, kind: ReportKind, start: date, end: date) -> Response:
    return Response(
        content=body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{csv_filename(kind, start, end)}"'},
    )


@reports_router.get("/sales-by-day", response_model=None)
async def sales_by_day(
    claims: AdminClaims,
    reports: Reports,
    start: FromParam = None,
    to: DayParam = None,
    format: ReportFormat = ReportFormat.JSON,
    lang: CsvLang = CsvLang.EN,
) -> Any:
    report = await reports.sales_by_day(claims.store_id, start, to)
    if format == ReportFormat.CSV:
        return csv_response(
            sales_by_day_csv(report, lang),
            ReportKind.SALES_BY_DAY,
            report.range.start,
            report.range.end,
        )
    return {
        "range": range_out(report.range),
        "items": [
            {
                "date": d.date.isoformat(),
                "sales_count": d.sales.sales_count,
                "revenue": d.sales.revenue,
                "cost_known": d.sales.cost,
                "margin": d.sales.margin,
                "lines": d.sales.lines,
                "lines_without_cost": d.sales.lines_without_cost,
            }
            for d in report.items
        ],
        "totals": totals_out(report.totals),
    }


@reports_router.get("/sales-by-category", response_model=None)
async def sales_by_category(
    claims: AdminClaims,
    reports: Reports,
    start: FromParam = None,
    to: DayParam = None,
    format: ReportFormat = ReportFormat.JSON,
    lang: CsvLang = CsvLang.EN,
) -> Any:
    report = await reports.sales_by_category(claims.store_id, start, to)
    if format == ReportFormat.CSV:
        return csv_response(
            sales_by_category_csv(report, lang),
            ReportKind.SALES_BY_CATEGORY,
            report.range.start,
            report.range.end,
        )
    return {
        "range": range_out(report.range),
        "items": [
            {
                "category_id": c.category_id,
                "category_name_uz": c.name_uz,
                "category_name_ru": c.name_ru,
                "qty": qty(c.sales.qty),
                "revenue": c.sales.revenue,
                "cost_known": c.sales.cost,
                "margin": c.sales.margin,
                "lines": c.sales.lines,
                "lines_without_cost": c.sales.lines_without_cost,
            }
            for c in report.items
        ],
        "totals": totals_out(report.totals),
    }


@reports_router.get("/sales-by-product", response_model=None)
async def sales_by_product(
    claims: AdminClaims,
    reports: Reports,
    start: FromParam = None,
    to: DayParam = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PRODUCT_PAGE)] = 100,
    cursor: CursorParam = None,
    format: ReportFormat = ReportFormat.JSON,
    lang: CsvLang = CsvLang.EN,
) -> Any:
    if format == ReportFormat.CSV:
        full = await reports.sales_by_product(claims.store_id, start, to, None, None)
        return csv_response(
            sales_by_product_csv(full, lang),
            ReportKind.SALES_BY_PRODUCT,
            full.range.start,
            full.range.end,
        )
    report = await reports.sales_by_product(claims.store_id, start, to, limit, cursor)
    return {
        "range": range_out(report.range),
        "items": [product_out(r) for r in report.items],
        "totals": totals_out(report.totals),
        "next_cursor": report.next_cursor,
    }


@reports_router.get("/top-sellers", response_model=None)
async def top_sellers(
    claims: AdminClaims,
    reports: Reports,
    start: FromParam = None,
    to: DayParam = None,
    limit: Annotated[int, Query(ge=1, le=MAX_TOP)] = DEFAULT_TOP,
    by: TopOrder = TopOrder.REVENUE,
    format: ReportFormat = ReportFormat.JSON,
    lang: CsvLang = CsvLang.EN,
) -> Any:
    report = await reports.top_sellers(claims.store_id, start, to, limit, by)
    if format == ReportFormat.CSV:
        return csv_response(
            top_sellers_csv(report, lang),
            ReportKind.TOP_SELLERS,
            report.range.start,
            report.range.end,
        )
    return {
        "range": range_out(report.range),
        "by": str(report.order),
        "items": [product_out(r) for r in report.items],
    }


def stamp(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


@reports_router.get("/slow-movers", response_model=None)
async def slow_movers(
    claims: AdminClaims,
    reports: Reports,
    start: FromParam = None,
    to: DayParam = None,
    limit: Annotated[int, Query(ge=1, le=MAX_TOP)] = DEFAULT_TOP,
    format: ReportFormat = ReportFormat.JSON,
    lang: CsvLang = CsvLang.EN,
) -> Any:
    report = await reports.slow_movers(claims.store_id, start, to, limit)
    if format == ReportFormat.CSV:
        return csv_response(
            slow_movers_csv(report, lang),
            ReportKind.SLOW_MOVERS,
            report.range.start,
            report.range.end,
        )
    return {
        "range": range_out(report.range),
        "items": [
            {
                "product_id": s.fact.product.product_id,
                "name_uz": s.fact.product.name_uz,
                "name_ru": s.fact.product.name_ru,
                "unit": s.fact.product.unit,
                "on_hand": qty(s.fact.on_hand),
                "sold_qty": qty(s.fact.sold_qty),
                "last_sold_at": stamp(s.fact.last_sold_at),
                "days_since_last_sale": s.days_since_last_sale,
            }
            for s in report.items
        ],
    }


@reports_router.get("/stock-valuation", response_model=None)
async def stock_valuation(
    claims: AdminClaims,
    reports: Reports,
    format: ReportFormat = ReportFormat.JSON,
    lang: CsvLang = CsvLang.EN,
) -> Any:
    report = await reports.stock_valuation(claims.store_id)
    if format == ReportFormat.CSV:
        return csv_response(
            stock_valuation_csv(report, lang),
            ReportKind.STOCK_VALUATION,
            report.as_of,
            report.as_of,
        )
    return {
        "as_of": report.as_of.isoformat(),
        "items": [
            {
                "product_id": v.fact.product.product_id,
                "name_uz": v.fact.product.name_uz,
                "name_ru": v.fact.product.name_ru,
                "unit": v.fact.product.unit,
                "category_id": v.fact.category_id,
                "category_name_uz": v.fact.category_name_uz,
                "category_name_ru": v.fact.category_name_ru,
                "on_hand": qty(v.fact.on_hand),
                "last_cost": v.fact.last_cost,
                "value": v.value,
            }
            for v in report.items
        ],
        "totals": {
            "products": len(report.items),
            "value": report.value,
            "products_without_cost": report.products_without_cost,
        },
    }
