import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from aiogram import Bot
from sqlalchemy import func, select, text

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.accounts.service import new_telegram_customer
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.jobs.registry import VOICE_PROCESS
from app.core.messaging.fakes import FakeMessenger
from app.core.telegram.service import CallbackService, TelegramChatService
from app.core.voice.entities import VoiceStatus
from app.core.voice.intake import VoiceIntakeService
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import JobRow, StoreRow, UserRow, VoiceRequestRow
from app.infra.db.repos.accounts import SqlUserRepo
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramChatRepo, SqlTelegramUsers
from app.infra.voice import voice_intake_factory
from tests.bot.test_f301_bot_voice import ALI, voice_update

pytestmark = pytest.mark.usefixtures("voice_orders_on")

clock = FixedClock()
TABLES = (
    "voice_proposals",
    "voice_requests",
    "jobs",
    "audit_log",
    "config_values",
    "telegram_chats",
    "users",
)


@pytest.fixture
async def flow(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    store_id = new_id()
    async with unit_of_work() as session:
        session.add(StoreRow(id=store_id, name="Voice bot", slug=f"vb-{uuid.uuid4().hex[:8]}"))

    async def webapp_url() -> str:
        return ""

    @asynccontextmanager
    async def chat_scope() -> AsyncIterator[TelegramChatService]:
        async with unit_of_work() as session:
            yield TelegramChatService(
                SqlTelegramChatRepo(session),
                SqlTelegramUsers(session),
                CallbackService(SqlCallbackRepo(session), clock, store_id),
                clock,
                store_id,
                webapp_url,
            )

    @asynccontextmanager
    async def voice_scope() -> AsyncIterator[VoiceIntakeService]:
        async with unit_of_work() as session:
            yield voice_intake_factory(clock)(session, store_id)

    messenger = FakeMessenger()
    dispatcher = build_dispatcher(BotServices(chat_scope, messenger, voice=voice_scope))
    yield unit_of_work, store_id, dispatcher, messenger
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in TABLES:
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


async def count(unit_of_work, model, store_id, *where):
    async with unit_of_work() as session:
        return await session.scalar(
            select(func.count()).select_from(model).where(model.store_id == store_id, *where)
        )


async def test_voice_from_the_bot_commits_a_request_and_queues_processing_once(flow) -> None:
    unit_of_work, store_id, dispatcher, messenger = flow
    bot = Bot("123456:TEST")
    await dispatcher.feed_update(
        bot, voice_update("bot-u1", duration=8, size=20_000, message_id=301)
    )
    await dispatcher.feed_update(
        bot, voice_update("bot-u1", duration=8, size=20_000, message_id=301)
    )
    assert [sent.text for sent in messenger.sent()] == [CATALOGUES["uz"]["voice_ack"]] * 2
    async with unit_of_work() as session:
        rows = (
            await session.scalars(
                select(VoiceRequestRow).where(VoiceRequestRow.store_id == store_id)
            )
        ).all()
    assert len(rows) == 1
    assert rows[0].status == VoiceStatus.RECEIVED.value
    assert rows[0].telegram_file_id == "file-bot-u1"
    assert rows[0].telegram_chat_id == ALI
    assert await count(unit_of_work, JobRow, store_id, JobRow.kind == VOICE_PROCESS) == 1
    assert await count(unit_of_work, UserRow, store_id, UserRow.telegram_id == ALI) == 1


async def test_too_long_voice_from_the_bot_writes_nothing(flow) -> None:
    unit_of_work, store_id, dispatcher, messenger = flow
    await dispatcher.feed_update(Bot("123456:TEST"), voice_update("bot-long", duration=121))
    assert [sent.text for sent in messenger.sent()] == [
        CATALOGUES["uz"]["voice_too_long"].format(max="120")
    ]
    assert await count(unit_of_work, VoiceRequestRow, store_id) == 0
    assert await count(unit_of_work, JobRow, store_id) == 0
    assert await count(unit_of_work, UserRow, store_id) == 0


async def test_customer_created_between_lookup_and_insert_is_retried_in_a_fresh_scope(
    db_engine,
) -> None:
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    store_id = new_id()
    async with unit_of_work() as session:
        session.add(StoreRow(id=store_id, name="Voice race", slug=f"vr-{uuid.uuid4().hex[:8]}"))
    scopes = []

    async def webapp_url() -> str:
        return ""

    @asynccontextmanager
    async def chat_scope() -> AsyncIterator[TelegramChatService]:
        async with unit_of_work() as session:
            yield TelegramChatService(
                SqlTelegramChatRepo(session),
                SqlTelegramUsers(session),
                CallbackService(SqlCallbackRepo(session), clock, store_id),
                clock,
                store_id,
                webapp_url,
            )

    @asynccontextmanager
    async def voice_scope() -> AsyncIterator[VoiceIntakeService]:
        async with unit_of_work() as session:
            service = voice_intake_factory(clock)(session, store_id)
            scopes.append(service)
            if len(scopes) == 1:
                lookup = service.users.get_customer_by_telegram_id

                async def racing_lookup(store: str, telegram_id: int):
                    found = await lookup(store, telegram_id)
                    async with unit_of_work() as other:
                        await SqlUserRepo(other).add(
                            new_telegram_customer(store, telegram_id, "Ali", "uz", clock.now())
                        )
                    return found

                service.users.get_customer_by_telegram_id = racing_lookup
            yield service

    messenger = FakeMessenger()
    dispatcher = build_dispatcher(BotServices(chat_scope, messenger, voice=voice_scope))
    try:
        await dispatcher.feed_update(Bot("123456:TEST"), voice_update("race", message_id=302))
        assert len(scopes) == 2
        assert [sent.text for sent in messenger.sent()] == [CATALOGUES["uz"]["voice_ack"]]
        assert await count(unit_of_work, UserRow, store_id, UserRow.telegram_id == ALI) == 1
        assert await count(unit_of_work, VoiceRequestRow, store_id) == 1
        assert await count(unit_of_work, JobRow, store_id, JobRow.kind == VOICE_PROCESS) == 1
    finally:
        async with unit_of_work() as session:
            await session.execute(text("SET LOCAL session_replication_role = replica"))
            for table in TABLES:
                await session.execute(
                    text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id}
                )
            await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})
