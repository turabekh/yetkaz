import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.clock import FixedClock
from app.core.payments.payme import PaymeTransaction
from app.infra.accounts import flags_service_factory
from app.infra.db.models import PaymentRow
from app.infra.db.repos.payme import SqlPaymeRepo
from app.infra.payme.fake import PaymeSimulator
from app.infra.payments import payme_callbacks_factory
from tests.integration.test_f209_orders_db import committed, place

committed = committed
pclock = FixedClock(datetime(2026, 12, 5, 10, 0, tzinfo=UTC))
LOGIN = "Paycom"
KEY = "test-key"


@pytest.fixture
async def payme(committed, env_shop, monkeypatch):
    unit_of_work, store_id, _product, ali, _zara = committed
    monkeypatch.setenv("PAYME_LOGIN", LOGIN)
    monkeypatch.setenv("PAYME_SECRET_KEY", KEY)
    async with unit_of_work() as session:
        await flags_service_factory(pclock)(session).set("pay.payme", True, store_id)
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET payment_method = 'payme' WHERE id = :i"), {"i": order_id}
        )
        total = await session.scalar(
            text("SELECT total FROM orders WHERE id = :i"), {"i": order_id}
        )
    yield unit_of_work, store_id, order_id, total, PaymeSimulator(LOGIN, KEY)
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM payme_transactions WHERE store_id = :s"), {"s": store_id}
        )
        await session.execute(
            text("DELETE FROM feature_flags WHERE store_id = :s"), {"s": store_id}
        )


async def call(unit_of_work, sim, body, clock=pclock, key=None):
    async with unit_of_work() as session:
        built = payme_callbacks_factory(clock)(session)
        return await built.handle(body, sim.authorization(key))


async def payme_payments(unit_of_work, store_id, order_id):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(PaymentRow).where(
                    PaymentRow.store_id == store_id,
                    PaymentRow.order_id == order_id,
                    PaymentRow.method == "payme",
                )
            )
        )


def strip_id(answer):
    return {k: v for k, v in answer.items() if k != "id"}


async def test_check_create_perform_records_one_payme_payment_of_amount_over_100(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    check = await call(unit_of_work, sim, sim.check_perform(order_id, total * 100))
    assert check["result"] == {"allow": True}
    pid = sim.next_payme_id()
    created = await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    assert created["result"]["state"] == 1
    performed = await call(unit_of_work, sim, sim.perform(pid))
    assert performed["result"]["state"] == 2
    payments = await payme_payments(unit_of_work, store_id, order_id)
    assert [(p.amount, p.kind) for p in payments] == [(total, "payment")]


async def test_repeated_create_perform_cancel_answer_identically_and_pay_once(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = sim.next_payme_id()
    first = await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    again = await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    assert strip_id(first) == strip_id(again)
    p1 = await call(unit_of_work, sim, sim.perform(pid))
    p2 = await call(unit_of_work, sim, sim.perform(pid))
    assert strip_id(p1) == strip_id(p2)
    c1 = await call(unit_of_work, sim, sim.cancel(pid, 5))
    c2 = await call(unit_of_work, sim, sim.cancel(pid, 5))
    assert strip_id(c1) == strip_id(c2)
    assert c1["result"]["state"] == -2
    kinds = sorted(p.kind for p in await payme_payments(unit_of_work, store_id, order_id))
    assert kinds == ["payment", "refund"]


async def test_concurrent_perform_creates_exactly_one_payment(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = sim.next_payme_id()
    await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    answers = await asyncio.gather(*(call(unit_of_work, sim, sim.perform(pid)) for _ in range(4)))
    assert {a["result"]["perform_time"] for a in answers} == {answers[0]["result"]["perform_time"]}
    assert len(await payme_payments(unit_of_work, store_id, order_id)) == 1


async def test_second_transaction_while_one_is_active_is_refused_31008(payme):
    unit_of_work, _store_id, order_id, total, sim = payme
    await call(unit_of_work, sim, sim.create(sim.next_payme_id(), order_id, total * 100))
    second = await call(unit_of_work, sim, sim.create(sim.next_payme_id(), order_id, total * 100))
    assert second["error"]["code"] == -31008


async def test_wrong_amount_and_non_payme_order_are_refused(payme):
    unit_of_work, _store_id, order_id, total, sim = payme
    wrong = await call(unit_of_work, sim, sim.check_perform(order_id, total * 100 + 1))
    assert wrong["error"]["code"] == -31001
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET payment_method = 'cash' WHERE id = :i"), {"i": order_id}
        )
    cash_order = order_id
    unknown = await call(unit_of_work, sim, sim.check_perform(cash_order, total * 100))
    assert unknown["error"] == {**unknown["error"], "code": -31050, "data": "order_id"}


async def test_perform_after_12_hours_cancels_with_reason_4_and_refuses_31008(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = sim.next_payme_id()
    await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    later = FixedClock(pclock.now() + timedelta(hours=12, seconds=1))
    answer = await call(unit_of_work, sim, sim.perform(pid), clock=later)
    assert answer["error"]["code"] == -31008
    checked = await call(unit_of_work, sim, sim.check(pid), clock=later)
    assert (checked["result"]["state"], checked["result"]["reason"]) == (-1, 4)
    assert await payme_payments(unit_of_work, store_id, order_id) == []


async def test_cancel_before_perform_is_minus_one_and_delivered_order_refuses_31007(payme):
    unit_of_work, _store_id, order_id, total, sim = payme
    pid = sim.next_payme_id()
    await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    cancelled = await call(unit_of_work, sim, sim.cancel(pid, 3))
    assert cancelled["result"]["state"] == -1
    pid2 = sim.next_payme_id()
    await call(unit_of_work, sim, sim.create(pid2, order_id, total * 100))
    await call(unit_of_work, sim, sim.perform(pid2))
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET status = 'delivered' WHERE id = :i"), {"i": order_id}
        )
    refused = await call(unit_of_work, sim, sim.cancel(pid2, 5))
    assert refused["error"]["code"] == -31007


async def test_get_statement_returns_range_inclusive_in_ascending_time(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    ids = [sim.next_payme_id() for _ in range(3)]
    for offset, pid in zip((200, 100, 300), ids, strict=True):
        await call(unit_of_work, sim, sim.create(pid, order_id, total * 100, sim.time + offset))
        await call(unit_of_work, sim, sim.cancel(pid, 3))
    async with unit_of_work() as session:
        built = payme_callbacks_factory(pclock)(session)
        result = await built.statement(store_id, {"from": sim.time + 100, "to": sim.time + 200})
    assert [t["id"] for t in result["transactions"]] == [ids[1], ids[0]]


async def test_wrong_key_or_flag_off_answers_32504_without_writing(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = sim.next_payme_id()
    bad = await call(unit_of_work, sim, sim.create(pid, order_id, total * 100), key="wrong")
    assert bad["error"]["code"] == -32504
    async with unit_of_work() as session:
        await flags_service_factory(pclock)(session).set("pay.payme", False, store_id)
    off = await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    assert off["error"]["code"] == -32504
    async with unit_of_work() as session:
        count = await session.scalar(
            text("SELECT count(*) FROM payme_transactions WHERE store_id = :s"), {"s": store_id}
        )
    assert count == 0


async def test_payme_id_is_unique_in_the_database_through_the_repo(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = sim.next_payme_id()

    def row():
        return PaymeTransaction(None, store_id, order_id, pid, 1, total * 100, 1, None, 1)

    async with unit_of_work() as session:
        await SqlPaymeRepo(session).add(row())
    with pytest.raises(IntegrityError):
        async with unit_of_work() as session:
            await SqlPaymeRepo(session).add(row())
    async with unit_of_work() as session:
        count = await session.scalar(
            text("SELECT count(*) FROM payme_transactions WHERE store_id = :s AND payme_id = :p"),
            {"s": store_id, "p": pid},
        )
    assert count == 1
