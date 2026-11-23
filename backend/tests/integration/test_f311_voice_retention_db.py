import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_RETENTION
from app.core.messaging.fakes import FakeMessenger
from app.core.voice.retention import RETENTION_SCHEDULED_KEY
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import AuditLogRow, JobRow, StoreRow, UserRow, VoiceRequestRow
from app.infra.storage.local import LocalFileStorage
from app.infra.voice_retention import voice_retention_factory
from app.infra.worker import schedule_on_start, worker_handlers

NOW = datetime(2026, 11, 20, 6, 0, tzinfo=UTC)
TABLES = ("voice_requests", "jobs", "audit_log", "config_values", "users")


class FlakyStorage(LocalFileStorage):
    def __init__(self, root: str) -> None:
        super().__init__(root)
        self.broken: set[str] = set()

    async def delete(self, key: str) -> None:
        if key in self.broken:
            raise OSError("disk busy")
        await super().delete(key)


async def make_store(unit_of_work):
    store_id = new_id()
    user_id = new_id()
    async with unit_of_work() as session:
        session.add(StoreRow(id=store_id, name="Retention", slug=f"ret-{uuid.uuid4().hex[:8]}"))
        await session.flush()
        session.add(
            UserRow(
                id=user_id,
                store_id=store_id,
                username=f"ali-{store_id[:8]}",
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
    storage = FlakyStorage(str(tmp_path))
    yield unit_of_work, store_id, user_id, other_id, other_user, storage
    await drop_store(unit_of_work, store_id)
    await drop_store(unit_of_work, other_id)


counter = iter(range(1, 10_000_000))


async def add_request(
    unit_of_work,
    storage,
    store_id,
    user_id,
    age,
    *,
    status="proposed",
    channel="telegram",
    write=True,
):
    request_id = new_id()
    key = f"voice/{store_id}/{request_id}.ogg"
    if write:
        storage.write(key, b"OggS-note")
    created = NOW - age
    number = next(counter)
    async with unit_of_work() as session:
        session.add(
            VoiceRequestRow(
                id=request_id,
                store_id=store_id,
                user_id=user_id,
                channel=channel,
                telegram_chat_id=9311000 if channel == "telegram" else None,
                telegram_message_id=number if channel == "telegram" else None,
                telegram_file_id=f"f-{number}" if channel == "telegram" else None,
                telegram_file_unique_id=f"u-{number}" if channel == "telegram" else None,
                duration_seconds=5,
                audio_key=key,
                transcript="ikki kilo kartoshka",
                parsed={"lines": [{"phrase": "kartoshka", "qty": "2"}]},
                status=status,
                created_at=created,
                updated_at=created,
            )
        )
    return request_id, key


async def rows(unit_of_work, store_id):
    async with unit_of_work() as session:
        found = await session.scalars(
            select(VoiceRequestRow).where(VoiceRequestRow.store_id == store_id)
        )
        return {r.id: r for r in found}


async def purge_audits(unit_of_work, store_id):
    async with unit_of_work() as session:
        return [
            r.after
            for r in await session.scalars(
                select(AuditLogRow)
                .where(AuditLogRow.store_id == store_id, AuditLogRow.action == "voice.audio_purged")
                .order_by(AuditLogRow.created_at, AuditLogRow.id)
            )
        ]


async def run_retention(unit_of_work, store_id, storage, clock=None):
    retention = voice_retention_factory(clock or FixedClock(NOW), storage)(unit_of_work)
    return await retention.run(store_id)


async def run_handler(unit_of_work, store_id, storage, clock):
    handler = worker_handlers(clock, FakeMessenger(), storage)[VOICE_RETENTION]
    await handler({"scheduled": True}, JobContext(new_id(), store_id, 1, clock.now(), unit_of_work))


async def set_setting(unit_of_work, store_id, key, value):
    async with unit_of_work() as session:
        await settings_service_factory(FixedClock(NOW))(session).set(key, value, store_id)


async def scheduled_jobs(unit_of_work, store_id):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == VOICE_RETENTION)
            )
        )


async def test_daily_job_deletes_audio_older_than_retention_and_keeps_transcripts(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    old, old_key = await add_request(unit_of_work, storage, store_id, user_id, timedelta(days=31))
    waiting, waiting_key = await add_request(
        unit_of_work, storage, store_id, user_id, timedelta(days=40), status="needs_operator"
    )
    app, app_key = await add_request(
        unit_of_work, storage, store_id, user_id, timedelta(days=35), channel="app"
    )
    new, new_key = await add_request(unit_of_work, storage, store_id, user_id, timedelta(days=29))

    result = await run_retention(unit_of_work, store_id, storage)

    found = await rows(unit_of_work, store_id)
    assert (result.purged, result.failed) == (3, 0)
    for request_id, key in ((old, old_key), (waiting, waiting_key), (app, app_key)):
        assert found[request_id].audio_key is None
        assert found[request_id].audio_deleted_at == NOW
        assert found[request_id].transcript == "ikki kilo kartoshka"
        assert found[request_id].parsed == {"lines": [{"phrase": "kartoshka", "qty": "2"}]}
        assert not storage.path(key).exists()
    assert found[waiting].status == "needs_operator"
    assert found[new].audio_key == new_key
    assert found[new].audio_deleted_at is None
    assert storage.path(new_key).exists()
    [audit] = await purge_audits(unit_of_work, store_id)
    assert audit["count"] == 3
    assert audit["failed"] == 0
    assert audit["retention_days"] == 30


async def test_running_twice_is_safe_and_a_missing_file_is_fine(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    gone, _ = await add_request(
        unit_of_work, storage, store_id, user_id, timedelta(days=60), write=False
    )
    first = await run_retention(unit_of_work, store_id, storage)
    second = await run_retention(unit_of_work, store_id, storage)
    assert (first.purged, first.failed, second.purged) == (1, 0, 0)
    assert (await rows(unit_of_work, store_id))[gone].audio_deleted_at == NOW
    assert [a["count"] for a in await purge_audits(unit_of_work, store_id)] == [1, 0]


async def test_a_file_delete_error_keeps_the_key_and_the_next_run_retries(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    stuck, stuck_key = await add_request(
        unit_of_work, storage, store_id, user_id, timedelta(days=45)
    )
    fine, _ = await add_request(unit_of_work, storage, store_id, user_id, timedelta(days=44))
    storage.broken.add(stuck_key)

    first = await run_retention(unit_of_work, store_id, storage)
    found = await rows(unit_of_work, store_id)
    assert (first.purged, first.failed) == (1, 1)
    assert found[stuck].audio_key == stuck_key
    assert found[stuck].audio_deleted_at is None
    assert found[fine].audio_key is None

    storage.broken.clear()
    second = await run_retention(unit_of_work, store_id, storage)
    assert (second.purged, second.failed) == (1, 0)
    assert (await rows(unit_of_work, store_id))[stuck].audio_key is None
    assert [a["failed"] for a in await purge_audits(unit_of_work, store_id)] == [1, 0]


async def test_batches_over_200_requests_are_all_purged(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    for n in range(205):
        await add_request(
            unit_of_work, storage, store_id, user_id, timedelta(days=31, minutes=n % 3)
        )
    result = await run_retention(unit_of_work, store_id, storage)
    found = await rows(unit_of_work, store_id)
    assert result.purged == 205
    assert all(r.audio_key is None for r in found.values())


async def test_other_stores_are_untouched(env):
    unit_of_work, store_id, _, other_id, other_user, storage = env
    theirs, their_key = await add_request(
        unit_of_work, storage, other_id, other_user, timedelta(days=90)
    )
    await run_retention(unit_of_work, store_id, storage)
    assert (await rows(unit_of_work, other_id))[theirs].audio_key == their_key
    assert storage.path(their_key).exists()
    assert await purge_audits(unit_of_work, other_id) == []


async def test_retention_days_setting_change_applies_on_the_next_run(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    recent, _ = await add_request(unit_of_work, storage, store_id, user_id, timedelta(days=3))
    await run_retention(unit_of_work, store_id, storage)
    assert (await rows(unit_of_work, store_id))[recent].audio_key is not None
    await set_setting(unit_of_work, store_id, "voice.retention_days", 2)
    result = await run_retention(unit_of_work, store_id, storage)
    assert result.purged == 1
    assert (await rows(unit_of_work, store_id))[recent].audio_key is None


async def test_the_job_books_its_next_run_at_the_retention_time_before_purging(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    old, _ = await add_request(unit_of_work, storage, store_id, user_id, timedelta(days=31))
    clock = FixedClock(NOW)
    await run_handler(unit_of_work, store_id, storage, clock)
    [job] = await scheduled_jobs(unit_of_work, store_id)
    assert job.run_at == datetime(2026, 11, 20, 22, 0, tzinfo=UTC)
    assert job.dedupe_key == RETENTION_SCHEDULED_KEY
    assert job.status == "queued"
    assert (await rows(unit_of_work, store_id))[old].audio_key is None

    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE jobs SET status = 'running' WHERE id = :j"), {"j": job.id}
        )
    await set_setting(unit_of_work, store_id, "voice.retention_time", "04:30")
    clock.advance(timedelta(hours=16))
    await run_handler(unit_of_work, store_id, storage, clock)
    queued = [j for j in await scheduled_jobs(unit_of_work, store_id) if j.status == "queued"]
    assert [j.run_at for j in queued] == [datetime(2026, 11, 20, 23, 30, tzinfo=UTC)]


async def test_worker_start_queues_the_first_retention_run_once(env):
    unit_of_work, store_id, _, _, _, _ = env
    on_start = schedule_on_start(FixedClock(NOW))
    for _ in range(2):
        async with unit_of_work() as session:
            await on_start(session, store_id)
    [job] = await scheduled_jobs(unit_of_work, store_id)
    assert job.run_at == datetime(2026, 11, 20, 22, 0, tzinfo=UTC)


def test_retention_settings_are_registered_with_bounds_and_defaults():
    from app.core.settings.registry import REGISTRY

    days = REGISTRY["voice.retention_days"]
    at = REGISTRY["voice.retention_time"]
    assert (days.default, days.min, days.max) == (30, 1, 365)
    assert at.default == "03:00"
    assert "03:30" in at.options
    assert "03:15" not in at.options
    assert days.label
    assert days.description
    assert at.label
    assert at.description


async def test_purging_does_not_bump_updated_at(env):
    unit_of_work, store_id, user_id, _, _, storage = env
    old, _ = await add_request(unit_of_work, storage, store_id, user_id, timedelta(days=31))

    await run_retention(unit_of_work, store_id, storage)

    found = (await rows(unit_of_work, store_id))[old]
    assert found.audio_deleted_at == NOW
    assert found.updated_at == NOW - timedelta(days=31)


async def test_a_failed_delete_logs_the_request_id_and_error_type(env, caplog):
    unit_of_work, store_id, user_id, _, _, storage = env
    broken, key = await add_request(unit_of_work, storage, store_id, user_id, timedelta(days=40))
    storage.broken.add(key)

    with caplog.at_level("WARNING", logger="app.core.voice.retention"):
        await run_retention(unit_of_work, store_id, storage)

    [record] = [r for r in caplog.records if r.name == "app.core.voice.retention"]
    assert broken in record.getMessage()
    assert "OSError" in record.getMessage()


@pytest.mark.parametrize(("channel", "notices"), [("telegram", 1), ("app", 0)])
async def test_a_purged_received_request_goes_to_the_operator_without_download(
    env, channel, notices
):
    unit_of_work, store_id, user_id, _, _, storage = env
    request_id, key = await add_request(
        unit_of_work,
        storage,
        store_id,
        user_id,
        timedelta(days=40),
        status="received",
        channel=channel,
    )
    await run_retention(unit_of_work, store_id, storage)
    messenger = FakeMessenger()
    purged = (await rows(unit_of_work, store_id))[request_id]
    if purged.telegram_file_id:
        messenger.files[purged.telegram_file_id] = b"OggS-again"
    clock = FixedClock(NOW)
    handler = worker_handlers(clock, messenger, storage)["voice.process"]

    await handler(
        {"request_id": request_id}, JobContext(new_id(), store_id, 1, clock.now(), unit_of_work)
    )

    found = (await rows(unit_of_work, store_id))[request_id]
    assert messenger.downloads == []
    assert not storage.path(key).exists()
    assert found.audio_key is None
    assert found.status == "needs_operator"
    assert found.error == "voice.audio_missing"
    assert len(messenger.outbox) == notices
