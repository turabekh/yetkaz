import base64
import binascii
import dataclasses
import json
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Protocol

from app.core.catalog.products import query_words
from app.core.inventory.errors import InventoryProductNotFound, StockInvalidCursor
from app.core.inventory.ports import SettingsReader

MAX_SEQ = 2**53 - 1
MAX_CURSOR = 1200
MAX_WORDS = 8


class StockStatus(StrEnum):
    IN = "in"
    LOW = "low"
    OUT = "out"
    NEGATIVE = "negative"


class StockFilter(StrEnum):
    ALL = "all"
    LOW = "low"
    OUT = "out"
    NEGATIVE = "negative"


class DocumentKind(StrEnum):
    RECEIPT = "receipt"
    RECEIPT_REVERSAL = "receipt_reversal"
    WRITEOFF = "writeoff"
    ADJUSTMENT = "adjustment"
    STOCKTAKE = "stocktake"
    PRODUCT_IMPORT = "product_import"
    OTHER = "other"


def stock_status(
    on_hand: Decimal, reserved: Decimal, threshold: Decimal | None, low_default: Decimal
) -> StockStatus:
    if on_hand < 0:
        return StockStatus.NEGATIVE
    available = on_hand - reserved
    if available <= 0:
        return StockStatus.OUT
    if available <= (threshold if threshold is not None else low_default):
        return StockStatus.LOW
    return StockStatus.IN


def stock_value(on_hand: Decimal, last_cost: int | None) -> int | None:
    if last_cost is None:
        return None
    if on_hand < 0:
        return None
    if on_hand == 0:
        return 0
    return int((on_hand * last_cost).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class DocumentRef:
    kind: DocumentKind
    id: str | None
    label: str
    link: str | None
    number: int | None = None
    ref_type: str | None = None


def document_ref(ref_type: str, ref_id: str | None, number: int | None) -> DocumentRef:
    base = base_document_ref(ref_type, ref_id, number)
    return dataclasses.replace(base, number=number, ref_type=ref_type)


def base_document_ref(ref_type: str, ref_id: str | None, number: int | None) -> DocumentRef:
    suffix = f" #{number}" if number is not None else ""
    if ref_type == "receipt":
        link = f"/admin/receipts/{ref_id}" if ref_id else None
        return DocumentRef(DocumentKind.RECEIPT, ref_id, f"Receipt{suffix}", link)
    if ref_type == "receipt_reversal":
        link = f"/admin/receipts/{ref_id}" if ref_id else None
        return DocumentRef(DocumentKind.RECEIPT_REVERSAL, ref_id, f"Receipt reversal{suffix}", link)
    if ref_type == "writeoff":
        return DocumentRef(DocumentKind.WRITEOFF, ref_id, "Write-off", None)
    if ref_type == "adjustment":
        return DocumentRef(DocumentKind.ADJUSTMENT, ref_id, "Adjustment", None)
    if ref_type == "stocktake":
        link = f"/admin/stocktakes/{ref_id}" if ref_id else None
        return DocumentRef(DocumentKind.STOCKTAKE, ref_id, f"Stocktake{suffix}", link)
    if ref_type == "product_import":
        return DocumentRef(DocumentKind.PRODUCT_IMPORT, ref_id, "CSV import", None)
    return DocumentRef(DocumentKind.OTHER, ref_id, ref_type, None)


@dataclass(frozen=True)
class StockQuery:
    filter: StockFilter = StockFilter.ALL
    words: list[str] = field(default_factory=list)
    category_id: str | None = None
    barcode: str | None = None


@dataclass(frozen=True)
class StockRow:
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    shelf_location: str | None
    on_hand: Decimal
    reserved: Decimal
    threshold: Decimal | None
    last_cost: int | None

    @property
    def available(self) -> Decimal:
        return self.on_hand - self.reserved


@dataclass(frozen=True)
class StockSummary:
    products: int
    low: int
    out: int
    negative: int
    stock_value: int
    products_without_cost: int


@dataclass(frozen=True)
class StockItem:
    row: StockRow
    effective_threshold: Decimal
    value: int | None
    status: StockStatus


@dataclass(frozen=True)
class StockPage:
    summary: StockSummary
    items: list[StockItem]
    next_cursor: str | None


@dataclass(frozen=True)
class MovementUser:
    id: str
    username: str


@dataclass(frozen=True)
class HistoryRow:
    id: str
    seq: int
    created_at: datetime
    type: str
    qty: Decimal
    balance_after: Decimal
    unit_cost: int | None
    expiry_date: date | None
    note: str | None
    user: MovementUser | None
    ref_type: str
    ref_id: str | None
    ref_number: int | None


@dataclass(frozen=True)
class HistoryProduct:
    id: str
    name_uz: str
    name_ru: str
    unit: str
    on_hand: Decimal


@dataclass(frozen=True)
class HistoryEntry:
    row: HistoryRow
    document: DocumentRef


@dataclass(frozen=True)
class HistoryPage:
    product: HistoryProduct
    items: list[HistoryEntry]
    next_cursor: str | None


class StockOverviewRepo(Protocol):
    async def summary(self, store_id: str, low_default: Decimal) -> StockSummary: ...

    async def page(
        self,
        store_id: str,
        query: StockQuery,
        low_default: Decimal,
        after: tuple[str, str] | None,
        limit: int,
    ) -> list[StockRow]: ...

    async def history_product(self, store_id: str, product_id: str) -> HistoryProduct | None: ...

    async def history(
        self, store_id: str, product_id: str, before_seq: int | None, limit: int
    ) -> list[HistoryRow]: ...


def encode_stock_cursor(name_uz: str, product_id: str) -> str:
    raw = json.dumps([name_uz, product_id], ensure_ascii=False).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_stock_cursor(value: str | None) -> tuple[str, str] | None:
    if value is None:
        return None
    if len(value) > MAX_CURSOR:
        raise StockInvalidCursor()
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        name, product_id = json.loads(raw.decode())
        if not isinstance(name, str) or not isinstance(product_id, str):
            raise ValueError
        return name, str(uuid.UUID(product_id))
    except (binascii.Error, UnicodeDecodeError, ValueError, TypeError) as exc:
        raise StockInvalidCursor() from exc


def decode_history_cursor(value: str | None) -> int | None:
    if value is None:
        return None
    if not value.isascii() or not value.isdigit() or len(value) > 16:
        raise StockInvalidCursor()
    seq = int(value)
    if seq < 1 or seq > MAX_SEQ:
        raise StockInvalidCursor()
    return seq


@dataclass
class StockOverviewService:
    repo: StockOverviewRepo
    settings: SettingsReader

    async def low_default(self, store_id: str) -> Decimal:
        return Decimal(await self.settings.get("inventory.low_default", store_id))

    async def summary(self, store_id: str) -> StockSummary:
        return await self.repo.summary(store_id, await self.low_default(store_id))

    async def stock(
        self,
        store_id: str,
        filter: StockFilter,
        q: str | None,
        category_id: str | None,
        limit: int,
        cursor: str | None,
    ) -> StockPage:
        after = decode_stock_cursor(cursor)
        low_default = await self.low_default(store_id)
        barcode = q.strip() if q and q.strip() else None
        query = StockQuery(filter, query_words(q)[:MAX_WORDS], category_id, barcode)
        rows = await self.repo.page(store_id, query, low_default, after, limit + 1)
        more = len(rows) > limit
        rows = rows[:limit]
        items = [
            StockItem(
                row,
                row.threshold if row.threshold is not None else low_default,
                stock_value(row.on_hand, row.last_cost),
                stock_status(row.on_hand, row.reserved, row.threshold, low_default),
            )
            for row in rows
        ]
        next_cursor = encode_stock_cursor(rows[-1].name_uz, rows[-1].product_id) if more else None
        summary = await self.repo.summary(store_id, low_default)
        return StockPage(summary, items, next_cursor)

    async def history(
        self, store_id: str, product_id: str, limit: int, cursor: str | None
    ) -> HistoryPage:
        before = decode_history_cursor(cursor)
        product = await self.repo.history_product(store_id, product_id)
        if product is None:
            raise InventoryProductNotFound(fields={"product_id": "not_found"})
        rows = await self.repo.history(store_id, product_id, before, limit + 1)
        more = len(rows) > limit
        rows = rows[:limit]
        entries = [
            HistoryEntry(row, document_ref(row.ref_type, row.ref_id, row.ref_number))
            for row in rows
        ]
        return HistoryPage(product, entries, str(rows[-1].seq) if more else None)
