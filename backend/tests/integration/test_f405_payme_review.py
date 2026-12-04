import asyncio
import logging
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.core.clock import FixedClock
from app.core.payments.payme import TIMEOUT_MS
from app.infra.db.repos.payme import SqlPaymeRepo
from app.infra.payments import payme_callbacks_factory
from tests.integration.test_f209_orders_db import committed
from tests.integration.test_f405_payme_api import http, rpc
from tests.integration.test_f405_payme_db import call, payme, payme_payments, pclock, strip_id

committed = committed
payme = payme
http = http


async def order_state(unit_of_work, order_id):
    async with unit_of_work() as session:
        row = (
            await session.execute(
                text("SELECT amount_paid, payment_status FROM orders WHERE id = :i"),
                {"i": order_id},
            )
        ).one()
    return row.amount_paid, row.payment_status


async def staff_refund(unit_of_work, store_id, order_id, amount):
    async with unit_of_work() as session:
        built = payme_callbacks_factory(pclock)(session)
        order = await built.orders.lock(store_id, order_id)
        await built.payments.record_payme_refund(order, amount, "staff")


async def performed(unit_of_work, sim, order_id, total):
    pid = sim.next_payme_id()
    await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    answer = await call(unit_of_work, sim, sim.perform(pid))
    assert answer["result"]["state"] == 2
    return pid


@pytest.fixture
def main_store(payme, monkeypatch):
    _u, store_id, _o, _t, _sim = payme

    async def resolve(self, order_id, payme_id=None):
        return store_id

    monkeypatch.setattr(SqlPaymeRepo, "resolve_store", resolve)
    return payme


async def test_normal_cancel_after_perform_refunds_and_leaves_order_unpaid(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = await performed(unit_of_work, sim, order_id, total)
    assert await order_state(unit_of_work, order_id) == (total, "paid")
    answer = await call(unit_of_work, sim, sim.cancel(pid, 5))
    assert answer["result"]["state"] == -2
    assert await order_state(unit_of_work, order_id) == (0, "unpaid")
    refunds = [p.amount for p in await payme_payments(unit_of_work, store_id, order_id)]
    assert sorted(refunds) == [total, total]


async def test_cancel_after_full_staff_refund_moves_to_minus_two_without_a_second_refund(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = await performed(unit_of_work, sim, order_id, total)
    await staff_refund(unit_of_work, store_id, order_id, total)
    first = await call(unit_of_work, sim, sim.cancel(pid, 5))
    again = await call(unit_of_work, sim, sim.cancel(pid, 5))
    assert first["result"]["state"] == -2
    assert strip_id(first) == strip_id(again)
    assert await order_state(unit_of_work, order_id) == (0, "unpaid")
    kinds = sorted(p.kind for p in await payme_payments(unit_of_work, store_id, order_id))
    assert kinds == ["payment", "refund"]


async def test_cancel_after_partial_staff_refund_refunds_only_the_remainder(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = await performed(unit_of_work, sim, order_id, total)
    part = total // 3
    await staff_refund(unit_of_work, store_id, order_id, part)
    answer = await call(unit_of_work, sim, sim.cancel(pid, 5))
    assert answer["result"]["state"] == -2
    assert await order_state(unit_of_work, order_id) == (0, "unpaid")
    refunds = sorted(
        p.amount
        for p in await payme_payments(unit_of_work, store_id, order_id)
        if p.kind == "refund"
    )
    assert refunds == sorted([part, total - part])


async def test_concurrent_cancels_at_state_two_record_one_refund(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = await performed(unit_of_work, sim, order_id, total)
    answers = await asyncio.gather(*(call(unit_of_work, sim, sim.cancel(pid, 5)) for _ in range(4)))
    assert {a["result"]["state"] for a in answers} == {-2}
    kinds = sorted(p.kind for p in await payme_payments(unit_of_work, store_id, order_id))
    assert kinds == ["payment", "refund"]
    assert await order_state(unit_of_work, order_id) == (0, "unpaid")


async def test_concurrent_creates_with_different_ids_leave_exactly_one_waiting(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    ids = [sim.next_payme_id() for _ in range(4)]
    answers = await asyncio.gather(
        *(call(unit_of_work, sim, sim.create(pid, order_id, total * 100)) for pid in ids)
    )
    assert sorted(
        a["result"]["state"] if "result" in a else a["error"]["code"] for a in answers
    ) == [
        -31008,
        -31008,
        -31008,
        1,
    ]
    async with unit_of_work() as session:
        count = await session.scalar(
            text("SELECT count(*) FROM payme_transactions WHERE store_id = :s AND order_id = :o"),
            {"s": store_id, "o": order_id},
        )
    assert count == 1


async def test_concurrent_creates_with_the_same_id_answer_identically_with_one_row(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = sim.next_payme_id()
    answers = await asyncio.gather(
        *(call(unit_of_work, sim, sim.create(pid, order_id, total * 100)) for _ in range(4))
    )
    assert all(strip_id(a) == strip_id(answers[0]) for a in answers)
    assert answers[0]["result"]["state"] == 1
    async with unit_of_work() as session:
        count = await session.scalar(
            text("SELECT count(*) FROM payme_transactions WHERE store_id = :s AND payme_id = :p"),
            {"s": store_id, "p": pid},
        )
    assert count == 1


async def test_create_times_out_a_stale_waiting_transaction_and_starts_a_new_one(payme):
    unit_of_work, _store_id, order_id, total, sim = payme
    old = sim.next_payme_id()
    await call(unit_of_work, sim, sim.create(old, order_id, total * 100))
    later = FixedClock(pclock.now() + timedelta(milliseconds=TIMEOUT_MS + 1))
    fresh = await call(
        unit_of_work, sim, sim.create(sim.next_payme_id(), order_id, total * 100), clock=later
    )
    assert fresh["result"]["state"] == 1
    checked = await call(unit_of_work, sim, sim.check(old), clock=later)
    assert (checked["result"]["state"], checked["result"]["reason"]) == (-1, 4)


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE orders SET status = 'cancelled' WHERE id = :i",
        "UPDATE orders SET total = total + 1 WHERE id = :i",
        "UPDATE orders SET payment_method = 'cash' WHERE id = :i",
    ],
)
async def test_perform_on_changed_order_is_refused_31008_without_payment(payme, change):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = sim.next_payme_id()
    await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    async with unit_of_work() as session:
        await session.execute(text(change), {"i": order_id})
    answer = await call(unit_of_work, sim, sim.perform(pid))
    assert answer["error"]["code"] == -31008
    assert await payme_payments(unit_of_work, store_id, order_id) == []


async def test_perform_exactly_at_the_12_hour_boundary_is_still_allowed(payme):
    unit_of_work, store_id, order_id, total, sim = payme
    pid = sim.next_payme_id()
    await call(unit_of_work, sim, sim.create(pid, order_id, total * 100))
    boundary = FixedClock(pclock.now() + timedelta(milliseconds=43_200_000))
    answer = await call(unit_of_work, sim, sim.perform(pid), clock=boundary)
    assert answer["result"]["state"] == 2
    assert len(await payme_payments(unit_of_work, store_id, order_id)) == 1


@pytest.mark.parametrize("method", ["perform", "check"])
async def test_unknown_payme_id_answers_31003(main_store, method):
    unit_of_work, _s, _o, _t, sim = main_store
    answer = await call(unit_of_work, sim, getattr(sim, method)("f" * 24))
    assert answer["error"]["code"] == -31003


async def test_unknown_payme_id_on_cancel_answers_31003(main_store):
    unit_of_work, _s, _o, _t, sim = main_store
    answer = await call(unit_of_work, sim, sim.cancel("f" * 24, 3))
    assert answer["error"]["code"] == -31003


async def test_get_statement_over_http_returns_items_and_an_empty_range(main_store, http):
    _unit_of_work, _s, order_id, total, sim = main_store
    pid = sim.next_payme_id()
    await rpc(http, sim, sim.create(pid, order_id, total * 100))
    found = await rpc(http, sim, sim.statement(sim.time - 1, sim.time + 1))
    assert found.status_code == 200
    assert [t["id"] for t in found.json()["result"]["transactions"]] == [pid]
    empty = await rpc(http, sim, sim.statement(sim.time + 10, sim.time + 20))
    assert empty.json()["result"] == {"transactions": []}


async def test_get_statement_logs_a_warning_when_the_cap_truncates(payme, monkeypatch, caplog):
    unit_of_work, store_id, order_id, total, sim = payme
    monkeypatch.setattr("app.core.payments.payme.STATEMENT_CAP", 1)
    for offset in (1, 2):
        pid = sim.next_payme_id()
        await call(unit_of_work, sim, sim.create(pid, order_id, total * 100, sim.time + offset))
        await call(unit_of_work, sim, sim.cancel(pid, 3))
    with caplog.at_level(logging.WARNING, logger="app.core.payments.payme"):
        async with unit_of_work() as session:
            built = payme_callbacks_factory(pclock)(session)
            await built.statement(store_id, {"from": sim.time, "to": sim.time + 5})
    assert any("capped" in r.getMessage() for r in caplog.records)


async def test_non_ascii_authorization_header_answers_200_with_32504(payme, http):
    _u, _s, order_id, total, sim = payme
    answer = await http.post(
        "/api/payme",
        json=sim.check_perform(order_id, total * 100),
        headers={"Authorization": b"Basic \xe9\xe9\xe9"},
    )
    assert (answer.status_code, answer.json()["error"]["code"]) == (200, -32504)


async def test_deeply_nested_json_answers_200_with_32700(payme, http):
    _u, _s, _o, _t, sim = payme
    answer = await http.post(
        "/api/payme", content=b"[" * 15_000, headers={"Authorization": sim.authorization()}
    )
    assert (answer.status_code, answer.json()["error"]["code"]) == (200, -32700)


async def test_missing_authorization_answers_32504_before_any_store_lookup(payme, monkeypatch):
    unit_of_work, _s, order_id, total, sim = payme
    looked_up = []

    async def resolve(self, order_id, payme_id=None):
        looked_up.append(order_id)
        return None

    monkeypatch.setattr(SqlPaymeRepo, "resolve_store", resolve)
    async with unit_of_work() as session:
        built = payme_callbacks_factory(pclock)(session)
        for header in (None, "Basic !!!", "Bearer x"):
            answer = await built.handle(sim.check_perform(order_id, total * 100), header)
            assert answer["error"]["code"] == -32504
    assert looked_up == []
