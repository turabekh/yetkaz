import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_PROCESS
from app.core.messaging.fakes import FakeMessenger
from app.core.messaging.ports import FileUnavailable
from app.core.storage.memory import MemoryFileStorage
from app.core.voice.entities import TelegramSender, VoiceMessage, VoiceStatus
from app.core.voice.errors import VoiceTooLarge, VoiceTooLong, VoiceTooMany
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import AuditLogRow, JobRow, StoreRow, UserRow, VoiceRequestRow
from app.infra.db.repos.voice import SqlVoiceRequestRepo
from app.infra.voice import voice_intake_factory
from app.infra.worker import worker_handlers

pytestmark = pytest.mark.usefixtures("voice_orders_on")

clock = FixedClock()
ALI = TelegramSender(9301001, "Ali Valiyev", "uz")
TABLES = ("voice_proposals", "voice_requests", "jobs", "audit_log", "config_values", "users")


@pytest.fixture
async def store(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    store_id = new_id()
    async with unit_of_work() as session:
        session.add(StoreRow(id=store_id, name="Voice test", slug=f"voice-{uuid.uuid4().hex[:8]}"))
    yield unit_of_work, store_id
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in TABLES:
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


def voice(unique="u1", duration=12, size=40_000, message_id=11):
    return VoiceMessage(
        ALI.telegram_id, message_id, f"file-{unique}", unique, duration, "audio/ogg", size
    )


async def receive(unit_of_work, store_id, message, sender=ALI):
    async with unit_of_work() as session:
        return await voice_intake_factory(clock)(session, store_id).receive(sender, message)


async def count(unit_of_work, model, store_id, *where):
    async with unit_of_work() as session:
        return await session.scalar(
            select(func.count()).select_from(model).where(model.store_id == store_id, *where)
        )


async def run_job(unit_of_work, store_id, messenger, storage, attempt=1):
    async with unit_of_work() as session:
        job = await session.scalar(
            select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == VOICE_PROCESS)
        )
    handler = worker_handlers(clock, messenger, storage)[VOICE_PROCESS]
    await handler(job.payload, JobContext(job.id, store_id, attempt, clock.now(), unit_of_work))


async def add_row(unit_of_work, row):
    async with unit_of_work() as session:
        session.add(row)


async def request_row(unit_of_work, request_id):
    async with unit_of_work() as session:
        return await session.get(VoiceRequestRow, request_id)


async def test_first_voice_creates_the_customer_a_received_request_and_a_queued_job(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id, voice())
    assert result.created
    assert result.locale == "uz"
    assert result.request.status is VoiceStatus.RECEIVED
    async with unit_of_work() as session:
        user = await session.get(UserRow, result.request.user_id)
        assert user.telegram_id == ALI.telegram_id
        assert "customer" in user.roles
        job = await session.scalar(select(JobRow).where(JobRow.store_id == store_id))
        assert job.kind == VOICE_PROCESS
        assert job.payload == {"request_id": result.request.id}
        assert job.dedupe_key == f"voice.process:{result.request.id}"
    assert (
        await count(unit_of_work, AuditLogRow, store_id, AuditLogRow.action == "voice.received")
        == 1
    )


async def test_redelivered_voice_returns_the_same_request_without_a_second_job(store):
    unit_of_work, store_id = store
    first = await receive(unit_of_work, store_id, voice())
    again = await receive(unit_of_work, store_id, voice())
    assert again.request.id == first.request.id
    assert not again.created
    assert await count(unit_of_work, VoiceRequestRow, store_id) == 1
    assert await count(unit_of_work, JobRow, store_id) == 1
    assert await count(unit_of_work, UserRow, store_id) == 1


async def test_voice_over_the_length_limit_is_refused_and_nothing_is_written(store):
    unit_of_work, store_id = store
    with pytest.raises(VoiceTooLong) as refused:
        await receive(unit_of_work, store_id, voice(duration=121))
    assert refused.value.fields == {"max_seconds": "120"}
    for model in (VoiceRequestRow, JobRow, UserRow):
        assert await count(unit_of_work, model, store_id) == 0


async def test_voice_over_the_size_limit_is_refused_and_nothing_is_written(store):
    unit_of_work, store_id = store
    with pytest.raises(VoiceTooLarge):
        await receive(unit_of_work, store_id, voice(size=5 * 1024 * 1024 + 1))
    for model in (VoiceRequestRow, JobRow, UserRow):
        assert await count(unit_of_work, model, store_id) == 0


async def test_voice_at_the_length_limit_is_accepted(store):
    unit_of_work, store_id = store
    assert (await receive(unit_of_work, store_id, voice(duration=120))).created


async def test_same_file_unique_id_from_another_message_creates_a_new_request(store):
    unit_of_work, store_id = store
    first = await receive(unit_of_work, store_id, voice())
    forwarded = await receive(unit_of_work, store_id, voice(message_id=12))
    other_chat = VoiceMessage(9301999, 11, "file-u1", "u1", 12, "audio/ogg", 40_000)
    elsewhere = await receive(
        unit_of_work, store_id, other_chat, TelegramSender(9301999, "Zara", "ru")
    )
    assert forwarded.created
    assert elsewhere.created
    assert len({first.request.id, forwarded.request.id, elsewhere.request.id}) == 3
    assert await count(unit_of_work, VoiceRequestRow, store_id) == 3
    assert await count(unit_of_work, JobRow, store_id) == 3


async def test_unique_chat_message_is_enforced_by_the_database(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id, voice())
    duplicate = VoiceRequestRow(
        id=new_id(),
        store_id=store_id,
        user_id=result.request.user_id,
        telegram_chat_id=ALI.telegram_id,
        telegram_message_id=11,
        telegram_file_id="other",
        telegram_file_unique_id="other",
        duration_seconds=3,
        status="received",
    )
    with pytest.raises(IntegrityError):
        await add_row(unit_of_work, duplicate)
    async with unit_of_work() as session:
        assert not await SqlVoiceRequestRepo(session).add_once(
            await SqlVoiceRequestRepo(session).get(store_id, result.request.id)
        )


async def test_job_downloads_and_stores_the_audio_through_the_storage_port(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id, voice())
    messenger, storage = FakeMessenger(), MemoryFileStorage()
    messenger.files["file-u1"] = b"OggS-audio"
    await run_job(unit_of_work, store_id, messenger, storage)
    key = f"voice/{store_id}/{result.request.id}.ogg"
    assert storage.files[key] == (b"OggS-audio", "audio/ogg")
    row = await request_row(unit_of_work, result.request.id)
    assert row.audio_key == key
    assert row.status == "needs_operator"
    assert row.error == "stt_unavailable"
    assert row.size_bytes == 10
    await run_job(unit_of_work, store_id, messenger, storage)
    assert messenger.downloads == ["file-u1"]


async def test_failed_download_raises_for_retry_and_a_later_attempt_stores_it(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id, voice())
    messenger, storage = FakeMessenger(), MemoryFileStorage()
    messenger.files["file-u1"] = b"OggS"
    messenger.download_errors.append(FileUnavailable("boom"))
    with pytest.raises(FileUnavailable):
        await run_job(unit_of_work, store_id, messenger, storage, attempt=1)
    row = await request_row(unit_of_work, result.request.id)
    assert row.status == "received"
    assert row.audio_key is None
    await run_job(unit_of_work, store_id, messenger, storage, attempt=2)
    assert (await request_row(unit_of_work, result.request.id)).audio_key is not None
    assert [m.chat_id for m in messenger.sent()] == [ALI.telegram_id]


async def test_last_attempt_download_failure_sends_the_request_to_the_operator(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id, voice())
    messenger, storage = FakeMessenger(), MemoryFileStorage()
    messenger.download_errors.append(FileUnavailable("boom"))
    await run_job(unit_of_work, store_id, messenger, storage, attempt=5)
    row = await request_row(unit_of_work, result.request.id)
    assert row.status == "needs_operator"
    assert row.error == "voice.download_failed"
    assert storage.files == {}
    [message] = messenger.sent()
    assert message.chat_id == ALI.telegram_id
    assert "Operator" in message.text
    assert (
        await count(
            unit_of_work, AuditLogRow, store_id, AuditLogRow.action == "voice.needs_operator"
        )
        == 1
    )


async def test_oversized_download_goes_to_the_operator_without_retrying(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id, voice(size=None))
    messenger, storage = FakeMessenger(), MemoryFileStorage()
    messenger.files["file-u1"] = b"x" * (5 * 1024 * 1024 + 1)
    await run_job(unit_of_work, store_id, messenger, storage, attempt=1)
    row = await request_row(unit_of_work, result.request.id)
    assert row.status == "needs_operator"
    assert row.error == "voice.too_large"
    assert storage.files == {}


async def test_worker_runs_the_queued_voice_job_end_to_end(store, db_engine):
    from app.core.jobs.service import Worker
    from app.infra.db.repos.jobs import SqlHeartbeatRepo, SqlJobRepo

    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id, voice())
    async with unit_of_work() as session:
        job = await session.scalar(select(JobRow).where(JobRow.store_id == store_id))
        job.run_at = clock.now() - timedelta(days=3650)
        job.created_at = job.run_at
    messenger, storage = FakeMessenger(), MemoryFileStorage()
    messenger.files["file-u1"] = b"OggS"

    async def resolve(session):
        return store_id

    worker = Worker(
        worker_id="f301-test",
        version="test",
        clock=clock,
        unit_of_work=unit_of_work,
        jobs=SqlJobRepo,
        heartbeats=SqlHeartbeatRepo,
        settings=settings_service_factory(clock),
        resolve_store=resolve,
        handlers=worker_handlers(clock, messenger, storage),
    )
    await worker.run_once()
    async with unit_of_work() as session:
        await session.execute(text("DELETE FROM worker_heartbeats WHERE worker_id = 'f301-test'"))
    assert (await request_row(unit_of_work, result.request.id)).audio_key is not None
    async with unit_of_work() as session:
        assert (await session.get(JobRow, job.id)).status == "done"


async def test_chat_locale_is_used_for_a_new_customer_over_the_telegram_language(store):
    unit_of_work, store_id = store
    async with unit_of_work() as session:
        result = await voice_intake_factory(clock)(session, store_id).receive(
            ALI, voice(), chat_locale="ru"
        )
    assert result.locale == "ru"
    async with unit_of_work() as session:
        assert (await session.get(UserRow, result.request.user_id)).locale == "ru"


async def test_sender_language_ru_variants_map_to_russian(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id, voice(), TelegramSender(9301001, "Ali", "ru-RU"))
    assert result.locale == "ru"


async def test_voice_over_the_hourly_limit_is_refused_and_nothing_is_written(store):
    unit_of_work, store_id = store
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set("voice.max_per_hour", 2, store_id)
    await receive(unit_of_work, store_id, voice(message_id=1))
    await receive(unit_of_work, store_id, voice(message_id=2))
    with pytest.raises(VoiceTooMany) as refused:
        await receive(unit_of_work, store_id, voice(message_id=3))
    assert refused.value.fields == {"max_per_hour": "2"}
    assert await count(unit_of_work, VoiceRequestRow, store_id) == 2
    assert await count(unit_of_work, JobRow, store_id) == 2


async def test_last_attempt_store_failure_goes_to_the_operator_and_send_errors_are_ignored(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id, voice())
    messenger, storage = FakeMessenger(), MemoryFileStorage()
    messenger.files["file-u1"] = b"OggS"

    async def broken_put(key, data, content_type):
        raise OSError("disk full")

    async def broken_send(*args, **kwargs):
        raise RuntimeError("network down")

    storage.put = broken_put
    messenger.send = broken_send
    with pytest.raises(OSError, match="disk full"):
        await run_job(unit_of_work, store_id, messenger, storage, attempt=1)
    assert (await request_row(unit_of_work, result.request.id)).status == "received"
    await run_job(unit_of_work, store_id, messenger, storage, attempt=5)
    row = await request_row(unit_of_work, result.request.id)
    assert row.status == "needs_operator"
    assert row.error == "voice.store_failed"
    assert row.audio_key is None
