import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.clock import FixedClock
from app.core.orders.machine import Actor
from app.core.orders.status import OrderActor
from app.core.payments.click import ClickTransaction
from app.infra.accounts import flags_service_factory
from app.infra.click.fake import ClickSimulator
from app.infra.db.models import AuditLogRow, ClickTransactionRow, PaymentRow
from app.infra.db.repos.click import SqlClickRepo
from app.infra.payments import click_callbacks_factory, payment_service_factory
from tests.integration.test_f209_orders_db import committed, place

committed = committed
cclock = FixedClock(datetime(2026, 12, 4, 10, 0, tzinfo=UTC))
callbacks = click_callbacks_factory(cclock)
SECRET = "s3cret"
SERVICE = "12345"


@pytest.fixture
async def click(committed, env_shop, monkeypatch):
    unit_of_work, store_id, _product, ali, _zara = committed
    monkeypatch.setenv("CLICK_SECRET_KEY", SECRET)
    monkeypatch.setenv("CLICK_SERVICE_ID", SERVICE)
    monkeypatch.setenv("CLICK_MERCHANT_ID", "777")
    async with unit_of_work() as session:
        await flags_service_factory(cclock)(session).set("pay.click", True, store_id)
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET payment_method = 'click' WHERE id = :i"), {"i": order_id}
        )
        total = await session.scalar(
            text("SELECT total FROM orders WHERE id = :i"), {"i": order_id}
        )
    yield unit_of_work, store_id, order_id, total, ClickSimulator(SERVICE, SECRET)
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM click_transactions WHERE store_id = :s"), {"s": store_id}
        )
        await session.execute(
            text("DELETE FROM feature_flags WHERE store_id = :s"), {"s": store_id}
        )


async def call(unit_of_work, action, form):
    async with unit_of_work() as session:
        return await getattr(callbacks(session), action)(form)


async def click_payments(unit_of_work, store_id, order_id):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(PaymentRow).where(
                    PaymentRow.store_id == store_id,
                    PaymentRow.order_id == order_id,
                    PaymentRow.method == "click",
                )
            )
        )


async def order_paid(unit_of_work, order_id):
    async with unit_of_work() as session:
        return (
            await session.execute(
                text("SELECT payment_status, amount_paid FROM orders WHERE id = :i"),
                {"i": order_id},
            )
        ).one()


async def prepared(unit_of_work, sim, order_id, total):
    click_id = sim.next_click_id()
    answer = await call(unit_of_work, "prepare", sim.prepare(click_id, order_id, str(total)))
    assert answer["error"] == 0, answer
    return click_id, answer["merchant_prepare_id"]


async def test_prepare_then_complete_records_one_click_payment_and_marks_order_paid(click):
    unit_of_work, store_id, order_id, total, sim = click
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    form = sim.complete(click_id, order_id, f"{total}.00", prepare_id)
    answer = await call(unit_of_work, "complete", form)
    assert answer == {
        "click_trans_id": click_id,
        "merchant_trans_id": order_id,
        "merchant_confirm_id": prepare_id,
        "error": 0,
        "error_note": "Success",
    }
    assert await order_paid(unit_of_work, order_id) == ("paid", total)
    payments = await click_payments(unit_of_work, store_id, order_id)
    assert [(p.amount, p.received_by) for p in payments] == [(total, None)]
    async with unit_of_work() as session:
        actions = set(
            await session.scalars(
                select(AuditLogRow.action).where(
                    AuditLogRow.store_id == store_id,
                    AuditLogRow.entity_id.in_([order_id, payments[0].id]),
                )
            )
        )
    assert {"payment.click_prepared", "payment.received"} <= actions


async def test_repeated_prepare_and_complete_answer_the_same_and_create_no_second_payment(click):
    unit_of_work, store_id, order_id, total, sim = click
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    again = await call(unit_of_work, "prepare", sim.prepare(click_id, order_id, str(total)))
    assert (again["error"], again["merchant_prepare_id"]) == (0, prepare_id)
    form = sim.complete(click_id, order_id, str(total), prepare_id)
    first = await call(unit_of_work, "complete", form)
    second = await call(unit_of_work, "complete", form)
    assert first == second
    assert len(await click_payments(unit_of_work, store_id, order_id)) == 1
    after = await call(unit_of_work, "prepare", sim.prepare(click_id, order_id, str(total)))
    assert after["error"] == -4


async def test_concurrent_completes_create_exactly_one_payment(click):
    unit_of_work, store_id, order_id, total, sim = click
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    form = sim.complete(click_id, order_id, str(total), prepare_id)
    answers = await asyncio.gather(*(call(unit_of_work, "complete", form) for _ in range(4)))
    assert {a["error"] for a in answers} == {0}
    assert len(await click_payments(unit_of_work, store_id, order_id)) == 1


async def test_second_click_transaction_for_a_paid_order_is_refused_already_paid(click):
    unit_of_work, _store_id, order_id, total, sim = click
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    await call(unit_of_work, "complete", sim.complete(click_id, order_id, str(total), prepare_id))
    other = await call(
        unit_of_work, "prepare", sim.prepare(sim.next_click_id(), order_id, str(total))
    )
    assert other["error"] == -4


async def test_amount_mismatch_and_fractional_amount_are_refused_with_minus_two(click):
    unit_of_work, store_id, order_id, total, sim = click
    for amount in (str(total - 1), f"{total}.50", "abc"):
        answer = await call(
            unit_of_work, "prepare", sim.prepare(sim.next_click_id(), order_id, amount)
        )
        assert answer["error"] == -2, amount
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(ClickTransactionRow).where(ClickTransactionRow.store_id == store_id)
        )
        assert list(rows) == []


async def test_bad_sign_unknown_order_and_unknown_prepare_id_are_refused(click):
    unit_of_work, _store_id, order_id, total, sim = click
    bad = sim.prepare(sim.next_click_id(), order_id, str(total), secret_key="wrong")
    assert (await call(unit_of_work, "prepare", bad))["error"] == -1
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    wrong = sim.complete(click_id, order_id, str(total), prepare_id + 1000)
    assert (await call(unit_of_work, "complete", wrong))["error"] == -6
    swapped = sim.prepare(sim.next_click_id(), order_id, str(total))
    swapped["action"] = "1"
    assert (await call(unit_of_work, "prepare", swapped))["error"] == -1
    no_fields = {"click_trans_id": "1"}
    assert (await call(unit_of_work, "prepare", no_fields))["error"] == -8


async def test_complete_with_click_error_cancels_and_later_complete_is_cancelled(click):
    unit_of_work, store_id, order_id, total, sim = click
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    failed = sim.complete(click_id, order_id, str(total), prepare_id, error=-5017)
    assert (await call(unit_of_work, "complete", failed))["error"] == -9
    ok = sim.complete(click_id, order_id, str(total), prepare_id)
    assert (await call(unit_of_work, "complete", ok))["error"] == -9
    assert (await call(unit_of_work, "prepare", sim.prepare(click_id, order_id, str(total))))[
        "error"
    ] == -9
    assert await click_payments(unit_of_work, store_id, order_id) == []
    assert (await order_paid(unit_of_work, order_id))[0] == "unpaid"


async def test_cancelled_order_is_refused_and_its_prepared_transaction_cancelled(click):
    unit_of_work, store_id, order_id, total, sim = click
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET status = 'cancelled' WHERE id = :i"), {"i": order_id}
        )
    answer = await call(
        unit_of_work, "complete", sim.complete(click_id, order_id, str(total), prepare_id)
    )
    assert answer["error"] == -9
    other = await call(
        unit_of_work, "prepare", sim.prepare(sim.next_click_id(), order_id, str(total))
    )
    assert other["error"] == -9
    assert await click_payments(unit_of_work, store_id, order_id) == []


async def test_flag_off_or_missing_secret_answers_minus_eight_without_writing(click, monkeypatch):
    unit_of_work, store_id, order_id, total, sim = click
    async with unit_of_work() as session:
        await flags_service_factory(cclock)(session).set("pay.click", False, store_id)
    form = sim.prepare(sim.next_click_id(), order_id, str(total))
    assert (await call(unit_of_work, "prepare", form))["error"] == -8
    async with unit_of_work() as session:
        await flags_service_factory(cclock)(session).set("pay.click", True, store_id)
    monkeypatch.delenv("CLICK_SECRET_KEY")
    assert (await call(unit_of_work, "prepare", form))["error"] == -8
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(ClickTransactionRow).where(ClickTransactionRow.store_id == store_id)
        )
        assert list(rows) == []


async def add_twice(unit_of_work, transaction):
    async with unit_of_work() as session:
        repo = SqlClickRepo(session)
        await repo.add(transaction)
        await repo.add(ClickTransaction(**{**transaction.__dict__, "id": None}))


async def test_click_trans_id_is_unique_in_the_database(click):
    unit_of_work, store_id, order_id, total, sim = click
    row = ClickTransaction(None, store_id, order_id, sim.next_click_id(), None, total, "prepared")
    with pytest.raises(IntegrityError):
        await add_twice(unit_of_work, row)


async def click_rows(unit_of_work, store_id):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(ClickTransactionRow).where(ClickTransactionRow.store_id == store_id)
        )
        return sorted((r.id, r.status, r.payment_id) for r in rows)


async def test_forged_complete_with_valid_prepare_id_but_bad_sign_changes_nothing(click):
    unit_of_work, store_id, order_id, total, sim = click
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    before = await click_rows(unit_of_work, store_id)
    forged = sim.complete(click_id, order_id, str(total), prepare_id, secret_key="forged")
    assert (await call(unit_of_work, "complete", forged))["error"] == -1
    assert await click_payments(unit_of_work, store_id, order_id) == []
    assert await click_rows(unit_of_work, store_id) == before == [(prepare_id, "prepared", None)]


async def test_tampered_amount_with_the_original_sign_is_refused_and_writes_nothing(click):
    unit_of_work, store_id, order_id, total, sim = click
    tampered = sim.prepare(sim.next_click_id(), order_id, str(total))
    tampered["amount"] = "1"
    assert (await call(unit_of_work, "prepare", tampered))["error"] == -1
    assert await click_rows(unit_of_work, store_id) == []
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    before = await click_rows(unit_of_work, store_id)
    complete = sim.complete(click_id, order_id, str(total), prepare_id)
    complete["amount"] = str(total + 1)
    assert (await call(unit_of_work, "complete", complete))["error"] == -1
    assert await click_payments(unit_of_work, store_id, order_id) == []
    assert await click_rows(unit_of_work, store_id) == before


async def test_refund_of_a_cancelled_click_order_can_be_recorded_with_method_click(click):
    unit_of_work, store_id, order_id, total, sim = click
    click_id, prepare_id = await prepared(unit_of_work, sim, order_id, total)
    await call(unit_of_work, "complete", sim.complete(click_id, order_id, str(total), prepare_id))
    async with unit_of_work() as session:
        operator = await session.scalar(
            text("SELECT customer_id FROM orders WHERE id = :i"), {"i": order_id}
        )
        await session.execute(
            text("UPDATE orders SET status = 'cancelled' WHERE id = :i"), {"i": order_id}
        )
    actor = OrderActor(store_id, str(operator), frozenset({Actor.OPERATOR}))
    async with unit_of_work() as session:
        view = await payment_service_factory(cclock)(session).record_refund(
            order_id, total, "click", "Click refund", actor
        )
    assert (view.payment.method, view.payment.kind, view.payment.amount) == (
        "click",
        "refund",
        total,
    )
    assert (await order_paid(unit_of_work, order_id))[1] == 0
