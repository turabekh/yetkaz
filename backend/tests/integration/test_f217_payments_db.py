import asyncio
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError

from app.core.clock import FixedClock
from app.core.fulfilment.packing import amount_to_collect
from app.core.ids import new_id
from app.core.orders.machine import Actor
from app.core.orders.payment_due import overpaid
from app.core.orders.placement import OrderStatus
from app.core.orders.status import OrderActor
from app.core.payments.entities import Payment
from app.core.payments.errors import (
    CashCourierInvalid,
    CashDayInvalid,
    CashHandoverLocked,
    PaymentAlreadyPaid,
    PaymentAlreadyVoided,
    PaymentAmountMismatch,
    PaymentForbidden,
    PaymentInvalid,
    PaymentNotTransfer,
    PaymentOrderCancelled,
    PaymentVoidNotAllowed,
)
from app.infra.couriers import delivery_service_factory
from app.infra.db.models import AuditLogRow, CashHandoverRow, PaymentRow
from app.infra.db.repos.payments import SqlPaymentRepo
from app.infra.payments import payment_service_factory
from app.infra.picking import picking_service_factory
from tests.integration.test_f209_orders_db import adjust, committed, place
from tests.integration.test_f216_courier_flow_db import build_status, crew

committed = committed
crew = crew
pclock = FixedClock(datetime(2026, 3, 10, 18, 30, tzinfo=UTC))
pay = payment_service_factory(pclock)
deliver = delivery_service_factory(pclock)


@pytest.fixture
async def money(committed, crew):
    unit_of_work, store_id, product_id, *_ = committed
    pclock.at = datetime(2026, 3, 10, 18, 30, tzinfo=UTC)
    async with unit_of_work() as session:
        await adjust(session).adjust(store_id, None, product_id, "10", "opening")
    yield committed, crew
    async with unit_of_work() as session:
        await session.execute(delete(PaymentRow).where(PaymentRow.store_id == store_id))
        await session.execute(delete(CashHandoverRow).where(CashHandoverRow.store_id == store_id))


async def run(unit_of_work, method, *args):
    async with unit_of_work() as session:
        return await getattr(pay(session), method)(*args)


async def as_transfer(unit_of_work, order_id):
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET payment_method = 'transfer' WHERE id = :i"), {"i": order_id}
        )


async def order_row(unit_of_work, order_id):
    async with unit_of_work() as session:
        return (
            await session.execute(
                text("SELECT payment_status, total FROM orders WHERE id = :i"), {"i": order_id}
            )
        ).one()


async def payments_of(unit_of_work, order_id):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(PaymentRow).where(PaymentRow.order_id == order_id).order_by(PaymentRow.id)
            )
        )


async def audit_actions(unit_of_work, store_id, action):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(AuditLogRow).where(
                    AuditLogRow.store_id == store_id, AuditLogRow.action == action
                )
            )
        )


async def due(unit_of_work, order_id):
    async with unit_of_work() as session:
        return (
            await session.execute(
                text("SELECT total - amount_paid FROM orders WHERE id = :i"), {"i": order_id}
            )
        ).scalar_one()


async def transfer_order(unit_of_work, customer):
    order_id = await place(unit_of_work, customer)
    await as_transfer(unit_of_work, order_id)
    return order_id


async def delivered(unit_of_work, order_id, courier, oper, cash=None):
    async with unit_of_work() as session:
        await build_status(session).override(order_id, OrderStatus.PACKED, "Packed by test", oper)
    async with unit_of_work() as session:
        view = await deliver(session).assign(order_id, courier.user_id, oper)
    async with unit_of_work() as session:
        await deliver(session).picked_up(view.delivery.id, courier)
    async with unit_of_work() as session:
        return await deliver(session).delivered(view.delivery.id, cash, courier)


async def test_transfer_marked_received_sets_paid_and_a_second_mark_is_refused(money):
    (unit_of_work, store_id, _, customer, _), crew = money
    order_id = await transfer_order(unit_of_work, customer)
    view = await run(
        unit_of_work,
        "mark_transfer_received",
        order_id,
        await due(unit_of_work, order_id),
        None,
        crew["oper"],
    )
    status, total = await order_row(unit_of_work, order_id)
    assert (status, view.payment.amount, view.payment.method) == ("paid", total, "transfer")
    assert view.received_by.id == crew["oper"].user_id
    with pytest.raises(PaymentAlreadyPaid):
        await run(
            unit_of_work,
            "mark_transfer_received",
            order_id,
            total,
            None,
            crew["oper"],
        )
    assert len(await payments_of(unit_of_work, order_id)) == 1
    audit = await audit_actions(unit_of_work, store_id, "payment.received")
    assert [a.after["amount"] for a in audit] == [total]
    assert audit[0].actor_id == crew["oper"].user_id


async def test_voiding_a_payment_returns_the_order_to_unpaid_and_to_the_awaiting_list(money):
    (unit_of_work, store_id, _, customer, _), crew = money
    order_id = await transfer_order(unit_of_work, customer)
    view = await run(
        unit_of_work,
        "mark_transfer_received",
        order_id,
        await due(unit_of_work, order_id),
        None,
        crew["oper"],
    )
    assert order_id not in [
        a.order.order_id for a in await run(unit_of_work, "awaiting_transfers", crew["oper"])
    ]
    with pytest.raises(PaymentInvalid):
        await run(unit_of_work, "void_payment", view.payment.id, "  no ", crew["oper"])
    voided = await run(unit_of_work, "void_payment", view.payment.id, "Wrong order", crew["oper"])
    assert (voided.payment.status, voided.payment.void_reason) == ("voided", "Wrong order")
    assert (await order_row(unit_of_work, order_id))[0] == "unpaid"
    with pytest.raises(PaymentAlreadyVoided):
        await run(unit_of_work, "void_payment", view.payment.id, "Wrong order", crew["oper"])
    assert order_id in [
        a.order.order_id for a in await run(unit_of_work, "awaiting_transfers", crew["oper"])
    ]
    again = await run(
        unit_of_work,
        "mark_transfer_received",
        order_id,
        await due(unit_of_work, order_id),
        None,
        crew["oper"],
    )
    assert again.payment.status == "received"
    assert len(await audit_actions(unit_of_work, store_id, "payment.voided")) == 1


async def test_amount_differing_from_total_needs_a_note_of_five_characters(money):
    (unit_of_work, _, _, customer, _), crew = money
    order_id = await transfer_order(unit_of_work, customer)
    _, total = await order_row(unit_of_work, order_id)
    for note in (None, "ok"):
        with pytest.raises(PaymentAmountMismatch):
            await run(
                unit_of_work, "mark_transfer_received", order_id, total - 500, note, crew["oper"]
            )
    assert await payments_of(unit_of_work, order_id) == []
    assert (await order_row(unit_of_work, order_id))[0] == "unpaid"
    with pytest.raises(PaymentInvalid):
        await run(unit_of_work, "mark_transfer_received", order_id, 0, None, crew["oper"])
    view = await run(
        unit_of_work, "mark_transfer_received", order_id, total - 500, "Paid 500 less", crew["oper"]
    )
    assert (view.payment.amount, view.payment.note) == (total - 500, "Paid 500 less")


async def test_cash_and_cancelled_orders_are_refused_and_couriers_are_forbidden(money):
    (unit_of_work, _, _, customer, zara), crew = money
    cash_order = await place(unit_of_work, zara)
    with pytest.raises(PaymentNotTransfer):
        await run(unit_of_work, "mark_transfer_received", cash_order, 1, None, crew["oper"])
    order_id = await transfer_order(unit_of_work, customer)
    with pytest.raises(PaymentForbidden):
        await run(
            unit_of_work,
            "mark_transfer_received",
            order_id,
            await due(unit_of_work, order_id),
            None,
            crew["ali"],
        )
    picker = OrderActor(crew["oper"].store_id, crew["oper"].user_id, frozenset({Actor.PICKER}))
    with pytest.raises(PaymentForbidden):
        await run(unit_of_work, "awaiting_transfers", picker)
    async with unit_of_work() as session:
        await build_status(session).override(
            order_id, OrderStatus.CANCELLED, "Customer left", crew["oper"]
        )
    with pytest.raises(PaymentOrderCancelled):
        await run(
            unit_of_work,
            "mark_transfer_received",
            order_id,
            await due(unit_of_work, order_id),
            None,
            crew["oper"],
        )
    assert order_id not in [
        a.order.order_id for a in await run(unit_of_work, "awaiting_transfers", crew["oper"])
    ]


async def test_awaiting_transfers_lists_unpaid_transfer_orders_oldest_first_with_age(money):
    (unit_of_work, _, _, customer, zara), crew = money
    newer = await transfer_order(unit_of_work, customer)
    older = await transfer_order(unit_of_work, zara)
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET placed_at = :t WHERE id = :i"),
            {"t": datetime(2026, 3, 10, 18, 0, tzinfo=UTC), "i": older},
        )
        await session.execute(
            text("UPDATE orders SET placed_at = :t WHERE id = :i"),
            {"t": datetime(2026, 3, 10, 18, 20, tzinfo=UTC), "i": newer},
        )
    items = await run(unit_of_work, "awaiting_transfers", crew["oper"])
    assert [i.order.order_id for i in items] == [older, newer]
    assert [i.age_seconds for i in items] == [1800, 600]
    assert items[1].customer.phone == "+998901110001"
    assert items[0].order.status == "confirmed"


async def test_cash_delivery_creates_a_cash_payment_in_the_same_transaction(money):
    (unit_of_work, _, _, customer, _), crew = money
    order_id = await place(unit_of_work, customer)
    _, total = await order_row(unit_of_work, order_id)
    done = await delivered(unit_of_work, order_id, crew["ali"], crew["oper"], total - 1000)
    rows = await payments_of(unit_of_work, order_id)
    assert [(p.method, p.amount, p.delivery_id, p.status) for p in rows] == [
        ("cash", total - 1000, done.delivery.id, "received")
    ]
    assert (await order_row(unit_of_work, order_id))[0] == "unpaid"
    assert await due(unit_of_work, order_id) == 1000
    assert rows[0].received_by == crew["ali"].user_id


async def test_paid_transfer_delivery_collects_nothing_and_creates_no_cash_payment(money):
    (unit_of_work, _, _, customer, _), crew = money
    order_id = await transfer_order(unit_of_work, customer)
    await run(
        unit_of_work,
        "mark_transfer_received",
        order_id,
        await due(unit_of_work, order_id),
        None,
        crew["oper"],
    )
    done = await delivered(unit_of_work, order_id, crew["ali"], crew["oper"])
    assert done.delivery.cash_collected == 0
    assert [p.method for p in await payments_of(unit_of_work, order_id)] == ["transfer"]


async def test_an_order_may_hold_several_received_payments_and_amount_paid_cannot_go_negative(
    money,
):
    (unit_of_work, store_id, _, customer, _), _ = money
    order_id = await place(unit_of_work, customer)

    def payment():
        return Payment(new_id(), store_id, order_id, "cash", 100, "received", None, pclock.now())

    async with unit_of_work() as session:
        await SqlPaymentRepo(session).add(payment())
        await SqlPaymentRepo(session).add(payment())
        assert await SqlPaymentRepo(session).received_total(store_id, order_id) == 200
    with pytest.raises(IntegrityError):
        async with unit_of_work() as session:
            await SqlPaymentRepo(session).set_paid(store_id, order_id, -1, "unpaid")
    assert len(await payments_of(unit_of_work, order_id)) == 2


async def test_cash_report_groups_by_courier_per_tashkent_day_across_utc_midnight(money):
    (unit_of_work, _, _, customer, zara), crew = money
    first = await place(unit_of_work, customer)
    second = await place(unit_of_work, zara)
    pclock.at = datetime(2026, 3, 10, 18, 59, tzinfo=UTC)
    one = await delivered(unit_of_work, first, crew["ali"], crew["oper"], 1000)
    pclock.at = datetime(2026, 3, 10, 19, 0, tzinfo=UTC)
    two = await delivered(unit_of_work, second, crew["sam"], crew["oper"])
    tenth = await run(unit_of_work, "cash_report", date(2026, 3, 10), crew["oper"])
    eleventh = await run(unit_of_work, "cash_report", date(2026, 3, 11), crew["oper"])
    assert [(line.courier.id, line.collected) for line in tenth.lines] == [
        (crew["ali"].user_id, 1000)
    ]
    ali = tenth.lines[0]
    assert (ali.courier.name, ali.deliveries, ali.expected) == (
        "Ali",
        1,
        one.delivery.cash_expected,
    )
    assert ali.difference == 1000 - one.delivery.cash_expected
    assert ali.handover is None
    assert [(line.courier.name, line.collected) for line in eleventh.lines] == [
        ("Sam", two.delivery.cash_collected)
    ]
    assert eleventh.totals.collected == two.delivery.cash_collected
    assert (eleventh.totals.deliveries, eleventh.totals.handed_in) == (1, 0)
    with pytest.raises(CashDayInvalid):
        await run(unit_of_work, "cash_report", date(2026, 3, 12), crew["oper"])


async def test_handover_records_difference_updates_same_day_and_locks_after(money):
    (unit_of_work, store_id, _, customer, _), crew = money
    order_id = await place(unit_of_work, customer)
    pclock.at = datetime(2026, 3, 10, 6, 0, tzinfo=UTC)
    done = await delivered(unit_of_work, order_id, crew["ali"], crew["oper"])
    collected = done.delivery.cash_collected
    day = date(2026, 3, 10)
    ali = crew["ali"].user_id
    line = await run(
        unit_of_work, "confirm_handover", ali, day, collected - 2000, None, crew["oper"]
    )
    assert (line.handover.handover.received, line.handover.handover.difference) == (
        collected - 2000,
        -2000,
    )
    assert line.handover.confirmed_by.id == crew["oper"].user_id
    again = await run(
        unit_of_work, "confirm_handover", ali, day, collected, "Found it", crew["oper"]
    )
    assert (again.handover.handover.difference, again.handover.handover.note) == (0, "Found it")
    async with unit_of_work() as session:
        rows = list(
            await session.scalars(
                select(CashHandoverRow).where(CashHandoverRow.store_id == store_id)
            )
        )
    assert [(r.received, r.difference) for r in rows] == [(collected, 0)]
    audit = await audit_actions(unit_of_work, store_id, "cash.handover")
    assert sorted(a.before is None for a in audit) == [False, True]
    report = await run(unit_of_work, "cash_report", day, crew["oper"])
    assert (report.totals.received, report.totals.handed_in) == (collected, 1)
    with pytest.raises(CashCourierInvalid):
        await run(
            unit_of_work, "confirm_handover", crew["oper"].user_id, day, 0, None, crew["oper"]
        )
    pclock.at = datetime(2026, 3, 10, 19, 0, tzinfo=UTC)
    with pytest.raises(CashHandoverLocked):
        await run(unit_of_work, "confirm_handover", ali, day, 1, None, crew["oper"])
    late = await run(
        unit_of_work, "confirm_handover", crew["sam"].user_id, day, 0, None, crew["oper"]
    )
    assert (late.collected, late.handover.handover.difference) == (0, 0)


async def retotal_with_line_change(unit_of_work, order_id, delta, oper):
    async with unit_of_work() as session:
        await session.execute(
            text(
                "UPDATE order_items SET line_total = line_total + :d WHERE id = "
                "(SELECT id FROM order_items WHERE order_id = :i ORDER BY id LIMIT 1)"
            ),
            {"d": delta, "i": order_id},
        )
        picking = picking_service_factory(pclock)(session)
        order = await picking.status.orders.lock(oper.store_id, order_id)
        await picking.retotal(order, oper)


async def test_weight_increase_after_transfer_leaves_a_difference_the_courier_collects(money):
    (unit_of_work, _, _, customer, _), crew = money
    order_id = await transfer_order(unit_of_work, customer)
    await run(
        unit_of_work,
        "mark_transfer_received",
        order_id,
        await due(unit_of_work, order_id),
        None,
        crew["oper"],
    )
    assert (await order_row(unit_of_work, order_id))[0] == "paid"
    await retotal_with_line_change(unit_of_work, order_id, 700, crew["oper"])
    assert await due(unit_of_work, order_id) == 700
    assert (await order_row(unit_of_work, order_id))[0] == "unpaid"
    assert order_id in [
        a.order.order_id for a in await run(unit_of_work, "awaiting_transfers", crew["oper"])
    ]
    done = await delivered(unit_of_work, order_id, crew["ali"], crew["oper"])
    assert (done.delivery.cash_expected, done.delivery.cash_collected) == (700, 700)
    rows = await payments_of(unit_of_work, order_id)
    assert sorted((p.method, p.amount) for p in rows)[0] == ("cash", 700)
    assert (await order_row(unit_of_work, order_id))[0] == "paid"


async def test_weight_decrease_after_transfer_shows_overpaid_and_stays_paid(money):
    (unit_of_work, _, _, customer, _), crew = money
    order_id = await transfer_order(unit_of_work, customer)
    _, total = await order_row(unit_of_work, order_id)
    await run(unit_of_work, "mark_transfer_received", order_id, total, None, crew["oper"])
    await retotal_with_line_change(unit_of_work, order_id, -300, crew["oper"])
    async with unit_of_work() as session:
        order = await picking_service_factory(pclock)(session).status.orders.lock(
            crew["oper"].store_id, order_id
        )
    assert (order.payment_status, overpaid(order.total, order.amount_paid)) == ("paid", 300)
    assert amount_to_collect(order) == 0


async def test_second_delivered_tap_records_one_payment(money):
    (unit_of_work, _, _, customer, _), crew = money
    order_id = await place(unit_of_work, customer)
    done = await delivered(unit_of_work, order_id, crew["ali"], crew["oper"])
    async with unit_of_work() as session:
        await deliver(session).delivered(done.delivery.id, None, crew["ali"])
    assert len(await payments_of(unit_of_work, order_id)) == 1
    assert (await order_row(unit_of_work, order_id))[0] == "paid"


async def test_override_back_from_delivered_and_redelivery_records_no_second_payment(money):
    (unit_of_work, _, _, customer, _), crew = money
    order_id = await place(unit_of_work, customer)
    await delivered(unit_of_work, order_id, crew["ali"], crew["oper"])
    again = await delivered(unit_of_work, order_id, crew["sam"], crew["oper"])
    assert (again.delivery.cash_expected, again.delivery.cash_collected) == (0, 0)
    assert len(await payments_of(unit_of_work, order_id)) == 1
    assert (await order_row(unit_of_work, order_id))[0] == "paid"


async def test_cash_payments_cannot_be_voided(money):
    (unit_of_work, _, _, customer, _), crew = money
    order_id = await place(unit_of_work, customer)
    await delivered(unit_of_work, order_id, crew["ali"], crew["oper"])
    cash = (await payments_of(unit_of_work, order_id))[0]
    with pytest.raises(PaymentVoidNotAllowed):
        await run(unit_of_work, "void_payment", cash.id, "Wrong order", crew["oper"])
    assert (await payments_of(unit_of_work, order_id))[0].status == "received"


async def test_voided_audit_carries_the_actor(money):
    (unit_of_work, store_id, _, customer, _), crew = money
    order_id = await transfer_order(unit_of_work, customer)
    _, total = await order_row(unit_of_work, order_id)
    view = await run(unit_of_work, "mark_transfer_received", order_id, total, None, crew["oper"])
    await run(unit_of_work, "void_payment", view.payment.id, "Wrong order", crew["oper"])
    audit = await audit_actions(unit_of_work, store_id, "payment.voided")
    assert [a.actor_id for a in audit] == [crew["oper"].user_id]


async def test_two_concurrent_marks_record_one_payment(money):
    (unit_of_work, _, _, customer, _), crew = money
    order_id = await transfer_order(unit_of_work, customer)
    _, total = await order_row(unit_of_work, order_id)
    results = await asyncio.gather(
        run(unit_of_work, "mark_transfer_received", order_id, total, None, crew["oper"]),
        run(unit_of_work, "mark_transfer_received", order_id, total, None, crew["oper"]),
        return_exceptions=True,
    )
    assert sorted(type(r).__name__ for r in results) == ["PaymentAlreadyPaid", "PaymentView"]
    assert len(await payments_of(unit_of_work, order_id)) == 1


async def test_delivery_after_handover_marks_it_stale_with_a_live_difference(money):
    (unit_of_work, _, _, customer, zara), crew = money
    first = await place(unit_of_work, customer)
    pclock.at = datetime(2026, 3, 10, 6, 0, tzinfo=UTC)
    one = await delivered(unit_of_work, first, crew["ali"], crew["oper"])
    day = date(2026, 3, 10)
    ali = crew["ali"].user_id
    collected = one.delivery.cash_collected
    line = await run(unit_of_work, "confirm_handover", ali, day, collected, None, crew["oper"])
    assert (line.handover.difference, line.handover.stale) == (0, False)
    second = await place(unit_of_work, zara)
    two = await delivered(unit_of_work, second, crew["ali"], crew["oper"])
    report = await run(unit_of_work, "cash_report", day, crew["oper"])
    view = next(x for x in report.lines if x.courier.id == ali).handover
    assert view.stale is True
    assert view.difference == -two.delivery.cash_collected
    assert view.handover.collected == collected
    with pytest.raises(PaymentInvalid):
        await run(unit_of_work, "confirm_handover", ali, day, collected, " ok ", crew["oper"])
