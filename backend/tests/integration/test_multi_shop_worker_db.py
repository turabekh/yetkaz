from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Store
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.jobs.entities import JobStatus
from app.core.jobs.registry import (
    DAILY_ALERTS,
    ORDER_NOTIFY,
    PRUNE_GUEST_CARTS,
    VOICE_RETENTION,
    VOICE_STUCK_SWEEP,
)
from app.core.jobs.service import JobsService, Worker
from app.core.messaging.fakes import FakeMessenger
from app.core.settings.fakes import FakeEnvironment
from app.infra.accounts import settings_service_factory
from app.infra.db.models import JobRow
from app.infra.db.repos.accounts import SqlStoreRepo
from app.infra.db.repos.jobs import SqlHeartbeatRepo, SqlJobRepo
from app.infra.worker import ensure_periodic_jobs, store_is_active, worker_handlers
from tests.integration.test_f007_auth_api import login

pytest_plugins = ["tests.integration.test_f007_auth_api"]

SEEDED = sorted([DAILY_ALERTS, PRUNE_GUEST_CARTS, VOICE_RETENTION, VOICE_STUCK_SWEEP])


async def pending_kinds(session: AsyncSession, store: str) -> list[str]:
    rows = await session.scalars(
        select(JobRow.kind).where(JobRow.store_id == store, JobRow.status == JobStatus.QUEUED.value)
    )
    return sorted(rows.all())


class NoClaims(SqlJobRepo):
    async def claim(self, worker_id, now, stale_before, limit):
        return []


def worker_on(session: AsyncSession, clock, handlers, **extra) -> Worker:
    @asynccontextmanager
    async def unit_of_work() -> AsyncIterator[AsyncSession]:
        yield session
        await session.flush()

    return Worker(
        worker_id="test-multi",
        version="test",
        clock=clock,
        unit_of_work=unit_of_work,
        jobs=SqlJobRepo,
        heartbeats=SqlHeartbeatRepo,
        settings=settings_service_factory(clock, FakeEnvironment()),
        handlers=handlers,
        store_active=store_is_active,
        **extra,
    )


async def test_two_active_shops_each_get_every_periodic_job_exactly_once(
    db_session, store_id, store_b
):
    ensure = ensure_periodic_jobs(FixedClock())
    await ensure(db_session)
    assert await pending_kinds(db_session, store_id) == SEEDED
    assert await pending_kinds(db_session, store_b) == SEEDED
    await ensure(db_session)
    assert await pending_kinds(db_session, store_id) == SEEDED
    assert await pending_kinds(db_session, store_b) == SEEDED


async def test_a_shop_created_later_gets_its_periodic_jobs_on_the_next_ensure(db_session, store_id):
    ensure = ensure_periodic_jobs(FixedClock())
    await ensure(db_session)
    late = Store(new_id(), "Late shop", f"late-{new_id()[-12:]}")
    await SqlStoreRepo(db_session).add(late)
    assert await pending_kinds(db_session, late.id) == []
    await ensure(db_session)
    assert await pending_kinds(db_session, late.id) == SEEDED
    assert await pending_kinds(db_session, store_id) == SEEDED


async def test_the_worker_ensures_on_start_and_again_after_a_minute(db_session, store_id):
    clock = FixedClock()
    runs: list[int] = []

    async def ensure(session):
        runs.append(1)

    worker = worker_on(db_session, clock, {}, ensure_periodic=ensure)
    worker.jobs = NoClaims
    await worker.run_once()
    await worker.run_once()
    assert len(runs) == 1
    clock.advance(timedelta(seconds=60))
    await worker.run_once()
    assert len(runs) == 2


async def test_an_inactive_shop_gets_no_periodic_jobs(db_session, store_id, store_b):
    await SqlStoreRepo(db_session).set_active(store_b, False)
    await ensure_periodic_jobs(FixedClock())(db_session)
    assert await pending_kinds(db_session, store_b) == []
    assert await pending_kinds(db_session, store_id) == SEEDED


async def test_a_periodic_job_of_an_inactive_shop_does_not_run_or_reschedule(
    db_session, store_id, store_b
):
    clock = FixedClock()
    real = worker_handlers(clock, FakeMessenger())
    ran: list[tuple[str, str]] = []

    def recording(kind):
        async def handle(payload, context):
            ran.append((kind, context.store_id))
            await real[kind](payload, context)

        return handle

    async def notify(payload, context):
        ran.append((ORDER_NOTIFY, context.store_id))

    handlers = {**real, DAILY_ALERTS: recording(DAILY_ALERTS), ORDER_NOTIFY: notify}
    jobs = JobsService(SqlJobRepo(db_session), clock, handlers)
    paused = await jobs.enqueue(DAILY_ALERTS, {"scheduled": True}, store_b)
    running = await jobs.enqueue(DAILY_ALERTS, {"scheduled": True}, store_id)
    customer = await jobs.enqueue(ORDER_NOTIFY, {}, store_b)
    await SqlStoreRepo(db_session).set_active(store_b, False)
    worker = worker_on(db_session, clock, handlers)
    for job in (paused, running, customer):
        await worker.process(job)
    assert ran == [(DAILY_ALERTS, store_id), (ORDER_NOTIFY, store_b)]
    kinds_b = await pending_kinds(db_session, store_b)
    assert kinds_b.count(DAILY_ALERTS) == 1
    assert (await pending_kinds(db_session, store_id)).count(DAILY_ALERTS) == 2


async def test_worker_tuning_uses_registry_defaults_without_a_fallback_shop(db_session, store_id):
    worker = worker_on(db_session, FixedClock(), {})
    assert await worker.tuning(db_session, "system.job_max_attempts") >= 1
    assert worker.store_id is None


async def test_dev_health_counts_only_the_admins_own_shop_jobs(
    application, client, db_session, store_id, store_b
):
    application.state.app_env = "dev"
    jobs = JobsService(SqlJobRepo(db_session), FixedClock())
    await jobs.enqueue("system.noop", {}, store_id)
    await jobs.enqueue("system.noop", {}, store_b)
    await jobs.enqueue("system.noop", {}, store_b)
    await login(client)
    body = (await client.get("/api/admin/dev/health")).json()
    assert body["queue_depth"] == 1
    assert await SqlJobRepo(db_session).depth(store_b) == 2
    assert await SqlJobRepo(db_session).depth() >= 3
