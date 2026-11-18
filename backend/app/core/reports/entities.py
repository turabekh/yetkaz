from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

MAX_RANGE_DAYS = 366
DEFAULT_RANGE_DAYS = 7
MAX_PRODUCT_PAGE = 500
MAX_TOP = 100
DEFAULT_TOP = 20
MAX_OFFSET = 2**53 - 1


class ReportKind(StrEnum):
    SALES_BY_DAY = "sales-by-day"
    SALES_BY_CATEGORY = "sales-by-category"
    SALES_BY_PRODUCT = "sales-by-product"
    STOCK_VALUATION = "stock-valuation"
    TOP_SELLERS = "top-sellers"
    SLOW_MOVERS = "slow-movers"


class TopOrder(StrEnum):
    REVENUE = "revenue"
    QTY = "qty"


@dataclass(frozen=True)
class DateRange:
    start: date
    end: date
    start_at: datetime
    end_at: datetime


@dataclass(frozen=True)
class SalesAggregate:
    revenue: int = 0
    cost: int = 0
    lines: int = 0
    lines_without_cost: int = 0
    qty: Decimal = Decimal("0.000")
    sales_count: int = 0

    @property
    def margin(self) -> int | None:
        if self.lines_without_cost:
            return None
        return self.revenue - self.cost

    def __add__(self, other: "SalesAggregate") -> "SalesAggregate":
        return SalesAggregate(
            self.revenue + other.revenue,
            self.cost + other.cost,
            self.lines + other.lines,
            self.lines_without_cost + other.lines_without_cost,
            self.qty + other.qty,
            self.sales_count + other.sales_count,
        )


@dataclass(frozen=True)
class DayRow:
    date: date
    sales: SalesAggregate


@dataclass(frozen=True)
class CategoryRow:
    category_id: str | None
    name_uz: str | None
    name_ru: str | None
    sales: SalesAggregate


@dataclass(frozen=True)
class ProductInfo:
    product_id: str
    name_uz: str
    name_ru: str
    unit: str


@dataclass(frozen=True)
class ProductSalesRow:
    product: ProductInfo
    sales: SalesAggregate


@dataclass(frozen=True)
class ValuationFact:
    product: ProductInfo
    category_id: str | None
    category_name_uz: str | None
    category_name_ru: str | None
    on_hand: Decimal
    last_cost: int | None


@dataclass(frozen=True)
class ValuationRow:
    fact: ValuationFact
    value: int | None


@dataclass(frozen=True)
class SlowFact:
    product: ProductInfo
    on_hand: Decimal
    sold_qty: Decimal
    last_sold_at: datetime | None


@dataclass(frozen=True)
class SlowRow:
    fact: SlowFact
    days_since_last_sale: int | None


@dataclass(frozen=True)
class SalesByDay:
    range: DateRange
    items: list[DayRow]
    totals: SalesAggregate


@dataclass(frozen=True)
class SalesByCategory:
    range: DateRange
    items: list[CategoryRow]
    totals: SalesAggregate


@dataclass(frozen=True)
class SalesByProduct:
    range: DateRange
    items: list[ProductSalesRow]
    totals: SalesAggregate
    next_cursor: str | None


@dataclass(frozen=True)
class StockValuation:
    as_of: date
    items: list[ValuationRow]
    value: int
    products_without_cost: int


@dataclass(frozen=True)
class TopSellers:
    range: DateRange
    order: TopOrder
    items: list[ProductSalesRow]


@dataclass(frozen=True)
class SlowMovers:
    range: DateRange
    items: list[SlowRow]
