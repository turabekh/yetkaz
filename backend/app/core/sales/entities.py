from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class SaleStatus(StrEnum):
    COMPLETED = "completed"
    VOIDED = "voided"


class PaymentMethod(StrEnum):
    CASH = "cash"
    CARD = "card"
    SPLIT = "split"


class ShiftStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


@dataclass(frozen=True)
class SalePayment:
    method: PaymentMethod
    amount: int


@dataclass(frozen=True)
class SaleLineDraft:
    product_id: str
    qty: Decimal | int | str


@dataclass(frozen=True)
class SaleProduct:
    id: str
    name_uz: str
    name_ru: str
    unit: str
    step: Decimal
    is_weighed: bool
    price: int
    last_cost: int | None
    active: bool


@dataclass
class Sale:
    id: str
    store_id: str
    number: int
    client_id: str
    status: SaleStatus
    payment_method: PaymentMethod
    total: int
    cashier_id: str | None
    completed_at: datetime
    voided_at: datetime | None = None
    voided_by: str | None = None
    void_reason: str | None = None
    shift_id: str | None = None
    cash_tendered: int | None = None


@dataclass
class PosShift:
    id: str
    store_id: str
    cashier_id: str
    status: ShiftStatus
    opened_at: datetime
    opening_cash: int
    closed_at: datetime | None = None
    closed_by: str | None = None
    closing_cash: int | None = None
    expected_cash: int | None = None
    difference: int | None = None
    note: str | None = None


@dataclass(frozen=True)
class SaleLine:
    id: str
    store_id: str
    sale_id: str
    product_id: str
    qty: Decimal
    unit_price: int
    line_total: int
    unit_cost: int | None
    sort: int
    name_uz: str = ""
    name_ru: str = ""
    unit: str = ""


@dataclass(frozen=True)
class SaleView:
    sale: Sale
    lines: list[SaleLine]
    cashier_username: str | None
    payments: list[SalePayment] = field(default_factory=list)

    @property
    def cash_part(self) -> int:
        return sum(p.amount for p in self.payments if p.method is PaymentMethod.CASH)

    @property
    def change(self) -> int | None:
        tendered = self.sale.cash_tendered
        return None if tendered is None else tendered - self.cash_part


@dataclass(frozen=True)
class SaleTotals:
    cash: int = 0
    card: int = 0
    count: int = 0


@dataclass(frozen=True)
class SaleDay:
    items: list[SaleView]
    totals: SaleTotals = field(default_factory=SaleTotals)


@dataclass
class SaleReturn:
    id: str
    store_id: str
    number: int
    sale_id: str
    shift_id: str
    cashier_id: str
    client_id: str
    refund_method: PaymentMethod
    total: int
    reason: str
    created_at: datetime


@dataclass(frozen=True)
class SaleReturnLine:
    id: str
    store_id: str
    return_id: str
    sale_line_id: str
    product_id: str
    qty: Decimal
    unit_price: int
    line_total: int
    unit_cost: int | None
    name_uz: str = ""
    name_ru: str = ""
    unit: str = ""


@dataclass(frozen=True)
class ReturnLineDraft:
    sale_line_id: str
    qty: Decimal | int | str


@dataclass(frozen=True)
class ReturnView:
    ret: SaleReturn
    lines: list[SaleReturnLine]
    sale_number: int
    cashier_username: str | None


@dataclass(frozen=True)
class ReturnableSale:
    view: SaleView
    returned: dict[str, Decimal]


@dataclass(frozen=True)
class ShiftTotals:
    cash_sales: int = 0
    card_sales: int = 0
    cash_refunds: int = 0
    card_refunds: int = 0
    sales_count: int = 0
    returns_count: int = 0
    voided_count: int = 0


@dataclass(frozen=True)
class ShiftReport:
    shift: PosShift
    cashier_username: str | None
    totals: ShiftTotals

    @property
    def expected_cash(self) -> int:
        if self.shift.expected_cash is not None:
            return self.shift.expected_cash
        return self.shift.opening_cash + self.totals.cash_sales - self.totals.cash_refunds

    @property
    def difference(self) -> int | None:
        counted = self.shift.closing_cash
        return None if counted is None else counted - self.expected_cash


@dataclass(frozen=True)
class ReceiptLine:
    name_uz: str
    name_ru: str
    unit: str
    qty: Decimal
    unit_price: int
    line_total: int


@dataclass(frozen=True)
class Receipt:
    kind: str
    id: str
    number: int
    at: datetime
    cashier: str | None
    lines: list[ReceiptLine]
    total: int
    payments: list[SalePayment]
    cash_tendered: int | None
    change: int | None
    header: str
    footer: str
    store_name: str
    status: str
    sale_number: int | None = None
