from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from aiogram import Bot
from sqlalchemy import select, update

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.core.delivery.courier_card import CourierTapService
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import COURIER_CARD
from app.core.messaging.fakes import CallbackAnswer, EditedMessage, FakeMessenger, SentLocation
from app.core.messaging.ports import MessageRejected
from app.core.orders.placement import OrderStatus
from app.infra.couriers import courier_card_job, courier_cards_factory, delivery_service_factory
from app.infra.db.models import DeliveryRow, JobRow, OrderRow, UserRow
from app.infra.worker import worker_handlers
from tests.bot.builders import callback_update
from tests.integration.test_f209_orders_db import clock, committed
from tests.integration.test_f216_courier_flow_db import (
    build_status,
    crew,
    failed_once,
    order_status,
    packed,
    run,
)

committed = committed
crew = crew
ALI_TG = 7001
SAM_TG = 7002


async def run_cards(unit_of_work, store_id, messenger, handler=None):
    async with unit_of_work() as session:
        jobs = list(
            await session.scalars(
                select(JobRow)
                .where(
                    JobRow.store_id == store_id,
                    JobRow.kind == COURIER_CARD,
                    JobRow.status == "queued",
                )
                .order_by(JobRow.created_at, JobRow.id)
            )
        )
    handler = handler or courier_card_job(clock, messenger)
    for job in jobs:
        await handler(job.payload, JobContext(job.id, store_id, 1, clock.now(), unit_of_work))
        async with unit_of_work() as session:
            (await session.get(JobRow, job.id)).status = "done"
    return len(jobs)


def dispatcher_for(unit_of_work, store_id, messenger):
    cards = courier_cards_factory(clock)
    deliveries = delivery_service_factory(clock)

    @asynccontextmanager
    async def taps() -> AsyncIterator[CourierTapService]:
        async with unit_of_work() as session:
            yield CourierTapService(cards(session, store_id), deliveries(session), store_id)

    @asynccontextmanager
    async def no_chats():
        raise RuntimeError("unused")
        yield

    return build_dispatcher(BotServices(no_chats, messenger, couriers=taps))


async def tap(unit_of_work, store_id, messenger, telegram_id, data):
    dispatcher = dispatcher_for(unit_of_work, store_id, messenger)
    await dispatcher.feed_update(Bot("123456:TEST"), callback_update(telegram_id, data))
    return [item for item in messenger.outbox if isinstance(item, CallbackAnswer)][-1]


def buttons(item):
    return [button for row in item.keyboard.rows for button in row] if item.keyboard else []


async def delivery_row(unit_of_work, delivery_id):
    async with unit_of_work() as session:
        return await session.get(DeliveryRow, delivery_id)


async def assigned(committed, crew, courier="ali"):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    async with unit_of_work() as session:
        await session.execute(update(OrderRow).where(OrderRow.id == order_id).values(bag_count=3))
    view = await run(unit_of_work, "assign", order_id, crew[courier].user_id, crew["oper"])
    messenger = FakeMessenger()
    await run_cards(unit_of_work, store_id, messenger)
    return unit_of_work, store_id, order_id, view, messenger


async def test_assigned_card_sends_location_then_text_with_pickup_button(committed, crew):
    unit_of_work, _store, _order, view, messenger = await assigned(committed, crew)
    location, card = messenger.outbox
    assert isinstance(location, SentLocation)
    assert location.chat_id == ALI_TG
    address = view.order.address
    assert (location.lat, location.lng) == (float(address["lat"]), float(address["lng"]))
    assert location.lat == pytest.approx(40.79)
    assert "Eski bozor" in card.text
    assert address["phone"]
    assert address["phone"] in card.text
    assert "Sumkalar: 3" in card.text
    assert card.chat_id == ALI_TG
    assert f"№{view.order.number}" in card.text
    assert "Olish kerak:" in card.text
    assert "so\u2018m" in card.text
    assert [b.text for b in buttons(card)] == ["Olib ketdim"]
    assert all(len(b.callback.encode()) <= 64 for b in buttons(card))
    row = await delivery_row(unit_of_work, view.delivery.id)
    assert (row.telegram_chat_id, row.telegram_message_id) == (ALI_TG, 1002)


async def test_card_job_rerun_sends_nothing_twice(committed, crew):
    unit_of_work, store_id, _order, view, messenger = await assigned(committed, crew)
    handler = courier_card_job(clock, messenger)
    payload = {"delivery_id": view.delivery.id, "status": "assigned"}
    await handler(payload, JobContext("j", store_id, 2, clock.now(), unit_of_work))
    assert len(messenger.outbox) == 2


async def test_buttons_drive_delivery_and_double_tap_is_already_done(committed, crew):
    unit_of_work, store_id, order_id, view, messenger = await assigned(committed, crew)
    [pickup] = buttons(messenger.sent()[0])
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, pickup.callback)
    assert reply.text == "Qabul qilindi"
    again = await tap(unit_of_work, store_id, messenger, ALI_TG, pickup.callback)
    assert again.text == "Allaqachon bajarilgan"
    assert await order_status(unit_of_work, order_id) == "out_for_delivery"
    await run_cards(unit_of_work, store_id, messenger)
    edit = messenger.outbox[-1]
    assert isinstance(edit, EditedMessage)
    assert edit.message_id == 1002
    delivered, problem = buttons(edit)
    assert (delivered.text, problem.text) == ("Yetkazdim", "Muammo")
    await tap(unit_of_work, store_id, messenger, ALI_TG, delivered.callback)
    row = await delivery_row(unit_of_work, view.delivery.id)
    assert row.status == "delivered"
    assert row.cash_collected == view.amount_to_collect > 0
    assert await order_status(unit_of_work, order_id) == "delivered"
    await run_cards(unit_of_work, store_id, messenger)
    final = messenger.outbox[-1]
    assert isinstance(final, EditedMessage)
    assert final.keyboard is None
    assert "yetkazildi" in final.text


async def test_problem_tap_shows_four_reasons_and_reason_fails_delivery(committed, crew):
    unit_of_work, store_id, order_id, view, messenger = await assigned(committed, crew)
    await run(unit_of_work, "picked_up", view.delivery.id, crew["ali"])
    await run_cards(unit_of_work, store_id, messenger)
    _delivered, problem = buttons(messenger.outbox[-1])
    await tap(unit_of_work, store_id, messenger, ALI_TG, problem.callback)
    menu = [m for m in messenger.outbox if isinstance(m, EditedMessage)][-1]
    assert [b.text for b in buttons(menu)] == [
        "Javob bermadi",
        "Manzil noto\u2018g\u2018ri",
        "Rad etdi",
        "Boshqa",
        "Orqaga",
    ]
    await tap(unit_of_work, store_id, messenger, ALI_TG, buttons(menu)[2].callback)
    row = await delivery_row(unit_of_work, view.delivery.id)
    assert (row.status, row.problem_reason) == ("failed", "refused")
    assert await order_status(unit_of_work, order_id) == "delivery_failed"
    await run_cards(unit_of_work, store_id, messenger)
    assert messenger.outbox[-1].keyboard is None


async def test_another_couriers_tap_leaves_the_callback_usable(committed, crew):
    unit_of_work, store_id, _order_id, view, messenger = await assigned(committed, crew)
    async with unit_of_work() as session:
        from app.infra.db.models import UserRow

        (await session.get(UserRow, crew["sam"].user_id)).telegram_id = SAM_TG
    [pickup] = buttons(messenger.sent()[0])
    reply = await tap(unit_of_work, store_id, messenger, SAM_TG, pickup.callback)
    assert reply.text == "Allaqachon bajarilgan"
    assert (await delivery_row(unit_of_work, view.delivery.id)).status == "assigned"
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, pickup.callback)
    assert reply.text == "Qabul qilindi"
    assert (await delivery_row(unit_of_work, view.delivery.id)).status == "picked_up"


async def test_refused_tap_rolls_back_and_leaves_callback_usable(committed, crew):
    unit_of_work, store_id, _order_id, view, messenger = await assigned(committed, crew)
    await run(unit_of_work, "picked_up", view.delivery.id, crew["ali"])
    await run_cards(unit_of_work, store_id, messenger)
    delivered, _problem = buttons(messenger.outbox[-1])
    async with unit_of_work() as session:
        await session.execute(
            DeliveryRow.__table__.update()
            .where(DeliveryRow.id == view.delivery.id)
            .values(status="assigned")
        )
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, delivered.callback)
    assert reply.text == "Allaqachon bajarilgan"
    async with unit_of_work() as session:
        await session.execute(
            DeliveryRow.__table__.update()
            .where(DeliveryRow.id == view.delivery.id)
            .values(status="picked_up")
        )
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, delivered.callback)
    assert reply.text == "Qabul qilindi"


async def test_reassigned_card_says_given_to_another_courier(committed, crew):
    unit_of_work, store_id, order_id, _view, messenger = await assigned(committed, crew)
    await run(unit_of_work, "assign", order_id, crew["sam"].user_id, crew["oper"])
    await run_cards(unit_of_work, store_id, messenger)
    edits = [m for m in messenger.outbox if isinstance(m, EditedMessage)]
    assert len(edits) == 1
    assert edits[0].chat_id == ALI_TG
    assert edits[0].keyboard is None
    assert "boshqa kuryerga berildi" in edits[0].text
    assert len(messenger.sent()) == 1


async def test_courier_without_telegram_gets_no_messages(committed, crew):
    _uow, _store, _order, _view, messenger = await assigned(committed, crew, "sam")
    assert messenger.outbox == []


async def test_worker_handlers_route_courier_card_to_the_real_job(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    messenger = FakeMessenger()
    handler = worker_handlers(clock, messenger)[COURIER_CARD]
    await run_cards(unit_of_work, store_id, messenger, handler)
    assert [type(m).__name__ for m in messenger.outbox] == ["SentLocation", "SentMessage"]


async def test_russian_courier_gets_russian_card(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    async with unit_of_work() as session:
        from app.infra.db.models import UserRow

        (await session.get(UserRow, crew["ali"].user_id)).locale = "ru"
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    messenger = FakeMessenger()
    await run_cards(unit_of_work, store_id, messenger)
    card = messenger.sent()[0]
    assert "\u0417\u0430к\u0430\u0437 №" in card.text
    assert [b.text for b in buttons(card)] == ["\u0417\u0430\u0431\u0440\u0430л"]


async def test_back_row_restores_the_picked_up_buttons(committed, crew):
    unit_of_work, store_id, _order_id, view, messenger = await assigned(committed, crew)
    await run(unit_of_work, "picked_up", view.delivery.id, crew["ali"])
    await run_cards(unit_of_work, store_id, messenger)
    _delivered, problem = buttons(messenger.outbox[-1])
    await tap(unit_of_work, store_id, messenger, ALI_TG, problem.callback)
    menu = [m for m in messenger.outbox if isinstance(m, EditedMessage)][-1]
    back = buttons(menu)[-1]
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, back.callback)
    assert reply.text == "Qabul qilindi"
    restored = [m for m in messenger.outbox if isinstance(m, EditedMessage)][-1]
    assert [b.text for b in buttons(restored)] == ["Yetkazdim", "Muammo"]
    assert (await delivery_row(unit_of_work, view.delivery.id)).status == "picked_up"


async def test_unknown_callback_answers_expired_text_pointing_to_the_page(committed, crew):
    unit_of_work, store_id, _order_id, _view, messenger = await assigned(committed, crew)
    reply = await tap(unit_of_work, store_id, messenger, ALI_TG, "crr:unknown123")
    assert "/staff/courier" in reply.text


async def test_courier_buttons_outlive_the_24_hour_callback_limit(committed, crew):
    unit_of_work, store_id, order_id, _view, messenger = await assigned(committed, crew)
    [pickup] = buttons(messenger.sent()[0])
    original = clock.at
    clock.advance(timedelta(days=3))
    try:
        reply = await tap(unit_of_work, store_id, messenger, ALI_TG, pickup.callback)
    finally:
        clock.at = original
    assert reply.text == "Qabul qilindi"
    assert await order_status(unit_of_work, order_id) == "out_for_delivery"


async def test_picked_up_delivery_without_a_stored_card_gets_a_fresh_one(committed, crew):
    unit_of_work, store_id, _order_id, view, messenger = await assigned(committed, crew, "sam")
    assert messenger.outbox == []
    await run(unit_of_work, "picked_up", view.delivery.id, crew["sam"])
    async with unit_of_work() as session:
        await session.execute(
            update(UserRow).where(UserRow.id == crew["sam"].user_id).values(telegram_id=SAM_TG)
        )
    await run_cards(unit_of_work, store_id, messenger)
    location, card = messenger.outbox
    assert isinstance(location, SentLocation)
    assert [b.text for b in buttons(card)] == ["Yetkazdim", "Muammo"]
    row = await delivery_row(unit_of_work, view.delivery.id)
    assert (row.telegram_chat_id, row.telegram_message_id) == (SAM_TG, 1002)


async def test_rejected_location_still_sends_the_card(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    messenger = FakeMessenger()
    messenger.location_fail_with = MessageRejected("bad location")
    await run_cards(unit_of_work, store_id, messenger)
    [card] = messenger.outbox
    assert [b.text for b in buttons(card)] == ["Olib ketdim"]
    row = await delivery_row(unit_of_work, view.delivery.id)
    assert row.telegram_message_id == 1001


async def test_cancelled_order_edits_the_card_to_the_cancelled_outcome(committed, crew):
    unit_of_work, store_id, order_id, view, messenger = await assigned(committed, crew)
    async with unit_of_work() as session:
        await build_status(session).override(
            order_id, OrderStatus.CANCELLED, "Customer left", crew["oper"]
        )
    await run_cards(unit_of_work, store_id, messenger)
    final = messenger.outbox[-1]
    assert isinstance(final, EditedMessage)
    assert final.keyboard is None
    assert (await delivery_row(unit_of_work, view.delivery.id)).status == "cancelled"


async def test_failed_order_reassigned_then_picked_up_in_the_bot_redispatches(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await failed_once(unit_of_work, customer, crew)
    messenger = FakeMessenger()
    await run_cards(unit_of_work, store_id, messenger)
    second = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    await run_cards(unit_of_work, store_id, messenger)
    assert await order_status(unit_of_work, order_id) == "delivery_failed"
    [pickup] = buttons(messenger.sent()[-1])
    await tap(unit_of_work, store_id, messenger, ALI_TG, pickup.callback)
    assert await order_status(unit_of_work, order_id) == "out_for_delivery"
    assert (await delivery_row(unit_of_work, second.delivery.id)).status == "picked_up"
