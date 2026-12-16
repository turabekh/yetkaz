from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.core.accounts.entities import Role
from app.core.inventory.alerts import SCHEDULED_KEY, daily_alerts_handler
from app.core.inventory.entities import MovementDraft, MovementType
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import DAILY_ALERTS
from app.core.jobs.service import JobsService, Worker
from app.core.messaging.fakes import FakeMessenger
from app.core.orders.cart_jobs import PRUNE_SCHEDULED_KEY
from app.core.settings.fakes import FakeEnvironment
from app.core.voice.retention import RETENTION_SCHEDULED_KEY
from app.core.voice.stuck import STUCK_SCHEDULED_KEY
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import JobRow, ProductRow, UserRow
from app.infra.db.repos.jobs import SqlHeartbeatRepo, SqlJobRepo
from app.infra.stock_alerts import alert_handler, alert_scheduler_factory
from app.infra.worker import schedule_on_start, worker_handlers
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login
from tests.integration.test_f014_jobs_db import committed_store
from tests.integration.test_f107_receiving_api import RECEIPTS, add_line, add_product, new_draft

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
committed_store = committed_store

ALERTS = "/api/admin/stock/alerts"


@pytest.fixture
async def owner(client, store_id):
    response = await login(client)
    assert response.status_code == 200
    return store_id


async def receive(application, db_session, store, product_id, qty, expiry=None):
    inventory = application.state.inventory_service(db_session)
    await inventory.post(
        store,
        [
            MovementDraft(
                product_id, Decimal(qty), MovementType.RECEIPT, "receipt", expiry_date=expiry
            )
        ],
    )


async def test_alerts_are_empty_before_the_first_run(client, owner):
    response = await client.get(ALERTS)
    assert response.status_code == 200
    assert response.json() == {"run": None, "low": [], "expiring": []}


async def test_daily_job_persists_lists_and_sends_owner_summary(
    application, client, owner, db_session, clock
):
    clock.at = datetime(2026, 3, 10, 4, 0, tzinfo=UTC)
    sut = await add_product(db_session, owner, "Sut")
    guruch = await add_product(db_session, owner, "Guruch")
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == sut).values(track_expiry=True)
    )
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == guruch).values(low_stock_threshold=Decimal("5"))
    )
    await db_session.execute(
        update(UserRow).where(UserRow.store_id == owner).values(telegram_id=777)
    )
    await receive(application, db_session, owner, sut, "4", date(2026, 3, 1))
    await receive(application, db_session, owner, sut, "2", date(2026, 3, 12))
    await receive(application, db_session, owner, guruch, "3")
    await application.state.inventory_service(db_session).post(
        owner, [MovementDraft(sut, Decimal("-2"), MovementType.SALE_INSTORE, "sale")]
    )
    messenger = FakeMessenger()
    handler = alert_handler(clock, messenger)

    async def uow():
        yield db_session

    await handler(
        {"scheduled": True}, JobContext("j", owner, 1, clock.now(), asynccontextmanager(uow))
    )
    assert (await login(client)).status_code == 200
    body = (await client.get(ALERTS)).json()
    assert body["run"]["low_count"] == 1
    assert body["low"] == [
        {
            "product_id": guruch,
            "name_uz": "Guruch",
            "name_ru": "Guruch-ru",
            "unit": "kg",
            "on_hand": "3.000",
            "available": "3.000",
            "threshold": "5.000",
            "status": "low",
        }
    ]
    assert [
        (e["product_id"], e["qty"], e["expiry_date"], e["days_left"]) for e in body["expiring"]
    ] == [
        (sut, "2.000", "2026-03-01", -9),
        (sut, "2.000", "2026-03-12", 2),
    ]
    assert [m.chat_id for m in messenger.outbox] == [777]
    queued = (await db_session.scalars(select(JobRow).where(JobRow.kind == DAILY_ALERTS))).all()
    assert [j.run_at for j in queued] == [datetime(2026, 3, 11, 3, 0, tzinfo=UTC)]


async def test_worker_restart_keeps_one_pending_daily_job(application, owner, db_session, clock):
    scheduler = alert_scheduler_factory(clock)
    await scheduler(db_session).ensure_daily(owner)
    await scheduler(db_session).ensure_daily(owner)
    rows = (await db_session.scalars(select(JobRow).where(JobRow.kind == DAILY_ALERTS))).all()
    assert len(rows) == 1


async def test_run_now_enqueues_once_while_pending(client, owner, db_session):
    first = await client.post(f"{ALERTS}/run")
    second = await client.post(f"{ALERTS}/run")
    assert (first.status_code, first.json()) == (202, {"queued": True})
    assert second.json() == {"queued": False}
    rows = (await db_session.scalars(select(JobRow).where(JobRow.kind == DAILY_ALERTS))).all()
    assert [r.payload for r in rows] == [{"manual": True}]


@pytest.mark.parametrize("role", [Role.OPERATOR, Role.PICKER, Role.COURIER, Role.CASHIER])
async def test_alerts_api_refuses_non_admin_roles(client, store_id, db_session, role):
    await add_user(db_session, store_id, "sam", [role])
    assert (await login(client, "sam")).status_code == 200
    assert (await client.get(ALERTS)).status_code == 403
    assert (await client.post(f"{ALERTS}/run")).status_code == 403


async def test_job_dedupe_allows_a_new_job_after_the_previous_one_finished(
    owner, db_session, clock
):
    jobs = JobsService(SqlJobRepo(db_session), clock)
    first = await jobs.enqueue(DAILY_ALERTS, {}, owner, dedupe_key="k")
    await db_session.execute(update(JobRow).where(JobRow.id == first.id).values(status="done"))
    assert await jobs.enqueue(DAILY_ALERTS, {}, owner, dedupe_key="k") is not None


async def run_daily(application, db_session, store, clock, messenger=None):
    async def uow():
        yield db_session

    handler = alert_handler(clock, messenger or FakeMessenger())
    await handler(
        {"scheduled": True}, JobContext("j", store, 1, clock.now(), asynccontextmanager(uow))
    )


async def test_reversed_receipt_is_left_out_of_fifo_so_the_short_dated_batch_is_listed(
    application, client, owner, db_session, clock
):
    clock.at = datetime(2026, 3, 10, 4, 0, tzinfo=UTC)
    sut = await add_product(db_session, owner, "Sut")
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == sut).values(track_expiry=True)
    )
    assert (await login(client)).status_code == 200
    r1 = await new_draft(client)
    await add_line(client, r1["id"], sut, "10", 9000, expiry_date="2026-03-13")
    assert (await client.post(f"{RECEIPTS}/{r1['id']}/post")).status_code == 200
    r2 = await new_draft(client)
    await add_line(client, r2["id"], sut, "10", 9000, expiry_date="2027-01-01")
    assert (await client.post(f"{RECEIPTS}/{r2['id']}/post")).status_code == 200
    reversed_ = await client.post(f"{RECEIPTS}/{r2['id']}/reverse", json={"reason": "xato"})
    assert reversed_.status_code == 201, reversed_.text
    await run_daily(application, db_session, owner, clock)
    body = (await client.get(ALERTS)).json()
    assert [(e["qty"], e["expiry_date"], e["days_left"]) for e in body["expiring"]] == [
        ("10.000", "2026-03-13", 3)
    ]


async def test_alerts_get_limits_each_list_and_keeps_counts_from_the_run(
    application, client, owner, db_session, clock
):
    for n in range(4):
        await add_product(db_session, owner, f"Mahsulot {n}")
    await run_daily(application, db_session, owner, clock)
    body = (await client.get(ALERTS, params={"limit": 2})).json()
    assert len(body["low"]) == 2
    assert body["run"]["low_count"] >= 4
    assert len((await client.get(ALERTS)).json()["low"]) == min(10, body["run"]["low_count"])
    for bad in (0, 101, "x"):
        assert (await client.get(ALERTS, params={"limit": bad})).status_code == 422


def wired_worker(engine, store, clock, name, handlers=None):
    async def resolve(session):
        return store

    return Worker(
        worker_id=f"test-{name}",
        version="test",
        clock=clock,
        unit_of_work=unit_of_work_factory(build_session_factory(engine)),
        jobs=SqlJobRepo,
        heartbeats=SqlHeartbeatRepo,
        settings=settings_service_factory(clock, FakeEnvironment()),
        resolve_store=resolve,
        handlers=handlers or worker_handlers(clock, FakeMessenger()),
        ensure_periodic=lambda session: schedule_on_start(clock)(session, store),
    )


async def committed_jobs(engine, store):
    async with build_session_factory(engine)() as session:
        return (await session.scalars(select(JobRow).where(JobRow.store_id == store))).all()


async def test_two_worker_starts_through_real_wiring_leave_one_scheduled_job(
    db_engine, committed_store
):
    clock = f007.FixedClock(datetime(2026, 3, 10, 2, 0, tzinfo=UTC))
    for name in ("a", "b"):
        await wired_worker(db_engine, committed_store, clock, name).run_once()
    rows = await committed_jobs(db_engine, committed_store)
    assert sorted((r.status, r.dedupe_key) for r in rows) == sorted(
        [
            ("queued", SCHEDULED_KEY),
            ("queued", PRUNE_SCHEDULED_KEY),
            ("queued", RETENTION_SCHEDULED_KEY),
            ("queued", STUCK_SCHEDULED_KEY),
        ]
    )


async def test_failing_scheduled_run_retries_and_next_run_stays_queued_after_commit(
    db_engine, committed_store
):
    clock = f007.FixedClock(datetime(2026, 3, 10, 2, 0, tzinfo=UTC))

    class Broken:
        async def run(self, store_id):
            raise RuntimeError("build failed")

    handler = daily_alerts_handler(lambda s: Broken(), alert_scheduler_factory(clock))
    worker = wired_worker(db_engine, committed_store, clock, "c", {DAILY_ALERTS: handler})
    await worker.run_once()
    clock.at = datetime(2026, 3, 10, 3, 0, tzinfo=UTC)
    async with build_session_factory(db_engine)() as session:
        await session.execute(
            update(JobRow)
            .where(JobRow.store_id == committed_store, JobRow.status == "queued")
            .values(run_at=datetime(2000, 1, 1, tzinfo=UTC))
        )
        await session.commit()
    await worker.run_once()
    rows = await committed_jobs(db_engine, committed_store)
    queued = sorted((r.run_at, r.dedupe_key) for r in rows if r.status == "queued")
    assert (datetime(2026, 3, 11, 3, 0, tzinfo=UTC), SCHEDULED_KEY) in queued
    assert [r for r in rows if r.status == "queued" and r.dedupe_key is None]
