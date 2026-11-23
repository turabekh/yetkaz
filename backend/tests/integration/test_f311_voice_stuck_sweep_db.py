import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_OPERATOR_ALERT, VOICE_PROCESS, VOICE_STUCK_SWEEP
from app.core.messaging.fakes import FakeMessenger
from app.core.voice.stuck import STUCK_SCHEDULED_KEY
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import JobRow, StoreRow, UserRow, VoiceRequestRow
from app.infra.storage.local import LocalFileStorage
from app.infra.voice_stuck import stuck_sweep_factory
from app.infra.worker import worker_handlers

NOW = datetime(2026, 11, 20, 6, 0, tzinfo=UTC)
TABLES = ("voice_requests", "jobs", "audit_log", "config_values", "users")
CHAT = 9312000


async def make_store(unit_of_work):
    store_id = new_id()
    user_id = new_id()
    async with unit_of_work() as session:
        session.add(StoreRow(id=store_id, name="Stuck", slug=f"stuck-{uuid.uuid4().hex[:8]}"))
        await session.flush()
        session.add(
            UserRow(
                id=user_id,
                store_id=store_id,
                username=f"zara-{store_id[:8]}",
                password_hash="x",
                roles=["customer"],
                locale="uz",
                telegram_id=int(uuid.uuid4().int % 10**12),
            )
        )
    return store_id, user_id


async def drop_store(unit_of_work, store_id):
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in TABLES:
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


@pytest.fixture
async def env(db_engine, tmp_path):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    store_id, user_id = await make_store(unit_of_work)
    other_id, other_user = await make_store(unit_of_work)
    yield unit_of_work, store_id, user_id, other_id, other_user, LocalFileStorage(str(tmp_path))
    await drop_store(unit_of_work, store_id)
    await drop_store(unit_of_work, other_id)


counter = iter(range(1, 10_000_000))


async def add_request(
    unit_of_work, store_id, user_id, age, *, status="received", channel="telegram"
):
    request_id = new_id()
    at = NOW - age
    number = next(counter)
    telegram = channel == "telegram"
    async with unit_of_work() as session:
        session.add(
            VoiceRequestRow(
                id=request_id,
                store_id=store_id,
                user_id=user_id,
                channel=channel,
                telegram_chat_id=CHAT if telegram else None,
                telegram_message_id=number if telegram else None,
                telegram_file_id=f"f-{number}" if telegram else None,
                telegram_file_unique_id=f"u-{number}" if telegram else None,
                duration_seconds=5,
                audio_key=f"voice/{store_id}/{request_id}.ogg",
                status=status,
                created_at=at,
                updated_at=at,
            )
        )
    return request_id


async def add_process_job(unit_of_work, store_id, request_id, status):
    async with unit_of_work() as session:
        session.add(
            JobRow(
                id=new_id(),
                store_id=store_id,
                kind=VOICE_PROCESS,
                payload={"request_id": request_id},
                status=status,
                attempts=0,
                run_at=NOW,
            )
        )


async def requests(unit_of_work, store_id):
    async with unit_of_work() as session:
        found = await session.scalars(
            select(VoiceRequestRow).where(VoiceRequestRow.store_id == store_id)
        )
        return {r.id: r for r in found}


async def jobs(unit_of_work, store_id, kind):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == kind)
            )
        )


async def sweep(unit_of_work, store_id, storage, messenger, at=NOW):
    return await stuck_sweep_factory(FixedClock(at), messenger, storage)(unit_of_work).run(store_id)


async def finish_process_jobs(unit_of_work, store_id):
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE jobs SET status = 'failed' WHERE store_id = :s AND kind = :k"),
            {"s": store_id, "k": VOICE_PROCESS},
        )


async def test_stuck_request_is_requeued_once_then_handed_to_operator(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    stuck = await add_request(unit_of_work, store_id, user_id, timedelta(minutes=11))
    parsed = await add_request(
        unit_of_work, store_id, user_id, timedelta(minutes=30), status="transcribed"
    )
    messenger = FakeMessenger()

    first = await sweep(unit_of_work, store_id, storage, messenger)

    assert sorted(first.requeued) == sorted([stuck, parsed])
    assert first.handed_over == []
    queued = await jobs(unit_of_work, store_id, VOICE_PROCESS)
    assert sorted(j.payload["request_id"] for j in queued) == sorted([stuck, parsed])
    assert {j.status for j in queued} == {"queued"}
    found = await requests(unit_of_work, store_id)
    assert found[stuck].sweep_requeued_at == NOW
    assert found[stuck].status == "received"
    assert messenger.outbox == []

    again = await sweep(unit_of_work, store_id, storage, messenger)
    assert (again.requeued, again.handed_over) == ([], [])

    await finish_process_jobs(unit_of_work, store_id)
    later = NOW + timedelta(minutes=10)
    third = await sweep(unit_of_work, store_id, storage, messenger, later)

    assert third.requeued == []
    assert sorted(third.handed_over) == sorted([stuck, parsed])
    found = await requests(unit_of_work, store_id)
    assert {found[stuck].status, found[parsed].status} == {"needs_operator"}
    assert found[stuck].error == "stuck"
    alerts = await jobs(unit_of_work, store_id, VOICE_OPERATOR_ALERT)
    assert sorted(j.payload["request_id"] for j in alerts) == sorted([stuck, parsed])
    assert len(messenger.outbox) == 2
    assert {m.chat_id for m in messenger.outbox} == {CHAT}
    assert all(m.text for m in messenger.outbox)


async def test_fresh_requests_and_finished_states_are_untouched(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    fresh = await add_request(unit_of_work, store_id, user_id, timedelta(minutes=9))
    proposed = await add_request(
        unit_of_work, store_id, user_id, timedelta(hours=2), status="proposed"
    )

    result = await sweep(unit_of_work, store_id, storage, FakeMessenger())

    assert (result.requeued, result.handed_over) == ([], [])
    found = await requests(unit_of_work, store_id)
    assert found[fresh].sweep_requeued_at is None
    assert found[proposed].status == "proposed"
    assert await jobs(unit_of_work, store_id, VOICE_PROCESS) == []


@pytest.mark.parametrize("job_status", ["queued", "running"])
async def test_request_with_a_pending_process_job_is_untouched(env, job_status):
    unit_of_work, store_id, user_id, _, _, storage = env
    waiting = await add_request(unit_of_work, store_id, user_id, timedelta(minutes=40))
    await add_process_job(unit_of_work, store_id, waiting, job_status)

    result = await sweep(unit_of_work, store_id, storage, FakeMessenger())

    assert (result.requeued, result.handed_over) == ([], [])
    assert (await requests(unit_of_work, store_id))[waiting].sweep_requeued_at is None


async def test_other_store_requests_are_untouched(env):
    unit_of_work, store_id, _, other_id, other_user, storage = env
    foreign = await add_request(unit_of_work, other_id, other_user, timedelta(minutes=40))

    result = await sweep(unit_of_work, store_id, storage, FakeMessenger())

    assert (result.requeued, result.handed_over) == ([], [])
    assert (await requests(unit_of_work, other_id))[foreign].sweep_requeued_at is None
    assert await jobs(unit_of_work, other_id, VOICE_PROCESS) == []


async def test_app_channel_request_is_handed_over_without_telegram(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    app = await add_request(unit_of_work, store_id, user_id, timedelta(minutes=40), channel="app")
    messenger = FakeMessenger()
    await sweep(unit_of_work, store_id, storage, messenger)
    await finish_process_jobs(unit_of_work, store_id)

    result = await sweep(unit_of_work, store_id, storage, messenger, NOW + timedelta(minutes=10))

    assert result.handed_over == [app]
    assert (await requests(unit_of_work, store_id))[app].status == "needs_operator"
    assert len(await jobs(unit_of_work, store_id, VOICE_OPERATOR_ALERT)) == 1
    assert messenger.outbox == []


async def test_handler_reschedules_itself_once_and_sweeps(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    stuck = await add_request(unit_of_work, store_id, user_id, timedelta(minutes=20))
    clock = FixedClock(NOW)
    handler = worker_handlers(clock, FakeMessenger(), storage)[VOICE_STUCK_SWEEP]

    for _ in range(2):
        await handler(
            {"scheduled": True}, JobContext(new_id(), store_id, 1, clock.now(), unit_of_work)
        )

    [scheduled] = await jobs(unit_of_work, store_id, VOICE_STUCK_SWEEP)
    assert scheduled.status == "queued"
    assert scheduled.dedupe_key == STUCK_SCHEDULED_KEY
    assert scheduled.run_at == NOW + timedelta(minutes=10)
    assert (await requests(unit_of_work, store_id))[stuck].sweep_requeued_at == NOW


async def test_stuck_requests_older_than_a_day_are_handed_over_silently(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    ancient = await add_request(unit_of_work, store_id, user_id, timedelta(hours=25))
    recent = await add_request(unit_of_work, store_id, user_id, timedelta(hours=23))
    messenger = FakeMessenger()

    result = await sweep(unit_of_work, store_id, storage, messenger)

    assert result.handed_over == [ancient]
    assert result.requeued == [recent]
    found = await requests(unit_of_work, store_id)
    assert found[ancient].status == "needs_operator"
    assert found[ancient].error == "stuck"
    assert found[ancient].sweep_requeued_at is None
    assert [j.payload["request_id"] for j in await jobs(unit_of_work, store_id, VOICE_PROCESS)] == [
        recent
    ]
    assert messenger.outbox == []
