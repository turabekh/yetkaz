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


@dataclass(frozen=True)
class SaleTotals:
    cash: int = 0
    card: int = 0
    count: int = 0


@dataclass(frozen=True)
class SaleDay:
    items: list[SaleView]
    totals: SaleTotals = field(default_factory=SaleTotals)
