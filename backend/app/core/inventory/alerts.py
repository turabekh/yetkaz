from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Protocol

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.alert_texts import format_qty, texts_for
from app.core.inventory.entities import QTY_PLACES, ZERO
from app.core.inventory.overview import StockRow, StockStatus, stock_status
from app.core.inventory.ports import SettingsReader
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import DAILY_ALERTS, Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.timezone import STORE_TIME_ZONE

KEEP_RUNS = 30
SUMMARY_LINES = 10
MANUAL_KEY = f"{DAILY_ALERTS}:manual"
SCHEDULED_KEY = f"{DAILY_ALERTS}:scheduled"
MESSAGE_LIMIT = 4096
NAME_LIMIT = 60
DEFAULT_DAILY_TIME = "08:00"
ALERT_STATUSES = frozenset({StockStatus.LOW, StockStatus.OUT, StockStatus.NEGATIVE})


@dataclass(frozen=True)
class ReceiptBatch:
    qty: Decimal
    expiry_date: date | None


@dataclass(frozen=True)
class ExpiryCandidate:
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    on_hand: Decimal
    receipts_newest_first: tuple[ReceiptBatch, ...]


@dataclass(frozen=True)
class LowItem:
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    on_hand: Decimal
    available: Decimal
    threshold: Decimal
    status: StockStatus


@dataclass(frozen=True)
class ExpiringItem:
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    expiry_date: date
    qty: Decimal
    days_left: int


@dataclass(frozen=True)
class AlertLists:
    low: list[LowItem]
    expiring: list[ExpiringItem]


@dataclass(frozen=True)
class AlertRun:
    id: str
    store_id: str
    generated_at: datetime
    low_count: int
    expiring_count: int
    summary_sent: int
    summary_skipped: int
    summary_failed: int
    low: list[LowItem]
    expiring: list[ExpiringItem]


@dataclass(frozen=True)
class Owner:
    user_id: str
    telegram_id: int | None
    locale: str


class AlertRepo(Protocol):
    async def low_rows(self, store_id: str, low_default: Decimal) -> list[StockRow]: ...

    async def expiry_candidates(self, store_id: str) -> list[ExpiryCandidate]: ...

    async def owners(self, store_id: str) -> list[Owner]: ...

    async def save_run(self, run: AlertRun) -> None: ...

    async def prune_runs(self, store_id: str, keep: int) -> None: ...

    async def latest_run(self, store_id: str) -> AlertRun | None: ...


def remaining_batches(
    on_hand: Decimal, receipts_newest_first: Sequence[ReceiptBatch]
) -> list[ReceiptBatch]:
    left = on_hand
    kept: list[ReceiptBatch] = []
    for batch in receipts_newest_first:
        if left <= 0:
            break
        take = min(batch.qty, left)
        kept.append(ReceiptBatch(take, batch.expiry_date))
        left -= take
    return kept


def expiring_items(candidate: ExpiryCandidate, today: date, expiry_days: int) -> list[ExpiringItem]:
    horizon = today + timedelta(days=expiry_days)
    items = []
    for batch in remaining_batches(candidate.on_hand, candidate.receipts_newest_first):
        if batch.expiry_date is None or batch.expiry_date > horizon:
            continue
        items.append(
            ExpiringItem(
                candidate.product_id,
                candidate.name_uz,
                candidate.name_ru,
                candidate.unit,
                batch.expiry_date,
                batch.qty.quantize(QTY_PLACES),
                (batch.expiry_date - today).days,
            )
        )
    return items


def parse_daily_time(value: str) -> time:
    try:
        hours, minutes = value.split(":")
        return time(int(hours), int(minutes))
    except (ValueError, AttributeError):
        hours, minutes = DEFAULT_DAILY_TIME.split(":")
        return time(int(hours), int(minutes))


def next_daily_run(now: datetime, daily_time: str) -> datetime:
    local = now.astimezone(STORE_TIME_ZONE)
    at = parse_daily_time(daily_time)
    candidate = datetime.combine(local.date(), at, tzinfo=STORE_TIME_ZONE)
    if candidate <= local:
        candidate = datetime.combine(local.date() + timedelta(days=1), at, tzinfo=STORE_TIME_ZONE)
    return candidate.astimezone(now.tzinfo)


def name_in(locale: str, name_uz: str, name_ru: str) -> str:
    return name_ru if locale == "ru" else name_uz


def short_name(name: str) -> str:
    return name if len(name) <= NAME_LIMIT else name[:NAME_LIMIT] + "…"


def section(
    t: dict[str, str], header: str, lines: list[str], used: int, budget: int
) -> tuple[list[str], int]:
    out = [header]
    used += len(header) + 1
    reserve = len(t["more"].format(count=10**6)) + 1
    shown = 0
    for line in lines[:SUMMARY_LINES]:
        if used + len(line) + 1 + reserve > budget:
            break
        out.append(line)
        used += len(line) + 1
        shown += 1
    if shown < len(lines):
        more = t["more"].format(count=len(lines) - shown)
        out.append(more)
        used += len(more) + 1
    return out, used


def summary_text(locale: str, lists: AlertLists) -> str:
    t = texts_for(locale)
    low_lines = [
        t["low_line"].format(
            name=short_name(name_in(locale, i.name_uz, i.name_ru)),
            available=format_qty(locale, i.available, i.unit),
        )
        for i in lists.low
    ]
    expiring_lines = [
        t["expiring_line"].format(
            name=short_name(name_in(locale, e.name_uz, e.name_ru)),
            qty=format_qty(locale, e.qty, e.unit),
            expiry_date=e.expiry_date.isoformat(),
        )
        for e in lists.expiring
    ]
    header_expiring = t["expiring"].format(count=len(lists.expiring))
    head = [t["title"], ""]
    used = sum(len(x) + 1 for x in head)
    tail_reserve = len(header_expiring) + 2 + len(t["more"].format(count=10**6)) + 1
    low_part, used = section(
        t, t["low"].format(count=len(lists.low)), low_lines, used, MESSAGE_LIMIT - tail_reserve
    )
    expiring_part, _ = section(t, header_expiring, expiring_lines, used + 1, MESSAGE_LIMIT)
    return "\n".join([*head, *low_part, "", *expiring_part])[:MESSAGE_LIMIT]


@dataclass
class AlertService:
    repo: AlertRepo
    settings: SettingsReader
    messenger: Messenger
    clock: Clock

    async def build(self, store_id: str, today: date) -> AlertLists:
        low_default = Decimal(await self.settings.get("inventory.low_default", store_id))
        expiry_days = int(await self.settings.get("alerts.expiry_days", store_id))
        low = []
        for row in await self.repo.low_rows(store_id, low_default):
            status = stock_status(row.on_hand, row.reserved, row.threshold, low_default)
            if status not in ALERT_STATUSES:
                continue
            threshold = row.threshold if row.threshold is not None else low_default
            low.append(
                LowItem(
                    row.product_id,
                    row.name_uz,
                    row.name_ru,
                    row.unit,
                    row.on_hand,
                    row.available,
                    threshold,
                    status,
                )
            )
        expiring = [
            item
            for candidate in await self.repo.expiry_candidates(store_id)
            if candidate.on_hand > ZERO
            for item in expiring_items(candidate, today, expiry_days)
        ]
        expiring.sort(key=lambda e: (e.expiry_date, e.name_uz, e.product_id))
        return AlertLists(low, expiring)

    async def run(self, store_id: str) -> AlertRun:
        now = self.clock.now()
        lists = await self.build(store_id, now.astimezone(STORE_TIME_ZONE).date())
        sent = skipped = failed = 0
        if await self.settings.get("alerts.owner_summary", store_id):
            for owner in await self.repo.owners(store_id):
                if owner.telegram_id is None:
                    skipped += 1
                    continue
                try:
                    await self.messenger.send(owner.telegram_id, summary_text(owner.locale, lists))
                except Exception:
                    failed += 1
                    continue
                sent += 1
        run = AlertRun(
            new_id(),
            store_id,
            now,
            len(lists.low),
            len(lists.expiring),
            sent,
            skipped,
            failed,
            lists.low,
            lists.expiring,
        )
        await self.repo.save_run(run)
        await self.repo.prune_runs(store_id, KEEP_RUNS)
        return run

    async def latest(self, store_id: str) -> AlertRun | None:
        return await self.repo.latest_run(store_id)


@dataclass
class AlertScheduler:
    jobs: JobsService
    settings: SettingsReader
    clock: Clock

    async def ensure_daily(self, store_id: str) -> datetime:
        daily_time = await self.settings.get("alerts.daily_time", store_id)
        run_at = next_daily_run(self.clock.now(), daily_time)
        await self.jobs.enqueue(
            DAILY_ALERTS, {"scheduled": True}, store_id, run_at=run_at, dedupe_key=SCHEDULED_KEY
        )
        return run_at


@dataclass
class AlertRequests:
    jobs: JobsService
    audit: AuditService

    async def request_run(self, store_id: str) -> bool:
        job = await self.jobs.enqueue(
            DAILY_ALERTS, {"manual": True}, store_id, dedupe_key=MANUAL_KEY
        )
        if job is not None:
            await self.audit.record("stock_alerts.run_requested", "job", job.id, store_id=store_id)
        return job is not None


def daily_alerts_handler(
    alerts: Callable[[Any], AlertService],
    scheduler: Callable[[Any], AlertScheduler],
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        factory = unit_of_work or context.unit_of_work
        if factory is None:
            raise RuntimeError("unit of work missing")
        async with factory() as session:
            await scheduler(session).ensure_daily(context.store_id)
        async with factory() as session:
            await alerts(session).run(context.store_id)

    return handle
