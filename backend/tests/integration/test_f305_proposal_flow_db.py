from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal

import pytest
from aiogram import Bot
from sqlalchemy import func, select, text, update

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_PROPOSAL_SEND
from app.core.messaging.fakes import CallbackAnswer, EditedMessage, FakeMessenger, SentMessage
from app.core.telegram.service import CallbackService, TelegramChatService
from app.core.voice.entities import VoiceStatus
from app.core.voice.proposal_message import CHOOSE, CONFIRM
from app.infra.accounts import settings_service_factory
from app.infra.db.models import (
    AddressRow,
    JobRow,
    OrderItemRow,
    OrderRow,
    ProductRow,
    UserRow,
    VoiceProposalRow,
    VoiceRequestRow,
)
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramChatRepo, SqlTelegramUsers
from app.infra.db.repos.voice import SqlVoiceRequestRepo
from app.infra.voice_proposals import proposal_service_factory, proposal_tap_scope
from app.infra.worker import worker_handlers
from tests.bot.builders import callback_update
from tests.integration.test_f305_proposals_db import choice, clock, committed, sure

__all__ = ["committed"]

ALI = 9305001
EXTRA = ("voice_proposals", "voice_requests", "jobs", "bot_callbacks", "telegram_chats")


@pytest.fixture
async def flow(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    async with unit_of_work() as session:
        await session.execute(update(UserRow).where(UserRow.id == user_id).values(telegram_id=ALI))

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

    messenger = FakeMessenger()
    taps = proposal_tap_scope(unit_of_work, clock, store_id)
    dispatcher = build_dispatcher(BotServices(chat_scope, messenger, proposals=taps))
    yield unit_of_work, store_id, products, user_id, dispatcher, messenger
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in EXTRA:
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})


async def processed_voice(unit_of_work, store_id, user_id, lines):
    request_id = new_id()
    async with unit_of_work() as session:
        session.add(
            VoiceRequestRow(
                id=request_id,
                store_id=store_id,
                user_id=user_id,
                telegram_chat_id=ALI,
                telegram_message_id=abs(hash(request_id)) % 10**9,
                telegram_file_id="f",
                telegram_file_unique_id=request_id,
                duration_seconds=3,
                status=VoiceStatus.TRANSCRIBED.value,
                parsed={"intent": "order", "items": [], "lines": lines, "route": "propose"},
            )
        )
    async with unit_of_work() as session:
        request = await SqlVoiceRequestRepo(session).get(store_id, request_id)
        return await proposal_service_factory(clock)(session).create_from_match(request)


async def run_sends(unit_of_work, store_id, messenger, done):
    async with unit_of_work() as session:
        jobs = list(
            await session.scalars(
                select(JobRow).where(
                    JobRow.store_id == store_id,
                    JobRow.kind == VOICE_PROPOSAL_SEND,
                    JobRow.id.not_in(done),
                )
            )
        )
    handler = worker_handlers(clock, messenger)[VOICE_PROPOSAL_SEND]
    for job in jobs:
        await handler(job.payload, JobContext(job.id, store_id, 1, clock.now(), unit_of_work))
        done.add(job.id)
    return len(jobs)


def buttons(message, prefix):
    return [
        b.callback for row in message.keyboard.rows for b in row if b.callback.startswith(prefix)
    ]


async def orders(unit_of_work, store_id):
    async with unit_of_work() as session:
        return await session.scalar(
            select(func.count()).select_from(OrderRow).where(OrderRow.store_id == store_id)
        )


async def test_voice_proposal_is_sent_chosen_and_ordered_only_after_the_confirm_tap(flow):
    unit_of_work, store_id, products, user_id, dispatcher, messenger = flow
    bot, done = Bot("123456:TEST"), set()
    proposal = await processed_voice(
        unit_of_work, store_id, user_id, [sure(products[0], "2"), choice(products[1:], "1")]
    )
    assert await run_sends(unit_of_work, store_id, messenger, done) == 1
    [sent] = messenger.sent()
    assert sent.chat_id == ALI
    assert sent.text.startswith("Buyurtmangiz")
    async with unit_of_work() as session:
        message_id = (await session.get(VoiceProposalRow, proposal.id)).message_id
    assert message_id is not None

    await dispatcher.feed_update(bot, callback_update(ALI, buttons(sent, CHOOSE)[0], message_id))
    assert await orders(unit_of_work, store_id) == 0
    assert await run_sends(unit_of_work, store_id, messenger, done) == 1
    chosen = messenger.outbox[-1]
    assert isinstance(chosen, EditedMessage)
    assert chosen.message_id == message_id
    assert products[1].name_uz in chosen.text
    assert buttons(chosen, CHOOSE) == []

    await dispatcher.feed_update(bot, callback_update(ALI, buttons(chosen, CONFIRM)[0], message_id))
    assert await orders(unit_of_work, store_id) == 1
    await run_sends(unit_of_work, store_id, messenger, done)
    receipt = messenger.outbox[-1]
    assert isinstance(receipt, EditedMessage)
    assert receipt.message_id == message_id
    async with unit_of_work() as session:
        order = await session.scalar(select(OrderRow).where(OrderRow.store_id == store_id))
        row = await session.get(VoiceProposalRow, proposal.id)
    assert receipt.text.startswith(f"Buyurtma №{order.number} qabul qilindi")
    assert receipt.keyboard is None
    assert (row.status, row.order_id, order.source) == ("confirmed", order.id, "voice")
    assert order.total == chosen_total(chosen)


def chosen_total(message):
    line = next(x for x in message.text.splitlines() if x.startswith("Jami "))
    return int("".join(c for c in line if c.isdigit()))


async def test_confirm_tap_twice_orders_once_and_answers_already_done(flow):
    unit_of_work, store_id, products, user_id, dispatcher, messenger = flow
    bot, done = Bot("123456:TEST"), set()
    await processed_voice(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    await run_sends(unit_of_work, store_id, messenger, done)
    data = buttons(messenger.sent()[-1], CONFIRM)[0]
    await dispatcher.feed_update(bot, callback_update(ALI, data))
    await dispatcher.feed_update(bot, callback_update(ALI, data))
    answers = [x for x in messenger.outbox if isinstance(x, CallbackAnswer)]
    assert answers[-1].text == CATALOGUES["uz"]["proposal_already_done"]
    assert await orders(unit_of_work, store_id) == 1


async def test_follow_up_voice_while_open_edits_the_same_message(flow):
    unit_of_work, store_id, products, user_id, _, messenger = flow
    done = set()
    first = await processed_voice(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    await run_sends(unit_of_work, store_id, messenger, done)
    [sent] = messenger.sent()
    merged = await processed_voice(unit_of_work, store_id, user_id, [sure(products[1], "1", "non")])
    assert merged.id == first.id
    assert await run_sends(unit_of_work, store_id, messenger, done) == 1
    edited = messenger.outbox[-1]
    assert isinstance(edited, EditedMessage)
    assert [x for x in messenger.outbox if isinstance(x, SentMessage)] == [sent]
    async with unit_of_work() as session:
        row = await session.get(VoiceProposalRow, first.id)
    assert edited.message_id == row.message_id
    assert products[0].name_uz in edited.text
    assert products[1].name_uz in edited.text
    assert await orders(unit_of_work, store_id) == 0


def unknown(phrase):
    return {"item": {"phrase": phrase}, "status": "unknown", "chosen": None, "qty": "1"}


async def shown_and_confirmed(unit_of_work, store_id, user_id, proposal):
    async with unit_of_work() as session:
        view = await proposal_service_factory(clock)(session).view(store_id, proposal.id)
    async with unit_of_work() as session:
        await proposal_service_factory(clock)(session).confirm(
            store_id, user_id, proposal.id, view.total, view.revision
        )
    async with unit_of_work() as session:
        order = await session.scalar(select(OrderRow).where(OrderRow.store_id == store_id))
        query = select(OrderItemRow).where(OrderItemRow.order_id == order.id)
        items = list(await session.scalars(query))
    return view, order, items


async def test_product_deactivated_before_confirm_is_left_out_of_shown_and_ordered_totals(flow):
    unit_of_work, store_id, products, user_id, _, _ = flow
    proposal = await processed_voice(
        unit_of_work, store_id, user_id, [sure(products[0], "1"), sure(products[1], "1", "non")]
    )
    async with unit_of_work() as session:
        await session.execute(
            update(ProductRow).where(ProductRow.id == products[1].id).values(active=False)
        )
    view, order, items = await shown_and_confirmed(unit_of_work, store_id, user_id, proposal)
    assert [x.status for x in view.lines] == ["sure", "unavailable"]
    assert view.subtotal == products[0].price
    assert order.subtotal == view.subtotal
    assert order.total == view.total
    assert [x.product_id for x in items] == [products[0].id]


async def test_quantity_over_max_line_qty_is_capped_in_message_and_order(flow):
    unit_of_work, store_id, products, user_id, _, messenger = flow
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set("cart.max_line_qty", 3, store_id)
    proposal = await processed_voice(unit_of_work, store_id, user_id, [sure(products[0], "9")])
    await run_sends(unit_of_work, store_id, messenger, set())
    [sent] = messenger.sent()
    assert products[0].name_uz in sent.text
    assert "9 " not in sent.text.split(products[0].name_uz)[0]
    view, order, items = await shown_and_confirmed(unit_of_work, store_id, user_id, proposal)
    assert view.lines[0].qty == Decimal(3)
    assert [x.requested_qty for x in items] == [Decimal(3)]
    assert order.subtotal == products[0].price * 3


async def test_unknown_phrases_go_into_the_placed_order_note(flow):
    unit_of_work, store_id, products, user_id, _, _ = flow
    proposal = await processed_voice(
        unit_of_work,
        store_id,
        user_id,
        [sure(products[0], "1"), unknown("qovun"), unknown("tuxum")],
    )
    view, order, _ = await shown_and_confirmed(unit_of_work, store_id, user_id, proposal)
    assert view.unknown == 2
    assert order.note == "Ovozdan aniqlanmadi: qovun, tuxum"


async def test_old_message_confirm_after_address_is_saved_is_stale_and_orders_nothing(flow):
    unit_of_work, store_id, products, user_id, dispatcher, messenger = flow
    bot, done = Bot("123456:TEST"), set()
    async with unit_of_work() as session:
        address = await session.scalar(select(AddressRow).where(AddressRow.user_id == user_id))
        saved = {c.name: getattr(address, c.name) for c in AddressRow.__table__.columns}
        await session.delete(address)
    await processed_voice(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    await run_sends(unit_of_work, store_id, messenger, done)
    old = messenger.sent()[-1]
    async with unit_of_work() as session:
        session.add(AddressRow(**saved))
    async with proposal_tap_scope(unit_of_work, clock, store_id)() as taps:
        assert await taps.reopen(ALI) is True
    await run_sends(unit_of_work, store_id, messenger, done)
    fresh = messenger.sent()[-1]
    assert fresh is not old

    await dispatcher.feed_update(bot, callback_update(ALI, buttons(old, CONFIRM)[0]))
    answers = [x for x in messenger.outbox if isinstance(x, CallbackAnswer)]
    assert answers[-1].text == CATALOGUES["uz"]["proposal_stale"]
    assert await orders(unit_of_work, store_id) == 0

    await dispatcher.feed_update(bot, callback_update(ALI, buttons(fresh, CONFIRM)[0]))
    assert await orders(unit_of_work, store_id) == 1
