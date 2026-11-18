from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

QTY_PLACES = Decimal("0.001")
ZERO = Decimal("0.000")


class MovementType(StrEnum):
    RECEIPT = "receipt"
    SALE_ONLINE = "sale_online"
    SALE_INSTORE = "sale_instore"
    WRITEOFF = "writeoff"
    RETURN = "return"
    ADJUST = "adjust"


POSITIVE_TYPES = frozenset({MovementType.RECEIPT, MovementType.RETURN})
NEGATIVE_TYPES = frozenset(
    {MovementType.SALE_ONLINE, MovementType.SALE_INSTORE, MovementType.WRITEOFF}
)


class Availability(StrEnum):
    IN = "in"
    LOW = "low"
    OUT = "out"


@dataclass(frozen=True)
class MovementDraft:
    product_id: str
    qty: Decimal
    type: MovementType
    ref_type: str
    ref_id: str | None = None
    unit_cost: int | None = None
    expiry_date: date | None = None
    note: str | None = None


@dataclass(frozen=True)
class Movement:
    id: str
    store_id: str
    product_id: str
    qty: Decimal
    type: MovementType
    ref_type: str
    ref_id: str | None
    unit_cost: int | None
    expiry_date: date | None
    user_id: str | None
    note: str | None
    created_at: datetime


@dataclass
class StockLevel:
    store_id: str
    product_id: str
    on_hand: Decimal = ZERO
    reserved: Decimal = ZERO
    updated_at: datetime | None = None

    @property
    def available(self) -> Decimal:
        return self.on_hand - self.reserved


@dataclass(frozen=True)
class ReservationLine:
    product_id: str
    qty: Decimal


@dataclass
class Reservation:
    id: str
    store_id: str
    product_id: str
    qty: Decimal
    ref_type: str
    ref_id: str
    created_at: datetime
    released_at: datetime | None = None


@dataclass(frozen=True)
class PostResult:
    movements: list[Movement] = field(default_factory=list)
    levels: dict[str, StockLevel] = field(default_factory=dict)


class ReceiptStatus(StrEnum):
    DRAFT = "draft"
    POSTED = "posted"
    REVERSED = "reversed"


@dataclass
class Supplier:
    id: str
    store_id: str
    name: str
    phone: str | None = None
    note: str | None = None
    active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class Receipt:
    id: str
    store_id: str
    number: int
    status: ReceiptStatus = ReceiptStatus.DRAFT
    supplier_id: str | None = None
    note: str | None = None
    posted_at: datetime | None = None
    posted_by: str | None = None
    reverses_id: str | None = None
    reversed_by_id: str | None = None
    created_by: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class ReceiptLine:
    id: str
    store_id: str
    receipt_id: str
    product_id: str
    qty: Decimal
    unit_cost: int
    expiry_date: date | None = None
    sort: int = 0


@dataclass(frozen=True)
class ReceiptFilters:
    status: ReceiptStatus | None = None
    supplier_id: str | None = None
    start: datetime | None = None
    end: datetime | None = None


@dataclass(frozen=True)
class ReceiptView:
    receipt: Receipt
    lines: list[ReceiptLine]
    total: int


@dataclass(frozen=True)
class ReceiptTotals:
    total: int
    line_count: int


class StockDocumentKind(StrEnum):
    WRITEOFF = "writeoff"
    ADJUSTMENT = "adjustment"


class WriteoffReason(StrEnum):
    DAMAGED = "damaged"
    EXPIRED = "expired"
    LOST = "lost"
    OTHER = "other"


@dataclass(frozen=True)
class ProductLabel:
    name_uz: str
    name_ru: str
    unit: str


@dataclass
class StockDocument:
    id: str
    store_id: str
    kind: StockDocumentKind
    product_id: str
    qty: Decimal
    reason: WriteoffReason | None = None
    note: str | None = None
    created_by: str | None = None
    created_at: datetime | None = None
    product: ProductLabel | None = None


@dataclass(frozen=True)
class StockDocumentFilters:
    product_id: str | None = None
    kind: StockDocumentKind | None = None


class StocktakeStatus(StrEnum):
    COUNTING = "counting"
    POSTED = "posted"
    CANCELLED = "cancelled"


class StocktakeScope(StrEnum):
    ALL = "all"
    CATEGORY = "category"


@dataclass
class Stocktake:
    id: str
    store_id: str
    number: int
    scope: StocktakeScope
    category_id: str | None
    status: StocktakeStatus
    started_at: datetime
    started_by: str | None
    note: str | None = None
    posted_at: datetime | None = None
    posted_by: str | None = None
    category_name: str | None = None
    counted_lines: int | None = None
    total_lines: int | None = None


@dataclass
class StocktakeLine:
    id: str
    store_id: str
    stocktake_id: str
    product_id: str
    expected: Decimal
    counted: Decimal | None = None
    counted_at: datetime | None = None
    counted_by: str | None = None
    on_hand_at_count: Decimal | None = None
    applied_difference: Decimal | None = None
    applied_value: int | None = None
    name_uz: str = ""
    name_ru: str = ""
    unit: str = "piece"
    step: Decimal = Decimal("1.000")
    is_weighed: bool = False
    last_cost: int | None = None
