import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.accounts.entities import Store
from app.core.clock import FixedClock
from app.core.dev.service import DevService
from app.core.ids import new_id
from app.core.jobs.entities import JobStatus, WorkerHeartbeat
from app.core.jobs.service import JobsService, Worker
from app.core.settings.fakes import FakeEnvironment
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import JobRow, StoreRow, WorkerHeartbeatRow
from app.infra.db.repos.accounts import SqlStoreRepo
from app.infra.db.repos.health import SqlHealthProbe
from app.infra.db.repos.jobs import SqlHeartbeatRepo, SqlJobRepo


@pytest.fixture
async def committed_store(db_engine: AsyncEngine) -> AsyncIterator[str]:
    factory = build_session_factory(db_engine)
    store = Store(id=new_id(), name="Jobs test", slug=f"jobs-{new_id()[-12:]}")
    async with factory() as session:
        await SqlStoreRepo(session).add(store)
        await session.commit()
    try:
        yield store.id
    finally:
        async with factory() as session:
            await session.execute(delete(JobRow).where(JobRow.store_id == store.id))
            await session.execute(
                delete(WorkerHeartbeatRow).where(WorkerHeartbeatRow.worker_id.like("test-%"))
            )
            await session.execute(delete(StoreRow).where(StoreRow.id == store.id))
            await session.commit()


def make_worker(engine, store_id, clock, worker_id, handlers) -> Worker:
    async def resolve(session):
        return store_id

    return Worker(
        worker_id=worker_id,
        version="test",
        clock=clock,
        unit_of_work=unit_of_work_factory(build_session_factory(engine)),
        jobs=SqlJobRepo,
        heartbeats=SqlHeartbeatRepo,
        settings=settings_service_factory(clock, FakeEnvironment()),
        resolve_store=resolve,
        handlers=handlers,
    )


async def enqueue(engine, store_id, clock, count, handlers) -> list[str]:
    async with build_session_factory(engine)() as session:
        service = JobsService(SqlJobRepo(session), clock, handlers)
        ids = [(await service.enqueue("system.noop", {"n": n}, store_id)).id for n in range(count)]
        await session.commit()
    return ids


async def load(engine, job_id):
    async with build_session_factory(engine)() as session:
        return await SqlJobRepo(session).get(job_id)


async def nothing(payload, context):
    return None


async def broken(payload, context):
    raise ConnectionError("upstream refused")


async def test_two_open_transactions_claim_disjoint_jobs_with_skip_locked(
    db_engine, committed_store
):
    clock = FixedClock()
    handlers = {"system.noop": nothing}
    ids = await enqueue(db_engine, committed_store, clock, 5, handlers)
    stale = clock.now() - timedelta(minutes=10)
    factory = build_session_factory(db_engine)
    async with factory() as first, factory() as second:
        taken_first = await SqlJobRepo(first).claim("test-a", clock.now(), stale, 3)
        taken_second = await SqlJobRepo(second).claim("test-b", clock.now(), stale, 10)
        await first.rollback()
        await second.rollback()
    first_ids = {j.id for j in taken_first}
    second_ids = {j.id for j in taken_second}
    assert len(first_ids) == 3
    assert first_ids.isdisjoint(second_ids)
    assert first_ids | second_ids == set(ids)


async def test_two_workers_running_concurrently_never_run_the_same_job(db_engine, committed_store):
    clock = FixedClock()
    seen: list[str] = []

    async def record(payload, context):
        seen.append(context.job_id)
        await asyncio.sleep(0)

    handlers = {"system.noop": record}
    ids = await enqueue(db_engine, committed_store, clock, 12, handlers)
    workers = [
        make_worker(db_engine, committed_store, clock, f"test-{name}", handlers)
        for name in ("a", "b")
    ]

    async def drain(worker):
        while await worker.run_once():
            pass

    await asyncio.gather(*(drain(w) for w in workers))
    assert sorted(seen) == sorted(ids)
    for job_id in ids:
        job = await load(db_engine, job_id)
        assert (job.status, job.attempts) == (JobStatus.DONE, 1)


async def test_failed_job_is_requeued_with_backoff_and_error_then_given_up_in_postgres(
    db_engine, committed_store
):
    clock = FixedClock()
    handlers = {"system.noop": broken}
    [job_id] = await enqueue(db_engine, committed_store, clock, 1, handlers)
    worker = make_worker(db_engine, committed_store, clock, "test-a", handlers)
    await worker.run_once()
    retried = await load(db_engine, job_id)
    assert retried.status is JobStatus.QUEUED
    assert retried.run_at == clock.now() + timedelta(seconds=10)
    assert retried.last_error == "ConnectionError: upstream refused"
    assert retried.locked_by is None
    for _ in range(4):
        clock.advance(timedelta(hours=2))
        await worker.run_once()
    failed = await load(db_engine, job_id)
    assert (failed.status, failed.attempts) == (JobStatus.FAILED, 5)
    assert failed.last_error == "ConnectionError: upstream refused"


async def test_stale_running_job_is_reclaimed_by_another_worker(db_engine, committed_store):
    clock = FixedClock()
    handlers = {"system.noop": nothing}
    [job_id] = await enqueue(db_engine, committed_store, clock, 1, handlers)
    async with build_session_factory(db_engine)() as session:
        await SqlJobRepo(session).claim("test-dead", clock.now(), clock.now(), 1)
        await session.commit()
    worker = make_worker(db_engine, committed_store, clock, "test-a", handlers)
    assert await worker.run_once() == 0
    clock.advance(timedelta(seconds=601))
    assert await worker.run_once() == 1
    job = await load(db_engine, job_id)
    assert (job.status, job.attempts) == (JobStatus.DONE, 2)


async def test_health_probe_reports_latest_heartbeat_and_queue_depth(db_session: AsyncSession):
    store = Store(id=new_id(), name="Probe", slug="probe")
    await SqlStoreRepo(db_session).add(store)
    clock = FixedClock()
    await JobsService(SqlJobRepo(db_session), clock).enqueue("system.noop", {}, store.id)
    beat = WorkerHeartbeat("test-probe", clock.now(), 2, "v1")
    await SqlHeartbeatRepo(db_session).beat(beat)
    service = DevService(files=None, clock=clock, environment=FakeEnvironment())
    health = await service.health(SqlHealthProbe(db_session), "dev")
    assert (health.worker_status, health.worker_last_seen) == ("ok", clock.now())
    assert health.queue_depth == 1
    clock.advance(timedelta(minutes=5))
    assert (await service.health(SqlHealthProbe(db_session), "dev")).worker_status == "stale"
    rows = await db_session.scalars(select(WorkerHeartbeatRow.worker_id))
    assert "test-probe" in rows.all()


async def test_a_late_complete_from_the_old_owner_leaves_the_reclaimed_job_with_the_new_owner(
    db_engine, committed_store
):
    clock = FixedClock()
    [job_id] = await enqueue(db_engine, committed_store, clock, 1, {"system.noop": nothing})
    factory = build_session_factory(db_engine)
    async with factory() as session:
        await SqlJobRepo(session).claim("test-a", clock.now(), clock.now(), 1)
        await session.commit()
    clock.advance(timedelta(seconds=601))
    async with factory() as session:
        reclaimed = await SqlJobRepo(session).claim(
            "test-b", clock.now(), clock.now() - timedelta(seconds=600), 1
        )
        await session.commit()
    assert [j.id for j in reclaimed] == [job_id]
    async with factory() as session:
        await SqlJobRepo(session).complete(job_id, "test-a", clock.now())
        await session.commit()
    job = await load(db_engine, job_id)
    assert (job.status, job.locked_by, job.attempts) == (JobStatus.RUNNING, "test-b", 2)


async def test_a_stale_job_out_of_attempts_is_failed_with_lock_expired_in_postgres(
    db_engine, committed_store
):
    clock = FixedClock()
    calls = []

    async def record(payload, context):
        calls.append(context.job_id)

    handlers = {"system.noop": record}
    [job_id] = await enqueue(db_engine, committed_store, clock, 1, handlers)
    factory = build_session_factory(db_engine)
    async with factory() as session:
        await session.execute(
            update(JobRow)
            .where(JobRow.id == job_id)
            .values(status="running", attempts=5, locked_by="test-dead", locked_at=clock.now())
        )
        await session.commit()
    clock.advance(timedelta(seconds=601))
    worker = make_worker(db_engine, committed_store, clock, "test-a", handlers)
    assert await worker.run_once() == 0
    job = await load(db_engine, job_id)
    assert (job.status, job.attempts, job.last_error) == (JobStatus.FAILED, 5, "lock expired")
    assert job.locked_by is None
    assert calls == []


async def test_touch_refreshes_the_lock_only_for_the_owning_worker(db_engine, committed_store):
    clock = FixedClock()
    [job_id] = await enqueue(db_engine, committed_store, clock, 1, {"system.noop": nothing})
    factory = build_session_factory(db_engine)
    async with factory() as session:
        await SqlJobRepo(session).claim("test-a", clock.now(), clock.now(), 1)
        await session.commit()
    clock.advance(timedelta(seconds=601))
    async with factory() as session:
        await SqlJobRepo(session).touch(job_id, "test-other", clock.now())
        await SqlJobRepo(session).touch(job_id, "test-a", clock.now())
        await session.commit()
    assert (await load(db_engine, job_id)).locked_at == clock.now()
    async with factory() as session:
        stale_before = clock.now() - timedelta(seconds=600)
        assert await SqlJobRepo(session).claim("test-b", clock.now(), stale_before, 1) == []
        await session.commit()


async def test_heartbeat_prune_deletes_rows_older_than_the_cutoff(db_session: AsyncSession):
    clock = FixedClock()
    repo = SqlHeartbeatRepo(db_session)
    await repo.beat(WorkerHeartbeat("test-old", clock.now() - timedelta(days=2), 2, "v"))
    await repo.beat(WorkerHeartbeat("test-new", clock.now(), 2, "v"))
    await repo.prune(clock.now() - timedelta(days=1))
    rows = (await db_session.scalars(select(WorkerHeartbeatRow.worker_id))).all()
    assert "test-new" in rows
    assert "test-old" not in rows
