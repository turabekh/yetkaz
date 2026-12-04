from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Protocol

from app.core.clock import Clock
from app.core.inventory.ports import SettingsReader
from app.core.orders.payment_due import amount_due
from app.core.orders.placement import OrderStatus
from app.core.timezone import STORE_TIME_ZONE

BOARD_STATUSES: tuple[str, ...] = (
    OrderStatus.CONFIRMED.value,
    OrderStatus.PICKING.value,
    OrderStatus.AWAITING_CUSTOMER.value,
    OrderStatus.PACKED.value,
    OrderStatus.OUT_FOR_DELIVERY.value,
    OrderStatus.DELIVERY_FAILED.value,
)
STUCK_STATUSES = frozenset({OrderStatus.CONFIRMED.value, OrderStatus.PACKED.value})
COLUMN_LIMIT = 100
TRANSFER = "transfer"
CLICK = "click"
PAYME = "payme"


@dataclass(frozen=True)
class BoardPerson:
    id: str
    name: str | None


@dataclass(frozen=True)
class BoardCourier:
    id: str
    name: str | None
    delivery_status: str


@dataclass(frozen=True)
class BoardRow:
    id: str
    number: int
    status: str
    placed_at: datetime
    status_since: datetime
    customer_name: str | None
    customer_phone: str | None
    landmark: str | None
    total: int
    amount_paid: int
    payment_method: str
    payment_status: str
    picker: BoardPerson | None
    courier: BoardCourier | None
    pending_requests: int
    delivery_provider: str | None = None
    delivery_status: str | None = None
    tracking_url: str | None = None
    delivery_auto: bool = False
    dispatch_hold: str | None = None


@dataclass(frozen=True)
class BoardCard:
    row: BoardRow
    age_minutes: int
    status_minutes: int
    amount_due: int
    flags: list[str]


@dataclass(frozen=True)
class BoardColumn:
    status: str
    count: int
    cards: list[BoardCard]


@dataclass(frozen=True)
class BoardSummary:
    delivered_today: int
    cancelled_today: int


@dataclass(frozen=True)
class BoardThresholds:
    late_minutes: int
    stuck_minutes: int


@dataclass(frozen=True)
class Board:
    version: str
    generated_at: datetime
    thresholds: BoardThresholds
    columns: list[BoardColumn]
    summary: BoardSummary


class BoardRepo(Protocol):
    async def counts(self, store_id: str, statuses: tuple[str, ...]) -> dict[str, int]: ...

    async def rows(
        self, store_id: str, statuses: tuple[str, ...], per_status: int
    ) -> list[BoardRow]: ...

    async def finished_between(
        self, store_id: str, low: datetime, high: datetime
    ) -> BoardSummary: ...

    async def version(self, store_id: str, statuses: tuple[str, ...]) -> str: ...


def tashkent_day_bounds(day: date) -> tuple[datetime, datetime]:
    low = datetime.combine(day, time.min, STORE_TIME_ZONE)
    return low, datetime.combine(day + timedelta(days=1), time.min, STORE_TIME_ZONE)


def minutes_between(start: datetime, now: datetime) -> int:
    return max(0, int((now - start).total_seconds() // 60))


def card_for(row: BoardRow, now: datetime, late_minutes: int, stuck_minutes: int) -> BoardCard:
    age = minutes_between(row.placed_at, now)
    in_status = minutes_between(row.status_since, now)
    due = amount_due(row.total, row.amount_paid, row.status)
    flags: list[str] = []
    if age > late_minutes:
        flags.append("late")
    if row.status in STUCK_STATUSES and in_status > stuck_minutes:
        flags.append("stuck")
    if row.payment_method == TRANSFER and due > 0:
        flags.append("transfer_unpaid")
    if row.payment_method == CLICK and due > 0:
        flags.append("click_unpaid")
    if row.payment_method == PAYME and due > 0:
        flags.append("payme_unpaid")
    if row.status == OrderStatus.AWAITING_CUSTOMER.value:
        flags.append("awaiting_customer")
    if row.status == OrderStatus.DELIVERY_FAILED.value:
        flags.append("delivery_failed")
    return BoardCard(row, age, in_status, due, flags)


@dataclass
class BoardService:
    repo: BoardRepo
    settings: SettingsReader
    clock: Clock

    async def board(self, store_id: str) -> Board:
        now = self.clock.now()
        late = int(await self.settings.get("ops.late_minutes", store_id))
        stuck = int(await self.settings.get("ops.stuck_minutes", store_id))
        version = await self.repo.version(store_id, BOARD_STATUSES)
        counts = await self.repo.counts(store_id, BOARD_STATUSES)
        rows = await self.repo.rows(store_id, BOARD_STATUSES, COLUMN_LIMIT)
        low, high = tashkent_day_bounds(now.astimezone(STORE_TIME_ZONE).date())
        summary = await self.repo.finished_between(store_id, low, high)
        by_status: dict[str, list[BoardCard]] = {status: [] for status in BOARD_STATUSES}
        for row in sorted(rows, key=lambda r: (r.placed_at, r.number)):
            if row.status in by_status:
                by_status[row.status].append(card_for(row, now, late, stuck))
        columns = [
            BoardColumn(status, counts.get(status, 0), by_status[status][:COLUMN_LIMIT])
            for status in BOARD_STATUSES
        ]
        return Board(version, now, BoardThresholds(late, stuck), columns, summary)

    async def version(self, store_id: str) -> str:
        return await self.repo.version(store_id, BOARD_STATUSES)
