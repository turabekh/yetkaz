from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.clock import FixedClock
from app.core.inventory.alert_texts import format_qty
from app.core.inventory.alerts import (
    SCHEDULED_KEY,
    AlertLists,
    AlertScheduler,
    AlertService,
    ExpiryCandidate,
    LowItem,
    Owner,
    ReceiptBatch,
    daily_alerts_handler,
    expiring_items,
    next_daily_run,
    remaining_batches,
    summary_text,
)
from app.core.inventory.overview import StockRow, StockStatus
from app.core.jobs.entities import JobContext, JobStatus
from app.core.jobs.fakes import InMemoryJobRepo
from app.core.jobs.registry import DAILY_ALERTS
from app.core.jobs.service import JobsService
from app.core.messaging.fakes import FakeMessenger
from app.core.settings.registry import REGISTRY

D = Decimal
TODAY = date(2026, 3, 10)


class Settings:
    def __init__(self, **overrides):
        self.values = {k: d.default for k, d in REGISTRY.items()} | overrides

    async def get(self, key, store_id=None):
        return self.values[key]


class Repo:
    def __init__(self, rows=(), candidates=(), owners=()):
        self.rows = list(rows)
        self.candidates = list(candidates)
        self.owner_list = list(owners)
        self.runs = []

    async def low_rows(self, store_id, low_default):
        return self.rows

    async def expiry_candidates(self, store_id):
        return self.candidates

    async def owners(self, store_id):
        return self.owner_list

    async def save_run(self, run):
        self.runs.append(run)

    async def prune_runs(self, store_id, keep):
        self.runs = self.runs[-keep:]

    async def latest_run(self, store_id):
        return self.runs[-1] if self.runs else None


def row(name, on_hand, reserved="0", threshold=None):
    return StockRow(
        f"p-{name}",
        name,
        f"{name}-ru",
        "kg",
        None,
        D(on_hand),
        D(reserved),
        D(threshold) if threshold is not None else None,
        None,
    )


def batch(qty, expiry=None):
    return ReceiptBatch(D(qty), expiry)


def candidate(on_hand, *batches, name="Sut"):
    return ExpiryCandidate(f"p-{name}", name, f"{name}-ru", "l", D(on_hand), tuple(batches))


ALLOCATION_CASES = [
    ("newest batch covers all stock", "3", [batch("5"), batch("4")], ["3"]),
    ("stock spans two newest batches", "7", [batch("5"), batch("4"), batch("9")], ["5", "2"]),
    ("stock exceeds all receipts", "20", [batch("5"), batch("4")], ["5", "4"]),
    ("zero on hand keeps nothing", "0", [batch("5")], []),
    ("negative on hand keeps nothing", "-2", [batch("5")], []),
    ("no receipts keeps nothing", "4", [], []),
]


@pytest.mark.parametrize(
    ("case", "on_hand", "batches", "expected"),
    ALLOCATION_CASES,
    ids=[c[0] for c in ALLOCATION_CASES],
)
def test_remaining_stock_is_allocated_to_newest_receipts_first(case, on_hand, batches, expected):
    assert [str(b.qty) for b in remaining_batches(D(on_hand), batches)] == expected


def service(repo, messenger=None, **settings):
    clock = FixedClock(datetime(2026, 3, 10, 4, 0, tzinfo=UTC))
    return AlertService(repo, Settings(**settings), messenger or FakeMessenger(), clock)


async def test_expiring_list_timeline_lists_only_remaining_batches_inside_the_window():
    timeline = candidate(
        "6",
        batch("4", date(2026, 3, 12)),
        batch("3", None),
        batch("10", date(2026, 3, 1)),
    )
    old_stock = candidate("2", batch("2", date(2026, 3, 8)), name="Qatiq")
    far = candidate("1", batch("1", date(2026, 4, 30)), name="Yogurt")
    lists = await service(Repo(candidates=[timeline, old_stock, far])).build("s", TODAY)
    assert [(e.name_uz, str(e.qty), e.expiry_date, e.days_left) for e in lists.expiring] == [
        ("Qatiq", "2.000", date(2026, 3, 8), -2),
        ("Sut", "4.000", date(2026, 3, 12), 2),
    ]


async def test_expiry_days_setting_widens_the_window():
    far = candidate("1", batch("1", date(2026, 3, 25)), name="Yogurt")
    narrow = await service(Repo(candidates=[far])).build("s", TODAY)
    wide = await service(Repo(candidates=[far]), **{"alerts.expiry_days": 30}).build("s", TODAY)
    assert narrow.expiring == []
    assert [e.days_left for e in wide.expiring] == [15]


async def test_low_list_uses_product_threshold_or_low_default_and_f110_statuses():
    rows = [
        row("Anor", "10"),
        row("Banan", "2", threshold="2"),
        row("Choy", "-1.5"),
        row("Dolma", "3", reserved="3"),
        row("Ekin", "4"),
    ]
    lists = await service(Repo(rows=rows), **{"inventory.low_default": D("4")}).build("s", TODAY)
    assert [(i.name_uz, i.status, str(i.threshold)) for i in lists.low] == [
        ("Banan", StockStatus.LOW, "2"),
        ("Choy", StockStatus.NEGATIVE, "4"),
        ("Dolma", StockStatus.OUT, "4"),
        ("Ekin", StockStatus.LOW, "4"),
    ]


async def test_run_sends_owner_summary_in_locale_and_skips_owners_without_telegram():
    messenger = FakeMessenger()
    owners = [Owner("u1", 111, "uz"), Owner("u2", 222, "ru"), Owner("u3", None, "uz")]
    repo = Repo(rows=[row("Banan", "1", threshold="2")], owners=owners)
    run = await service(repo, messenger).run("s")
    assert [m.chat_id for m in messenger.outbox] == [111, 222]
    assert messenger.outbox[0].text.startswith("Kunlik ombor hisoboti")
    assert "Banan: 1 kg" in messenger.outbox[0].text
    assert "Banan-ru: 1 кг" in messenger.outbox[1].text
    assert (run.summary_sent, run.summary_skipped, run.low_count) == (2, 1, 1)
    assert repo.runs == [run]


async def test_run_with_owner_summary_off_sends_nothing_but_persists_the_run():
    messenger = FakeMessenger()
    repo = Repo(owners=[Owner("u1", 111, "uz")])
    run = await service(repo, messenger, **{"alerts.owner_summary": False}).run("s")
    assert messenger.outbox == []
    assert repo.runs == [run]


async def test_only_the_last_thirty_runs_are_kept():
    repo = Repo()
    alerts = service(repo)
    for _ in range(32):
        await alerts.run("s")
    assert len(repo.runs) == 30


def test_summary_caps_each_list_at_ten_lines_with_and_n_more():
    low = [
        LowItem(f"p{n}", f"Mahsulot {n}", f"Tovar {n}", "dona", D(0), D(0), D(1), StockStatus.OUT)
        for n in range(13)
    ]
    text = summary_text("uz", AlertLists(low, []))
    assert "Mahsulot 9" in text
    assert "Mahsulot 10" not in text
    assert "… va yana 3 ta" in text


SCHEDULE_CASES = [
    (
        "before today's time runs today",
        datetime(2026, 3, 10, 2, 0, tzinfo=UTC),
        "08:00",
        datetime(2026, 3, 10, 3, 0, tzinfo=UTC),
    ),
    (
        "after today's time runs tomorrow",
        datetime(2026, 3, 10, 3, 0, tzinfo=UTC),
        "08:00",
        datetime(2026, 3, 11, 3, 0, tzinfo=UTC),
    ),
    (
        "tashkent day differs from utc day",
        datetime(2026, 3, 10, 20, 0, tzinfo=UTC),
        "00:30",
        datetime(2026, 3, 11, 19, 30, tzinfo=UTC),
    ),
]


@pytest.mark.parametrize(
    ("case", "now", "daily_time", "expected"), SCHEDULE_CASES, ids=[c[0] for c in SCHEDULE_CASES]
)
def test_next_daily_run_is_at_daily_time_in_tashkent(case, now, daily_time, expected):
    assert next_daily_run(now, daily_time) == expected


async def test_ensure_daily_twice_queues_one_job_so_restart_does_not_duplicate():
    clock = FixedClock(datetime(2026, 3, 10, 2, 0, tzinfo=UTC))
    repo = InMemoryJobRepo()
    scheduler = AlertScheduler(JobsService(repo, clock), Settings(), clock)
    first = await scheduler.ensure_daily("s")
    await scheduler.ensure_daily("s")
    jobs = list(repo.rows.values())
    assert len(jobs) == 1
    assert (jobs[0].kind, jobs[0].run_at, jobs[0].dedupe_key) == (
        DAILY_ALERTS,
        first,
        SCHEDULED_KEY,
    )
    assert jobs[0].dedupe_key == "inventory.daily_alerts:scheduled"


QTY_CASES = [
    ("uz", "3.000", "piece", "3"),
    ("ru", "2.000", "pack", "2"),
    ("uz", "1.500", "kg", "1,5 kg"),
    ("ru", "1.500", "kg", "1,5 кг"),
    ("uz", "0.250", "l", "0,25 l"),
    ("ru", "2.000", "l", "2 л"),
    ("uz", "0.000", "piece", "0"),
]


@pytest.mark.parametrize(("locale", "value", "unit", "expected"), QTY_CASES)
def test_summary_quantities_follow_a99_unit_rule_with_locale_words(locale, value, unit, expected):
    assert format_qty(locale, D(value), unit) == expected


def test_summary_has_no_admin_bot_command_line():
    low = [LowItem("p", "Olma", "Яблоко", "piece", D(1), D(1), D(2), StockStatus.LOW)]
    assert "/admin" not in summary_text("uz", AlertLists(low, []))


def test_summary_with_long_names_stays_under_telegram_limit_and_counts_the_rest():
    long_name = "N" * 200
    low = [
        LowItem(f"p{n}", long_name, long_name, "kg", D(1), D(1), D(2), StockStatus.LOW)
        for n in range(300)
    ]
    expiring = [expiring_item(long_name, n) for n in range(300)]
    for locale in ("uz", "ru"):
        text = summary_text(locale, AlertLists(low, expiring))
        assert len(text) <= 4096
        assert "N" * 60 + "…" in text
        assert "N" * 61 not in text
    assert "… va yana 290 ta" in summary_text("uz", AlertLists(low, expiring))
    assert "… и ещё 290" in summary_text("ru", AlertLists(low, expiring))


def expiring_item(name, n):
    return expiring_items(
        ExpiryCandidate(f"e{n}", name, name, "piece", D(1), (batch("1", TODAY),)), TODAY, 7
    )[0]


def test_reversed_receipt_left_out_by_the_repo_leaves_the_short_dated_batch_listed():
    r1 = batch("10", date(2026, 3, 13))
    with_reversed = candidate("10", batch("10", date(2027, 1, 1)), r1)
    without_reversed = candidate("10", r1)
    assert expiring_items(with_reversed, TODAY, 7) == []
    assert [(e.qty, e.days_left) for e in expiring_items(without_reversed, TODAY, 7)] == [
        (D("10.000"), 3)
    ]


class FlakyMessenger(FakeMessenger):
    async def send(self, chat_id, text):
        if chat_id == 222:
            raise ConnectionError("telegram down")
        await super().send(chat_id, text)


async def test_one_owner_send_failure_is_counted_and_the_run_is_still_saved():
    messenger = FlakyMessenger()
    owners = [Owner("u1", 111, "uz"), Owner("u2", 222, "ru"), Owner("u3", 333, "uz")]
    repo = Repo(rows=[row("Banan", "1", threshold="2")], owners=owners)
    run = await service(repo, messenger).run("s")
    assert [m.chat_id for m in messenger.outbox] == [111, 333]
    assert (run.summary_sent, run.summary_failed) == (2, 1)
    assert repo.runs == [run]


@asynccontextmanager
async def no_session():
    yield None


def scheduled_world(clock, settings):
    jobs = InMemoryJobRepo()
    scheduler = AlertScheduler(JobsService(jobs, clock), settings, clock)
    return jobs, scheduler


async def run_handler(clock, scheduler, alerts, payload=None):
    handler = daily_alerts_handler(lambda s: alerts, lambda s: scheduler, no_session)
    await handler(payload or {"scheduled": True}, JobContext("j", "s", 1, clock.now()))


def queued(jobs):
    return [j for j in jobs.rows.values() if j.status is JobStatus.QUEUED]


async def test_daily_time_moved_later_keeps_next_run_queued_after_this_run_finishes():
    clock = FixedClock(datetime(2026, 3, 10, 2, 0, tzinfo=UTC))
    settings = Settings()
    jobs, scheduler = scheduled_world(clock, settings)
    await scheduler.ensure_daily("s")
    clock.at = datetime(2026, 3, 10, 3, 0, tzinfo=UTC)
    [running] = await jobs.claim("w", clock.now(), clock.now() - timedelta(hours=1), 5)
    settings.values["alerts.daily_time"] = "10:00"
    await run_handler(clock, scheduler, service(Repo()))
    await jobs.complete(running.id, "w", clock.now())
    assert [(j.run_at, j.dedupe_key) for j in queued(jobs)] == [
        (datetime(2026, 3, 10, 5, 0, tzinfo=UTC), SCHEDULED_KEY)
    ]


async def test_restart_after_daily_time_change_leaves_exactly_one_scheduled_run():
    clock = FixedClock(datetime(2026, 3, 10, 2, 0, tzinfo=UTC))
    settings = Settings()
    jobs, scheduler = scheduled_world(clock, settings)
    await scheduler.ensure_daily("s")
    settings.values["alerts.daily_time"] = "10:00"
    await scheduler.ensure_daily("s")
    assert len(queued(jobs)) == 1


class BrokenAlerts:
    async def run(self, store_id):
        raise RuntimeError("build failed")


async def test_failing_run_still_leaves_the_next_run_queued():
    clock = FixedClock(datetime(2026, 3, 10, 3, 0, tzinfo=UTC))
    jobs, scheduler = scheduled_world(clock, Settings())
    with pytest.raises(RuntimeError):
        await run_handler(clock, scheduler, BrokenAlerts())
    assert [j.run_at for j in queued(jobs)] == [datetime(2026, 3, 11, 3, 0, tzinfo=UTC)]


async def test_manual_run_repairs_a_missing_schedule():
    clock = FixedClock(datetime(2026, 3, 10, 3, 0, tzinfo=UTC))
    jobs, scheduler = scheduled_world(clock, Settings())
    await run_handler(clock, scheduler, service(Repo()), {"manual": True})
    assert [j.dedupe_key for j in queued(jobs)] == [SCHEDULED_KEY]
