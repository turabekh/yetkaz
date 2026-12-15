import pytest
from aiogram import Bot
from sqlalchemy import text

from app.bot.texts import CATALOGUES
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.storage.memory import MemoryFileStorage
from app.core.voice.app_intake import AppUpload
from app.core.voice.entities import TelegramSender, VoiceMessage
from app.core.voice.errors import VoiceAppOff, VoiceOrdersOff
from app.infra.accounts import flags_service_factory
from app.infra.db.models import AuditLogRow, JobRow, UserRow, VoiceRequestRow
from app.infra.voice import voice_intake_factory
from app.infra.voice_proposals import app_voice_factory
from tests.bot.test_f301_bot_voice import voice_update
from tests.integration.test_f301_voice_bot_db import count, flow

__all__ = ["flow"]

clock = FixedClock()
ALI = TelegramSender(9301077, "Ali Valiyev", "uz")
WEBM = AppUpload(b"\x1a\x45\xdf\xa3webm-bytes", "audio/webm", 2400)


async def set_voice_orders(unit_of_work, store_id, enabled):
    async with unit_of_work() as session:
        await flags_service_factory(clock)(session).set("voice.orders", enabled, store_id)


@pytest.fixture
async def flagged(flow):
    unit_of_work, store_id, *_ = flow
    yield flow
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM feature_flags WHERE store_id = :s"), {"s": store_id}
        )


async def written(unit_of_work, store_id):
    return [
        await count(unit_of_work, model, store_id)
        for model in (VoiceRequestRow, JobRow, UserRow, AuditLogRow)
    ]


async def test_voice_orders_are_off_until_the_flag_is_switched_on(flagged) -> None:
    unit_of_work, store_id, _, _ = flagged
    async with unit_of_work() as session:
        flags = flags_service_factory(clock)(session)
        assert await flags.is_on("voice.orders", store_id) is False


async def test_bot_voice_while_the_flag_is_off_is_refused_and_writes_nothing(flagged) -> None:
    unit_of_work, store_id, _, _ = flagged
    message = VoiceMessage(ALI.telegram_id, 11, "file-u1", "u1", 12, "audio/ogg", 40_000)
    with pytest.raises(VoiceOrdersOff):
        async with unit_of_work() as session:
            await voice_intake_factory(clock)(session, store_id).receive(ALI, message)
    assert await written(unit_of_work, store_id) == [0, 0, 0, 0]


async def test_bot_voice_while_the_flag_is_off_gets_the_note_through_the_dispatcher(
    flagged,
) -> None:
    unit_of_work, store_id, dispatcher, messenger = flagged
    await dispatcher.feed_update(Bot("123456:TEST"), voice_update("off-u1", message_id=401))
    assert [sent.text for sent in messenger.sent()] == [CATALOGUES["uz"]["voice_orders_off"]]
    assert len(messenger.outbox) == 1
    assert await written(unit_of_work, store_id) == [0, 0, 0, 0]


async def test_bot_voice_follows_the_flag_when_it_is_switched_on_and_off_again(flagged) -> None:
    unit_of_work, store_id, dispatcher, messenger = flagged
    bot = Bot("123456:TEST")
    await set_voice_orders(unit_of_work, store_id, True)
    await dispatcher.feed_update(bot, voice_update("on-u1", message_id=402))
    assert await count(unit_of_work, VoiceRequestRow, store_id) == 1
    assert await count(unit_of_work, JobRow, store_id) == 1
    await set_voice_orders(unit_of_work, store_id, False)
    await dispatcher.feed_update(bot, voice_update("on-u2", message_id=403))
    assert [sent.text for sent in messenger.sent()] == [
        CATALOGUES["uz"]["voice_ack"],
        CATALOGUES["uz"]["voice_orders_off"],
    ]
    assert await count(unit_of_work, VoiceRequestRow, store_id) == 1
    assert await count(unit_of_work, JobRow, store_id) == 1


async def test_app_upload_while_the_flag_is_off_is_refused_and_stores_nothing(flagged) -> None:
    unit_of_work, store_id, _, _ = flagged
    storage = MemoryFileStorage()
    with pytest.raises(VoiceAppOff):
        async with unit_of_work() as session:
            await app_voice_factory(clock, storage)(session).submit(store_id, new_id(), WEBM)
    assert storage.files == {}
    assert await written(unit_of_work, store_id) == [0, 0, 0, 0]


async def test_app_upload_is_stored_once_the_flag_is_on(flagged) -> None:
    unit_of_work, store_id, dispatcher, _ = flagged
    await set_voice_orders(unit_of_work, store_id, True)
    await dispatcher.feed_update(Bot("123456:TEST"), voice_update("app-u1", message_id=404))
    async with unit_of_work() as session:
        user_id = (
            await session.execute(text("SELECT id FROM users WHERE store_id = :s"), {"s": store_id})
        ).scalar_one()
    storage = MemoryFileStorage()
    async with unit_of_work() as session:
        created = await app_voice_factory(clock, storage)(session).submit(store_id, user_id, WEBM)
    assert list(storage.files) == [created.audio_key]
    assert await count(unit_of_work, VoiceRequestRow, store_id) == 2
