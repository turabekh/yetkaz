import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from aiogram import Bot
from aiogram.types import Sticker, Update
from sqlalchemy import func, select, text

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.accounts.address_drafts import AddressDraftService
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_OPERATOR_REPLY, VOICE_PROCESS, VOICE_PROPOSAL_SEND
from app.core.messaging.fakes import EditedMessage, FakeMessenger
from app.core.storage.memory import MemoryFileStorage
from app.core.telegram.service import CallbackService, TelegramChatService
from app.core.voice.entities import VoiceStatus
from app.core.voice.fakes import FakeSpeechToText
from app.core.voice.intake import VoiceIntakeService
from app.core.voice.operator import VoiceReplyNotChat
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.addresses import address_service_factory
from app.infra.db.models import (
    AuditLogRow,
    JobRow,
    OrderRow,
    UserRow,
    VoiceProposalRow,
    VoiceRequestRow,
)
from app.infra.db.repos.accounts import SqlUserRepo
from app.infra.db.repos.addresses import SqlChatStateRepo
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramChatRepo, SqlTelegramUsers
from app.infra.voice import voice_intake_factory
from app.infra.voice_proposals import operator_console_factory
from app.infra.worker import worker_handlers
from tests.bot.builders import location_update, message, text_update, voice_update
from tests.integration.test_f304_matching_db import clock, shop

pytestmark = pytest.mark.usefixtures("voice_orders_on")

__all__ = ["shop"]

SAM = 9308001
ZARA = 9308002


@pytest.fixture
async def bot_flow(shop):
    unit_of_work, store_id, ids, _ = shop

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

    @asynccontextmanager
    async def address_scope() -> AsyncIterator[AddressDraftService]:
        async with unit_of_work() as session:
            yield AddressDraftService(
                SqlChatStateRepo(session),
                SqlUserRepo(session),
                address_service_factory(clock)(session),
                audit_service_factory(clock)(session),
                clock,
                store_id,
            )

    messenger = FakeMessenger()
    dispatcher = build_dispatcher(
        BotServices(chat_scope, messenger, voice=voice_scope, addresses=address_scope)
    )
    return unit_of_work, store_id, ids, dispatcher, messenger


async def run_jobs(unit_of_work, store_id, kind, messenger):
    async with unit_of_work() as session:
        jobs = list(
            await session.scalars(
                select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == kind)
            )
        )
    handler = worker_handlers(clock, messenger, MemoryFileStorage(), FakeSpeechToText(), None)[kind]
    for job in jobs:
        await handler(job.payload, JobContext(job.id, store_id, 1, clock.now(), unit_of_work))
    return jobs


async def requests_of(unit_of_work, store_id):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(VoiceRequestRow)
                .where(VoiceRequestRow.store_id == store_id)
                .order_by(VoiceRequestRow.created_at, VoiceRequestRow.telegram_message_id)
            )
        )


async def test_a_typed_list_is_parsed_matched_and_proposed_like_voice(bot_flow) -> None:
    unit_of_work, store_id, ids, dispatcher, messenger = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, "2 ta non, 1 kg kartoshka"))
    assert [m.text for m in messenger.sent()] == [CATALOGUES["uz"]["text_ack"]]
    [row] = await requests_of(unit_of_work, store_id)
    assert row.kind == "text"
    assert row.telegram_file_id is None
    assert row.duration_seconds is None
    assert row.status == VoiceStatus.TRANSCRIBED.value
    assert row.transcript == "2 ta non, 1 kg kartoshka"
    async with unit_of_work() as session:
        customer = await session.scalar(select(UserRow).where(UserRow.telegram_id == SAM))
    assert customer is not None
    assert customer.store_id == store_id
    worker_messenger = FakeMessenger()
    await run_jobs(unit_of_work, store_id, VOICE_PROCESS, worker_messenger)
    [row] = await requests_of(unit_of_work, store_id)
    assert row.parsed["intent"] == "order"
    chosen = {line["chosen"] for line in row.parsed["lines"] if line["status"] == "sure"}
    assert {ids["non"], ids["kartoshka"]} <= chosen
    assert row.status == VoiceStatus.PROPOSED.value
    async with unit_of_work() as session:
        proposals = list(
            await session.scalars(
                select(VoiceProposalRow).where(VoiceProposalRow.store_id == store_id)
            )
        )
    assert [p.voice_request_id for p in proposals] == [row.id]


@pytest.mark.parametrize("chat", ["Assalomu alaykum", "Yetkazib berish bormi?"])
async def test_ordinary_chat_goes_to_the_operator_as_a_message(bot_flow, chat) -> None:
    unit_of_work, store_id, _, dispatcher, _ = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, chat))
    worker_messenger = FakeMessenger()
    await run_jobs(unit_of_work, store_id, VOICE_PROCESS, worker_messenger)
    [row] = await requests_of(unit_of_work, store_id)
    assert row.status == VoiceStatus.NEEDS_OPERATOR.value
    assert row.error == "chat_message"
    assert row.transcript == chat
    async with unit_of_work() as session:
        expected = await settings_service_factory(clock)(session).get(
            "voice.operator_chat_uz", store_id
        )
    assert expected in [m.text for m in worker_messenger.sent()]


async def test_commands_and_menu_labels_are_not_captured(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, _ = bot_flow
    bot = Bot("123456:TEST")
    await dispatcher.feed_update(bot, text_update(SAM, "/help"))
    await dispatcher.feed_update(bot, text_update(SAM, CATALOGUES["uz"]["menu_orders"]))
    assert await requests_of(unit_of_work, store_id) == []


async def test_text_orders_switched_off_get_the_menu_reply(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set(
            "voice.text_orders_enabled", False, store_id
        )
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, "2 ta non"))
    assert [m.text for m in messenger.sent()] == [CATALOGUES["uz"]["unknown"]]
    assert await requests_of(unit_of_work, store_id) == []


async def test_too_long_text_is_refused_and_writes_nothing(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, "non " * 300))
    assert [m.text for m in messenger.sent()] == [
        CATALOGUES["uz"]["text_too_long"].format(max_chars="1000")
    ]
    assert await requests_of(unit_of_work, store_id) == []


async def test_operator_reply_sends_the_text_and_discards_the_request(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, _ = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, "Assalomu alaykum"))
    await run_jobs(unit_of_work, store_id, VOICE_PROCESS, FakeMessenger())
    [row] = await requests_of(unit_of_work, store_id)

    async with unit_of_work() as session:
        console = operator_console_factory(clock)(session)
        await console.reply(store_id, None, row.id, "  Ha, bepul.  ")
    [row] = await requests_of(unit_of_work, store_id)
    assert row.status == VoiceStatus.DISCARDED.value
    assert row.error == "dismissed:answered"
    reply_messenger = FakeMessenger()
    jobs = await run_jobs(unit_of_work, store_id, VOICE_OPERATOR_REPLY, reply_messenger)
    assert len(jobs) == 1
    assert [(m.chat_id, m.text) for m in reply_messenger.sent()] == [(SAM, "Ha, bepul.")]


async def run_new_jobs(unit_of_work, store_id, kind, messenger, done):
    async with unit_of_work() as session:
        jobs = list(
            await session.scalars(
                select(JobRow)
                .where(JobRow.store_id == store_id, JobRow.kind == kind, JobRow.id.not_in(done))
                .order_by(JobRow.created_at)
            )
        )
    handler = worker_handlers(clock, messenger, MemoryFileStorage(), FakeSpeechToText(), None)[kind]
    for job in jobs:
        await handler(job.payload, JobContext(job.id, store_id, 1, clock.now(), unit_of_work))
        done.add(job.id)
    return len(jobs)


async def clean_bot_rows(unit_of_work, store_id):
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in ("bot_callbacks", "telegram_chats"):
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})


async def test_text_and_voice_share_the_hourly_limit(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set("voice.max_per_hour", 2, store_id)
    bot = Bot("123456:TEST")
    await dispatcher.feed_update(bot, voice_update(SAM))
    await dispatcher.feed_update(bot, text_update(SAM, "2 ta non"))
    await dispatcher.feed_update(bot, text_update(SAM, "1 kg kartoshka"))
    assert messenger.sent()[-1].text == CATALOGUES["uz"]["text_too_many"].format(max_per_hour="2")
    rows = await requests_of(unit_of_work, store_id)
    assert sorted(r.kind for r in rows) == ["text", "voice"]
    await clean_bot_rows(unit_of_work, store_id)


async def test_typed_follow_up_is_acked_and_merges_into_the_open_proposal(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    bot = Bot("123456:TEST")
    done: set[str] = set()
    worker_messenger = FakeMessenger()
    try:
        await dispatcher.feed_update(bot, text_update(SAM, "2 ta non"))
        await run_new_jobs(unit_of_work, store_id, VOICE_PROCESS, worker_messenger, done)
        await run_new_jobs(unit_of_work, store_id, VOICE_PROPOSAL_SEND, worker_messenger, done)
        [first] = worker_messenger.sent()
        async with unit_of_work() as session:
            [proposal] = list(
                await session.scalars(
                    select(VoiceProposalRow).where(VoiceProposalRow.store_id == store_id)
                )
            )
        assert proposal.message_id is not None

        await dispatcher.feed_update(bot, text_update(SAM, "1 kg kartoshka"))
        assert messenger.sent()[-1].text == CATALOGUES["uz"]["voice_ack_follow_up"]
        await run_new_jobs(unit_of_work, store_id, VOICE_PROCESS, worker_messenger, done)
        assert (
            await run_new_jobs(unit_of_work, store_id, VOICE_PROPOSAL_SEND, worker_messenger, done)
            == 1
        )
        assert worker_messenger.sent() == [first]
        edited = worker_messenger.outbox[-1]
        assert isinstance(edited, EditedMessage)
        assert edited.message_id == proposal.message_id
        assert "Non" in edited.text
        assert "Kartoshka" in edited.text
        async with unit_of_work() as session:
            proposals = list(
                await session.scalars(
                    select(VoiceProposalRow).where(VoiceProposalRow.store_id == store_id)
                )
            )
            orders = await session.scalar(
                select(func.count()).select_from(OrderRow).where(OrderRow.store_id == store_id)
            )
        assert [p.id for p in proposals] == [proposal.id]
        assert orders == 12
    finally:
        await clean_bot_rows(unit_of_work, store_id)


@pytest.mark.parametrize("key", ["menu_orders", "menu_help", "menu_language", "address_cancel"])
async def test_russian_menu_labels_and_address_cancel_are_not_captured(bot_flow, key) -> None:
    unit_of_work, store_id, _, dispatcher, _ = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, CATALOGUES["ru"][key]))
    assert await requests_of(unit_of_work, store_id) == []


async def test_an_active_address_draft_takes_landmark_and_phone_text(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    bot = Bot("123456:TEST")
    try:
        await dispatcher.feed_update(bot, location_update(ZARA, 40.5, 72.5))
        await dispatcher.feed_update(bot, text_update(ZARA, "Masjid yonida, 2-uy"))
        await dispatcher.feed_update(bot, text_update(ZARA, "+998 90 111 22 33"))
        assert messenger.sent()[-1].text == "Manzil saqlandi: Masjid yonida, 2-uy."
        assert await requests_of(unit_of_work, store_id) == []
    finally:
        await clean_bot_rows(unit_of_work, store_id)


async def test_group_chat_text_is_ignored(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, "2 ta non", "group"))
    assert await requests_of(unit_of_work, store_id) == []
    assert messenger.sent() == []


async def test_a_sticker_still_gets_the_unknown_menu(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    base = message(SAM)
    sticker = base.model_copy(
        update={
            "sticker": Sticker(
                file_id="s1",
                file_unique_id="su1",
                type="regular",
                width=512,
                height=512,
                is_animated=False,
                is_video=False,
            )
        }
    )
    await dispatcher.feed_update(Bot("123456:TEST"), Update(update_id=9308, message=sticker))
    assert [m.text for m in messenger.sent()] == [CATALOGUES["uz"]["unknown"]]
    assert await requests_of(unit_of_work, store_id) == []


async def test_too_short_text_gets_the_menu_and_writes_nothing(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, "n"))
    assert [m.text for m in messenger.sent()] == [CATALOGUES["uz"]["unknown"]]
    assert await requests_of(unit_of_work, store_id) == []


async def test_min_and_max_chars_come_from_settings(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    async with unit_of_work() as session:
        settings = settings_service_factory(clock)(session)
        await settings.set("voice.text_min_chars", 5, store_id)
        await settings.set("voice.text_max_chars", 20, store_id)
    bot = Bot("123456:TEST")
    await dispatcher.feed_update(bot, text_update(SAM, "non"))
    await dispatcher.feed_update(bot, text_update(SAM, "non " * 6))
    assert [m.text for m in messenger.sent()] == [
        CATALOGUES["uz"]["unknown"],
        CATALOGUES["uz"]["text_too_long"].format(max_chars="20"),
    ]
    assert await requests_of(unit_of_work, store_id) == []


async def test_the_same_chat_and_message_id_makes_one_request(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, _ = bot_flow
    bot = Bot("123456:TEST")
    update = text_update(SAM, "2 ta non")
    await dispatcher.feed_update(bot, update)
    await dispatcher.feed_update(bot, update.model_copy(update={"update_id": 9309}))
    assert len(await requests_of(unit_of_work, store_id)) == 1


async def test_a_customer_created_from_text_is_audited_via_text(bot_flow) -> None:
    unit_of_work, _, _, dispatcher, _ = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, "2 ta non"))
    async with unit_of_work() as session:
        customer = await session.scalar(select(UserRow).where(UserRow.telegram_id == SAM))
        audit = await session.scalar(
            select(AuditLogRow).where(
                AuditLogRow.action == "account.telegram_bot_customer",
                AuditLogRow.entity_id == customer.id,
            )
        )
    assert audit.after["via"] == "text"


@pytest.mark.parametrize(
    "ack",
    [
        "ok",
        "Ha",
        "xo'p",
        "Xo\u2018p!",
        "rahmat",
        "Raxmat.",
        "spasibo",
        "Спасибо",
        "да",
        "ок",
        "Хорошо!",
        "👍",
        "!!",
        "🙏🙏",
    ],
)
async def test_acknowledgements_without_a_proposal_get_a_polite_reply(bot_flow, ack) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, ack))
    assert [m.text for m in messenger.sent()] == [CATALOGUES["uz"]["text_ack_thanks"]]
    assert await requests_of(unit_of_work, store_id) == []


async def test_acknowledgement_with_an_open_proposal_points_to_the_confirm_button(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, messenger = bot_flow
    bot = Bot("123456:TEST")
    done: set[str] = set()
    try:
        await dispatcher.feed_update(bot, text_update(SAM, "2 ta non"))
        await run_new_jobs(unit_of_work, store_id, VOICE_PROCESS, FakeMessenger(), done)
        await dispatcher.feed_update(bot, text_update(SAM, "rahmat"))
        assert messenger.sent()[-1].text == CATALOGUES["uz"]["text_ack_confirm_hint"]
        assert len(await requests_of(unit_of_work, store_id)) == 1
    finally:
        await clean_bot_rows(unit_of_work, store_id)


async def test_reply_is_refused_when_the_request_is_not_a_chat_message(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, _ = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, "2 ta non"))
    [row] = await requests_of(unit_of_work, store_id)
    async with unit_of_work() as session:
        await session.execute(
            text(
                "UPDATE voice_requests SET status = 'needs_operator', error = 'no_match' "
                "WHERE id = :i"
            ),
            {"i": row.id},
        )
    with pytest.raises(VoiceReplyNotChat):
        async with unit_of_work() as session:
            await operator_console_factory(clock)(session).reply(store_id, None, row.id, "Salom")


async def test_reply_to_a_chat_with_items_keeps_the_request_waiting(bot_flow) -> None:
    unit_of_work, store_id, _, dispatcher, _ = bot_flow
    await dispatcher.feed_update(Bot("123456:TEST"), text_update(SAM, "2 ta non"))
    [row] = await requests_of(unit_of_work, store_id)
    parsed = {"intent": "question", "items": [{"phrase": "non", "qty": "2"}], "lines": []}
    async with unit_of_work() as session:
        await session.execute(
            text(
                "UPDATE voice_requests SET status = 'needs_operator', error = 'chat_message', "
                "parsed = CAST(:p AS jsonb) WHERE id = :i"
            ),
            {"i": row.id, "p": json.dumps(parsed)},
        )
    async with unit_of_work() as session:
        await operator_console_factory(clock)(session).reply(store_id, None, row.id, "Ha, bor.")
    [row] = await requests_of(unit_of_work, store_id)
    assert row.status == VoiceStatus.NEEDS_OPERATOR.value
    assert row.error == "chat_message"
    reply_messenger = FakeMessenger()
    await run_jobs(unit_of_work, store_id, VOICE_OPERATOR_REPLY, reply_messenger)
    assert [(m.chat_id, m.text) for m in reply_messenger.sent()] == [(SAM, "Ha, bor.")]
