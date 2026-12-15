import json

import pytest
from sqlalchemy import func, select

from app.api.voice.router import request_out
from app.core.messaging.fakes import FakeMessenger
from app.core.storage.memory import MemoryFileStorage
from app.core.voice.app_intake import AppUpload
from app.core.voice.errors import VoiceAppOff, VoiceBadFormat, VoiceTooLong, VoiceTooShort
from app.core.voice.fakes import FakeSpeechToText
from app.infra.db.models import JobRow, OrderRow
from app.infra.voice_proposals import app_voice_factory
from tests.integration.test_f302_voice_pipeline_db import (
    clock,
    receive,
    request_row,
    run_job,
    set_setting,
    store,
)
from tests.integration.test_f304_matching_db import shop as f304_shop

pytestmark = pytest.mark.usefixtures("voice_orders_on")

__all__ = ["f304_shop", "store"]


async def customer_id(unit_of_work, store_id):
    result = await receive(unit_of_work, store_id)
    return result.request.user_id


async def submit(unit_of_work, store_id, user_id, storage, upload):
    async with unit_of_work() as session:
        return await app_voice_factory(clock, storage)(session).submit(store_id, user_id, upload)


async def test_app_upload_is_stored_queued_and_reused_for_the_same_idempotency_key(store):
    unit_of_work, store_id = store
    user_id = await customer_id(unit_of_work, store_id)
    storage = MemoryFileStorage()
    upload = AppUpload(b"\x1a\x45\xdf\xa3webm-bytes", "audio/webm;codecs=opus", 2400, "key-1")
    first = await submit(unit_of_work, store_id, user_id, storage, upload)
    again = await submit(unit_of_work, store_id, user_id, storage, upload)
    assert again.id == first.id
    row = await request_row(unit_of_work, first.id)
    assert (row.channel, row.mime_type, row.duration_seconds) == ("app", "audio/webm", 3)
    assert row.telegram_chat_id is None
    assert row.audio_key == f"voice/{store_id}/{first.id}.webm"
    assert (await storage.get(row.audio_key))[0] == b"\x1a\x45\xdf\xa3webm-bytes"


@pytest.mark.parametrize(
    ("upload", "error"),
    [
        (AppUpload(b"x", "video/mp4", 2000), VoiceBadFormat),
        (AppUpload(b"x", "audio/ogg", 300), VoiceTooShort),
        (AppUpload(b"", "audio/ogg", 2000), VoiceTooShort),
        (AppUpload(b"x", "audio/mpeg", 10_000_000), VoiceTooLong),
    ],
)
async def test_invalid_app_uploads_are_refused(store, upload, error):
    unit_of_work, store_id = store
    user_id = await customer_id(unit_of_work, store_id)
    with pytest.raises(error):
        await submit(unit_of_work, store_id, user_id, MemoryFileStorage(), upload)


async def test_app_voice_can_be_switched_off(store):
    unit_of_work, store_id = store
    user_id = await customer_id(unit_of_work, store_id)
    await set_setting(unit_of_work, store_id, "voice.app_enabled", False)
    with pytest.raises(VoiceAppOff):
        await submit(
            unit_of_work, store_id, user_id, MemoryFileStorage(), AppUpload(b"x", "audio/ogg", 900)
        )


async def test_app_request_reaches_the_operator_without_telegram_messages_or_orders(store):
    unit_of_work, store_id = store
    user_id = await customer_id(unit_of_work, store_id)
    async with unit_of_work() as session:
        await session.execute(JobRow.__table__.delete().where(JobRow.store_id == store_id))
    storage, messenger, stt = MemoryFileStorage(), FakeMessenger(), FakeSpeechToText()
    stt.next_text("salom qalaysiz")
    created = await submit(
        unit_of_work,
        store_id,
        user_id,
        storage,
        AppUpload(b"\x00\x00\x00\x18ftypmp4", "audio/mp4", 1500),
    )
    await set_setting(unit_of_work, store_id, "voice.stt_provider", "fake")
    await run_job(unit_of_work, store_id, messenger, storage, stt)
    row = await request_row(unit_of_work, created.id)
    assert row.status == "needs_operator"
    assert [call.mime for call in stt.calls] == ["audio/mp4"]
    assert messenger.sent() == []
    async with unit_of_work() as session:
        orders = await session.scalar(
            select(func.count()).select_from(OrderRow).where(OrderRow.store_id == store_id)
        )
    assert orders == 0


async def test_app_request_reaches_proposed_through_the_worker_and_shows_no_scores(f304_shop):
    unit_of_work, store_id, ids, people = f304_shop
    storage, messenger, stt = MemoryFileStorage(), FakeMessenger(), FakeSpeechToText()
    created = await submit(
        unit_of_work,
        store_id,
        people["zara"],
        storage,
        AppUpload(b"\x1a\x45\xdf\xa3webm", "audio/webm;codecs=opus", 2000),
    )
    stt.next_text("ikki lepyoshka", "uz", 0.9)
    await run_job(unit_of_work, store_id, messenger, storage, stt)
    row = await request_row(unit_of_work, created.id)
    assert row.status == "proposed"
    assert [call.mime for call in stt.calls] == ["audio/webm"]
    assert messenger.sent() == []
    async with unit_of_work() as session:
        found = await app_voice_factory(clock, storage)(session).show(
            store_id, people["zara"], created.id, "uz"
        )
    body = request_out(found).model_dump(mode="json")
    assert body["status"] == "proposed"
    assert body["reason"] is None
    [line] = body["proposal"]["lines"]
    assert (line["status"], line["product_id"], line["qty"]) == ("sure", ids["non"], "2.000")
    assert line["line_total"] == 20000
    assert body["proposal"]["can_add"] is True
    assert "score" not in json.dumps(body)
    assert "confidence" not in json.dumps(body)
    async with unit_of_work() as session:
        orders = await session.scalar(
            select(func.count()).select_from(OrderRow).where(OrderRow.store_id == store_id)
        )
    assert orders == 12
