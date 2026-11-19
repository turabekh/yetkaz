from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from aiogram import Bot
from sqlalchemy import delete, select, update

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.jobs.entities import JobContext
from app.core.messaging.fakes import CallbackAnswer, EditedMessage, FakeMessenger
from app.core.orders.cancel_tap import OrderCancelTapService
from app.core.settings.registry import REGISTRY
from app.core.telegram.service import CallbackService
from app.infra.accounts import settings_service_factory
from app.infra.db.models import JobRow, NotificationRow, UserRow
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramUsers
from app.infra.order_placement import order_status_service_factory
from app.infra.orders import order_notify_job
from tests.bot.builders import callback_update
from tests.integration.test_f209_orders_db import clock, committed, place
from tests.integration.test_f212_picking_db import build as build_picking
from tests.integration.test_f218_cancellations_db import crew, order_of, shop, stock

committed = committed
crew = crew
shop = shop
ALI_TG = 7101
ZARA_TG = 7102
PHONE = "+998 90 123 45 67"


@pytest.fixture
async def tg(shop):
    (unit_of_work, store_id, _product, ali, zara), _ = shop
    async with unit_of_work() as session:
        await session.execute(
            update(UserRow).where(UserRow.id == ali[0]).values(telegram_id=ALI_TG)
        )
        await session.execute(
            update(UserRow).where(UserRow.id == zara[0]).values(telegram_id=ZARA_TG)
        )
        await settings_service_factory(clock)(session).set("store.phone", PHONE, store_id)
    yield shop
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).reset("store.phone", store_id)
        await session.execute(delete(NotificationRow).where(NotificationRow.store_id == store_id))
        await session.execute(
            update(UserRow).where(UserRow.id.in_([ali[0], zara[0]])).values(telegram_id=None)
        )


async def notify_all(unit_of_work, store_id, messenger):
    async with unit_of_work() as session:
        jobs = list(
            await session.scalars(
                select(JobRow).where(
                    JobRow.store_id == store_id,
                    JobRow.kind == "order.notify",
                    JobRow.status == "queued",
                )
            )
        )
    handler = order_notify_job(clock, messenger)
    for job in jobs:
        await handler(job.payload, JobContext(job.id, store_id, 1, clock.now(), unit_of_work))
        async with unit_of_work() as session:
            (await session.get(JobRow, job.id)).status = "done"


def dispatcher_for(unit_of_work, store_id, messenger):
    status = order_status_service_factory(clock)
    settings = settings_service_factory(clock)

    @asynccontextmanager
    async def taps() -> AsyncIterator[OrderCancelTapService]:
        async with unit_of_work() as session:
            yield OrderCancelTapService(
                CallbackService(SqlCallbackRepo(session), clock, store_id),
                SqlTelegramUsers(session),
                status(session),
                settings(session),
                store_id,
            )

    @asynccontextmanager
    async def no_chats():
        raise RuntimeError("unused")
        yield

    return build_dispatcher(BotServices(no_chats, messenger, cancels=taps))


async def tap(unit_of_work, store_id, messenger, telegram_id, data, message_id=500):
    dispatcher = dispatcher_for(unit_of_work, store_id, messenger)
    update_ = callback_update(telegram_id, data, message_id)
    await dispatcher.feed_update(Bot("123456:TEST"), update_)
    return [item for item in messenger.outbox if isinstance(item, CallbackAnswer)][-1]


def callbacks_of(sent):
    if sent.keyboard is None:
        return []
    return [button for row in sent.keyboard.rows for button in row if button.callback]


async def confirmed(tg):
    (unit_of_work, store_id, _product, ali, _zara), _ = tg
    order_id = await place(unit_of_work, ali)
    messenger = FakeMessenger()
    await notify_all(unit_of_work, store_id, messenger)
    [sent] = messenger.sent()
    [cancel] = callbacks_of(sent)
    return unit_of_work, store_id, order_id, messenger, cancel


async def prompt(unit_of_work, store_id, messenger, cancel):
    await tap(unit_of_work, store_id, messenger, ALI_TG, cancel.callback)
    asked = messenger.sent()[-1]
    return asked, callbacks_of(asked)


async def test_confirmed_message_has_cancel_button_and_confirm_cancels_the_order(tg):
    unit_of_work, store_id, order_id, messenger, cancel = await confirmed(tg)
    assert cancel.text == "Bekor qilish"
    assert len(cancel.callback.encode()) <= 64
    asked, buttons = await prompt(unit_of_work, store_id, messenger, cancel)
    assert asked.chat_id == ALI_TG
    assert "bekor qilasizmi" in asked.text
    assert [b.text for b in buttons] == ["Ha, bekor qilaman", "Yo\u2018q"]
    await tap(unit_of_work, store_id, messenger, ALI_TG, buttons[0].callback, 501)
    order = await order_of(unit_of_work, store_id, order_id)
    assert order.status == "cancelled"
    edit = [item for item in messenger.outbox if isinstance(item, EditedMessage)][-1]
    assert (edit.message_id, edit.keyboard) == (501, None)
    assert "bekor qilindi" in edit.text
    again = await tap(unit_of_work, store_id, messenger, ALI_TG, buttons[0].callback, 501)
    assert again.text == "Bu tugma endi ishlamaydi"
    late = await tap(unit_of_work, store_id, messenger, ALI_TG, cancel.callback)
    assert late.text == "Buyurtma allaqachon bekor qilingan"


async def test_cancelled_notification_has_no_cancel_button(tg):
    unit_of_work, store_id, _order_id, messenger, cancel = await confirmed(tg)
    _asked, buttons = await prompt(unit_of_work, store_id, messenger, cancel)
    await tap(unit_of_work, store_id, messenger, ALI_TG, buttons[0].callback, 501)
    before = len(messenger.sent())
    await notify_all(unit_of_work, store_id, messenger)
    later = messenger.sent()[before:]
    assert len(later) == 1
    assert callbacks_of(later[0]) == []


async def test_no_keeps_the_order_and_reservation(tg):
    (_, _, product, _, _), _ = tg
    unit_of_work, store_id, order_id, messenger, cancel = await confirmed(tg)
    reserved = await stock(unit_of_work, store_id, product)
    _asked, buttons = await prompt(unit_of_work, store_id, messenger, cancel)
    await tap(unit_of_work, store_id, messenger, ALI_TG, buttons[1].callback, 501)
    assert (await order_of(unit_of_work, store_id, order_id)).status == "confirmed"
    assert await stock(unit_of_work, store_id, product) == reserved
    edit = [item for item in messenger.outbox if isinstance(item, EditedMessage)][-1]
    assert "kuchda qoldi" in edit.text


async def test_tap_after_picking_started_replies_with_store_phone(tg):
    _, crew_ = tg
    unit_of_work, store_id, order_id, messenger, cancel = await confirmed(tg)
    async with unit_of_work() as session:
        await build_picking(session).claim(order_id, crew_["oper"])
    await tap(unit_of_work, store_id, messenger, ALI_TG, cancel.callback)
    reply = messenger.sent()[-1]
    assert reply.text == (
        "Bu buyurtmani endi bu yerda bekor qilib bo\u2018lmaydi. "
        f"Do\u2018konga qo\u2018ng\u2018iroq qiling: {PHONE}"
    )
    assert (await order_of(unit_of_work, store_id, order_id)).status == "picking"


async def test_confirm_after_picking_started_rolls_back_and_replies_with_phone(tg):
    _, crew_ = tg
    unit_of_work, store_id, order_id, messenger, cancel = await confirmed(tg)
    _asked, buttons = await prompt(unit_of_work, store_id, messenger, cancel)
    async with unit_of_work() as session:
        await build_picking(session).claim(order_id, crew_["oper"])
    await tap(unit_of_work, store_id, messenger, ALI_TG, buttons[0].callback, 501)
    assert PHONE in messenger.sent()[-1].text
    assert (await order_of(unit_of_work, store_id, order_id)).status == "picking"
    async with unit_of_work() as session:
        stored = await CallbackService(SqlCallbackRepo(session), clock, store_id).peek(
            buttons[0].callback
        )
    assert stored.used_at is None


async def test_another_users_tap_is_refused_and_leaves_the_callbacks_usable(tg):
    unit_of_work, store_id, order_id, messenger, cancel = await confirmed(tg)
    refused = await tap(unit_of_work, store_id, messenger, ZARA_TG, cancel.callback)
    assert refused.text == "Bu tugma endi ishlamaydi"
    _asked, buttons = await prompt(unit_of_work, store_id, messenger, cancel)
    stranger = await tap(unit_of_work, store_id, messenger, ZARA_TG, buttons[0].callback, 501)
    assert stranger.text == "Bu tugma endi ishlamaydi"
    assert (await order_of(unit_of_work, store_id, order_id)).status == "confirmed"
    await tap(unit_of_work, store_id, messenger, ALI_TG, buttons[0].callback, 501)
    assert (await order_of(unit_of_work, store_id, order_id)).status == "cancelled"


def test_cancel_texts_and_labels_exist_in_uz_and_ru():
    keys = [
        "cancel_prompt",
        "cancel_done",
        "cancel_kept",
        "cancel_too_late",
        "cancel_too_late_no_phone",
        "cancel_already",
        "cancel_unavailable",
    ]
    for locale in ("uz", "ru"):
        assert all(CATALOGUES[locale][key] for key in keys)
        for kind in ("button", "yes", "no"):
            assert REGISTRY[f"notify.cancel_{kind}_{locale}"].default


async def test_no_in_a_second_prompt_after_cancel_in_the_first_says_already_cancelled(tg):
    unit_of_work, store_id, order_id, messenger, cancel = await confirmed(tg)
    _first, first = await prompt(unit_of_work, store_id, messenger, cancel)
    _second, second = await prompt(unit_of_work, store_id, messenger, cancel)
    await tap(unit_of_work, store_id, messenger, ALI_TG, first[0].callback, 501)
    assert (await order_of(unit_of_work, store_id, order_id)).status == "cancelled"
    kept = await tap(unit_of_work, store_id, messenger, ALI_TG, second[1].callback, 502)
    edits = [item for item in messenger.outbox if isinstance(item, EditedMessage)]
    texts = [kept.text or "", *(edit.text for edit in edits if edit.message_id == 502)]
    assert any("allaqachon bekor qilingan" in text for text in texts)
    assert not any("kuchda qoldi" in text for text in texts)
