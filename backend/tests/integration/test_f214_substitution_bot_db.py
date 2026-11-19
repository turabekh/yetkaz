import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal

import pytest
from aiogram import Bot
from sqlalchemy import select

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.core.errors import DomainError
from app.core.fulfilment.substitution_notify import SubstitutionTapService
from app.core.jobs.entities import JobContext
from app.core.messaging.fakes import CallbackAnswer, EditedMessage, FakeMessenger
from app.core.orders.machine import Actor, OrderStatus
from app.core.orders.status import OrderActor
from app.core.settings.registry import REGISTRY
from app.core.telegram.service import CallbackService
from app.infra.accounts import settings_service_factory
from app.infra.db.models import JobRow, UserRow
from app.infra.db.repos.substitution_notify import SqlRequestNoticeRepo
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramUsers
from app.infra.picking import picking_service_factory, substitution_notify_job
from tests.bot.builders import callback_update
from tests.integration.test_f106_stock_ledger_db import level_of
from tests.integration.test_f209_orders_db import clock, committed
from tests.integration.test_f212_picking_db import pickers
from tests.integration.test_f214_substitutions_db import (
    expire,
    items,
    order_of,
    propose,
    request_of,
    started,
    subs,
)

committed = committed
pickers = pickers
subs = subs
ALI_TG = 7001
SAM_TG = 7002


async def attach_telegram(unit_of_work, user_id, telegram_id, locale="uz"):
    async with unit_of_work() as session:
        row = await session.get(UserRow, user_id)
        row.telegram_id = telegram_id
        row.locale = locale


async def run_notify(unit_of_work, store_id, messenger):
    async with unit_of_work() as session:
        jobs = list(
            await session.scalars(
                select(JobRow).where(
                    JobRow.store_id == store_id,
                    JobRow.kind == "substitution.notify",
                    JobRow.status == "queued",
                )
            )
        )
    handler = substitution_notify_job(clock, messenger)
    for job in jobs:
        await handler(job.payload, JobContext(job.id, store_id, 1, clock.now(), unit_of_work))
        async with unit_of_work() as session:
            (await session.get(JobRow, job.id)).status = "done"
    return len(jobs)


def dispatcher_for(unit_of_work, store_id, messenger):
    picking = picking_service_factory(clock)

    @asynccontextmanager
    async def taps() -> AsyncIterator[SubstitutionTapService]:
        async with unit_of_work() as session:
            yield SubstitutionTapService(
                CallbackService(SqlCallbackRepo(session), clock, store_id),
                SqlTelegramUsers(session),
                picking(session),
                SqlRequestNoticeRepo(session),
                store_id,
            )

    @asynccontextmanager
    async def no_chats():
        raise RuntimeError("unused")
        yield

    return build_dispatcher(BotServices(no_chats, messenger, substitutions=taps))


async def asked(subs, locale="uz"):
    (unit_of_work, store_id, _product, ali, _), pickers_, substitute = subs
    await attach_telegram(unit_of_work, ali[0], ALI_TG, locale)
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, "2", sam)
    messenger = FakeMessenger()
    await run_notify(unit_of_work, store_id, messenger)
    return unit_of_work, store_id, order_id, messenger


def buttons(sent):
    return [button for row in sent.keyboard.rows for button in row]


async def tap(unit_of_work, store_id, messenger, telegram_id, data):
    dispatcher = dispatcher_for(unit_of_work, store_id, messenger)
    await dispatcher.feed_update(Bot("123456:TEST"), callback_update(telegram_id, data))
    return [item for item in messenger.outbox if isinstance(item, CallbackAnswer)][-1]


async def test_committed_request_sends_message_with_two_buttons_and_stores_its_id(subs):
    unit_of_work, _store_id, order_id, messenger = await asked(subs)
    [sent] = messenger.sent()
    assert sent.chat_id == ALI_TG
    for part in ("Sut 2,5%", "6 000", "5 daqiqa"):
        assert part in sent.text
    assert [b.text for b in buttons(sent)] == ["Roziman", "Kerak emas"]
    assert all(len(b.callback.encode()) <= 64 for b in buttons(sent))
    request = await request_of(unit_of_work, order_id)
    assert request.telegram_chat_id == ALI_TG
    assert request.telegram_message_id is not None


async def test_russian_customer_gets_russian_buttons(subs):
    _uow, _store, _order, messenger = await asked(subs, "ru")
    [sent] = messenger.sent()
    assert [b.text for b in buttons(sent)] == ["Согласен", "\u041d\u0435 нужно"]
    assert "сум" in sent.text


async def test_approve_tap_applies_and_edits_message_and_double_tap_changes_nothing(subs):
    unit_of_work, store_id, order_id, messenger = await asked(subs)
    approve, reject = buttons(messenger.sent()[0])
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, approve.callback)
    assert reply.text == "Qabul qilindi"
    request = await request_of(unit_of_work, order_id)
    assert request.status == "approved"
    assert (await order_of(unit_of_work, order_id)).status == "picking"
    again = await tap(unit_of_work, store_id, messenger, ALI_TG, approve.callback)
    other = await tap(unit_of_work, store_id, messenger, ALI_TG, reject.callback)
    assert again.text == other.text == "Javob allaqachon berilgan"
    assert (await request_of(unit_of_work, order_id)).status == "approved"
    await run_notify(unit_of_work, store_id, messenger)
    edit = [item for item in messenger.outbox if isinstance(item, EditedMessage)][-1]
    assert edit.message_id == request.telegram_message_id
    assert edit.keyboard is None
    assert "rozilik" in edit.text


async def test_reject_tap_drops_the_line(subs):
    unit_of_work, store_id, order_id, messenger = await asked(subs)
    _approve, reject = buttons(messenger.sent()[0])
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, reject.callback)
    assert reply.text == "Qabul qilindi"
    assert (await request_of(unit_of_work, order_id)).status == "rejected"


async def test_other_user_tap_is_refused(subs):
    unit_of_work, store_id, order_id, messenger = await asked(subs)
    (_, _, _, _, zara), _, _ = subs
    await attach_telegram(unit_of_work, zara[0], SAM_TG)
    approve, _ = buttons(messenger.sent()[0])
    reply = await tap(unit_of_work, store_id, messenger, SAM_TG, approve.callback)
    assert reply.text == "Javob allaqachon berilgan"
    assert (await request_of(unit_of_work, order_id)).status == "pending"
    owner = await tap(unit_of_work, store_id, messenger, ALI_TG, approve.callback)
    assert owner.text == "Qabul qilindi"
    assert (await request_of(unit_of_work, order_id)).status == "approved"


async def test_tap_after_expiry_answers_already_and_message_shows_expired(subs):
    unit_of_work, store_id, order_id, messenger = await asked(subs)
    request = await request_of(unit_of_work, order_id)
    await expire(unit_of_work, store_id, request.id)
    approve, _ = buttons(messenger.sent()[0])
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, approve.callback)
    assert reply.text == "Javob allaqachon berilgan"
    assert (await request_of(unit_of_work, order_id)).status == "expired"
    await run_notify(unit_of_work, store_id, messenger)
    edit = [item for item in messenger.outbox if isinstance(item, EditedMessage)][-1]
    assert "vaqti tugadi" in edit.text


async def test_customer_without_telegram_gets_no_message(subs):
    (unit_of_work, store_id, _product, ali, _), pickers_, substitute = subs
    await attach_telegram(unit_of_work, ali[0], None)
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, str(2), sam, str(uuid.uuid4()))
    messenger = FakeMessenger()
    assert await run_notify(unit_of_work, store_id, messenger) == 1
    assert messenger.outbox == []


def test_texts_and_templates_exist_in_uz_and_ru():
    keys = [f"notify.{kind}_{{locale}}" for kind in ("substitute", "overweight")]
    keys += [f"notify.sub_{decision}_{{locale}}" for decision in ("approve", "reject")]
    keys += [
        f"notify.sub_outcome_{outcome}_{{locale}}"
        for outcome in ("approved", "rejected", "expired", "closed")
    ]
    keys += [f"notify.unit_{unit}_{{locale}}" for unit in ("piece", "kg", "l", "pack")]
    for key in keys:
        for locale in ("uz", "ru"):
            definition = REGISTRY[key.format(locale=locale)]
            assert definition.group == "notifications"
            assert definition.default
            assert definition.label
            assert definition.description


async def test_changed_button_unit_and_outcome_settings_change_the_messages(subs):
    (unit_of_work, store_id, _product, _ali, _), _pickers, _substitute = subs
    async with unit_of_work() as session:
        settings = settings_service_factory(clock)(session)
        await settings.set("notify.sub_approve_uz", "Ha, mayli", store_id)
        await settings.set("notify.sub_reject_uz", "Yo\u2018q", store_id)
        await settings.set("notify.unit_piece_uz", "ta", store_id)
        await settings.set("notify.sub_outcome_approved_uz", "Tayyor: {product}", store_id)
    unit_of_work, store_id, _order_id, messenger = await asked(subs)
    [sent] = messenger.sent()
    assert [b.text for b in buttons(sent)] == ["Ha, mayli", "Yo\u2018q"]
    assert "2 ta" in sent.text
    approve, _ = buttons(sent)
    await tap(unit_of_work, store_id, messenger, ALI_TG, approve.callback)
    await run_notify(unit_of_work, store_id, messenger)
    edit = [item for item in messenger.outbox if isinstance(item, EditedMessage)][-1]
    assert edit.text.startswith("Tayyor: Mahsulot")


async def test_outcome_setting_rejects_fields_other_than_product(subs):
    (unit_of_work, store_id, _product, _ali, _), _pickers, _substitute = subs
    async with unit_of_work() as session:
        settings = settings_service_factory(clock)(session)
        with pytest.raises(DomainError):
            await settings.set("notify.sub_outcome_closed_ru", "{product} {price}", store_id)


async def test_override_cancel_expires_request_and_queues_edit_removing_buttons(subs):
    unit_of_work, store_id, order_id, messenger = await asked(subs)
    request = await request_of(unit_of_work, order_id)
    admin = OrderActor(store_id, None, frozenset({Actor.ADMIN}))
    async with unit_of_work() as session:
        await picking_service_factory(clock)(session).status.override(
            order_id, OrderStatus.CANCELLED, "Mijoz qo'ng'iroq qildi", admin
        )
    assert (await request_of(unit_of_work, order_id)).status == "expired"
    assert await run_notify(unit_of_work, store_id, messenger) == 1
    edit = [item for item in messenger.outbox if isinstance(item, EditedMessage)][-1]
    assert edit.message_id == request.telegram_message_id
    assert edit.keyboard is None
    assert "buyurtmani" in edit.text


async def test_tap_refused_for_too_little_substitute_stock_rolls_everything_back(subs):
    (unit_of_work, store_id, product, ali, _), pickers_, substitute = subs
    await attach_telegram(unit_of_work, ali[0], ALI_TG)
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set(
            "inventory.allow_negative", False, store_id
        )
    sam = pickers_[0]
    order_id, item_id = await started(unit_of_work, ali, sam, "call_me")
    await propose(unit_of_work, order_id, item_id, substitute, "12", sam)
    messenger = FakeMessenger()
    await run_notify(unit_of_work, store_id, messenger)
    approve, _ = buttons(messenger.sent()[0])
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, approve.callback)
    assert reply.text == "Javob allaqachon berilgan"
    assert (await request_of(unit_of_work, order_id)).status == "pending"
    rows = await items(unit_of_work, order_id)
    assert rows[product].status == "pending"
    assert substitute not in rows
    async with unit_of_work() as session:
        assert (await level_of(session, store_id, product)).reserved == Decimal("4.000")
        assert (await level_of(session, store_id, substitute)).on_hand == Decimal("10.000")
