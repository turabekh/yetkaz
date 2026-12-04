import pytest
from sqlalchemy import select, text

from app.core.delivery.errors import DeliveryPrepaymentRequired, DeliveryTrackingInvalid
from app.core.delivery.yandex import valid_tracking_url
from app.core.jobs.registry import COURIER_CARD
from app.core.orders.placement import OrderPayment, OrderStatus
from app.core.settings.entities import is_host_list
from app.core.timezone import STORE_TIME_ZONE
from app.infra.db.models import AuditLogRow, JobRow, PaymentRow
from app.infra.db.repos.orders import SqlOrderRepo
from app.infra.payments import payment_service_factory
from tests.integration.test_f209_orders_db import clock, committed
from tests.integration.test_f216_courier_flow_db import build_status, crew, packed, run
from tests.integration.test_f401_yandex_db import LINK, assign, configure, place_with

committed = committed
crew = crew


async def paid_packed(unit_of_work, customer, oper):
    order_id = await place_with(unit_of_work, customer, OrderPayment.TRANSFER)
    async with unit_of_work() as session:
        await build_status(session).override(order_id, OrderStatus.PACKED, "Packed by test", oper)
    async with unit_of_work() as session:
        total = (
            await session.execute(text("SELECT total FROM orders WHERE id = :i"), {"i": order_id})
        ).scalar_one()
        payment = await payment_service_factory(clock)(session).mark_transfer_received(
            order_id, total, None, oper
        )
    return order_id, payment.payment.id, total


async def void(unit_of_work, payment_id, oper):
    async with unit_of_work() as session:
        await payment_service_factory(clock)(session).void_payment(
            payment_id, "Transfer bounced back", oper
        )


async def test_yandex_pickup_and_delivery_refused_after_the_transfer_is_voided(committed, crew):
    unit_of_work, _store_id, _, customer, _ = committed
    order_id, payment_id, total = await paid_packed(unit_of_work, customer, crew["oper"])
    await assign(unit_of_work, order_id, crew["oper"])
    await void(unit_of_work, payment_id, crew["oper"])
    with pytest.raises(DeliveryPrepaymentRequired) as refused:
        await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
    assert refused.value.fields == {"amount_due": str(total)}
    async with unit_of_work() as session:
        status = (
            await session.execute(text("SELECT status FROM orders WHERE id = :i"), {"i": order_id})
        ).scalar_one()
    assert status == "packed"


async def test_yandex_delivered_refused_when_transfer_voided_after_pickup(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id, payment_id, _total = await paid_packed(unit_of_work, customer, crew["oper"])
    await assign(unit_of_work, order_id, crew["oper"])
    await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
    await void(unit_of_work, payment_id, crew["oper"])
    with pytest.raises(DeliveryPrepaymentRequired):
        await run(unit_of_work, "yandex_delivered", order_id, crew["oper"])
    async with unit_of_work() as session:
        cash = list(
            await session.scalars(
                select(PaymentRow).where(
                    PaymentRow.order_id == order_id, PaymentRow.method == "cash"
                )
            )
        )
    assert cash == []
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    done = await run(unit_of_work, "yandex_delivered", order_id, crew["oper"])
    assert done.order.status == "delivered"


async def test_cash_report_excludes_yandex_cod_cash_on_the_same_day(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    yandex_id = await packed(unit_of_work, customer, crew["oper"])
    await assign(unit_of_work, yandex_id, crew["oper"])
    await run(unit_of_work, "yandex_picked_up", yandex_id, crew["oper"])
    await run(unit_of_work, "yandex_delivered", yandex_id, crew["oper"])
    day = clock.now().astimezone(STORE_TIME_ZONE).date()
    async with unit_of_work() as session:
        cash = await session.scalar(
            select(PaymentRow.amount).where(
                PaymentRow.order_id == yandex_id, PaymentRow.method == "cash"
            )
        )
        report = await payment_service_factory(clock)(session).cash_report(day, crew["oper"])
    assert cash > 0
    assert all(line.courier.id for line in report.lines)
    assert report.totals.collected == 0


async def test_customer_status_version_changes_when_the_tracking_link_changes(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])

    async def version():
        async with unit_of_work() as session:
            found = await SqlOrderRepo(session).status_for_customer(store_id, customer[0], order_id)
        return found[2]

    before = await version()
    await assign(unit_of_work, order_id, crew["oper"])
    first = await version()
    await assign(unit_of_work, order_id, crew["oper"], url="https://go.yandex/route/other")
    second = await version()
    assert len({before, first, second}) == 3


async def test_redispatch_after_failed_yandex_delivery_checks_prepayment(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id, payment_id, _ = await paid_packed(unit_of_work, customer, crew["oper"])
    await assign(unit_of_work, order_id, crew["oper"])
    await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
    await run(unit_of_work, "yandex_failed", order_id, "no_answer", None, crew["oper"])
    second = await assign(unit_of_work, order_id, crew["oper"], url="https://go.yandex/route/2")
    await void(unit_of_work, payment_id, crew["oper"])
    with pytest.raises(DeliveryPrepaymentRequired):
        await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    again = await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
    assert (again.delivery.id, again.order.status) == (second.delivery.id, "out_for_delivery")


@pytest.mark.parametrize("step", ["assigned", "picked_up"])
async def test_override_out_of_delivery_closes_yandex_and_hides_the_link(committed, crew, step):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await assign(unit_of_work, order_id, crew["oper"])
    if step == "picked_up":
        await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
    async with unit_of_work() as session:
        await build_status(session).override(
            order_id, OrderStatus.PICKING, "Back to the shelf", crew["oper"]
        )
    async with unit_of_work() as session:
        link = await SqlOrderRepo(session).tracking_link(store_id, order_id)
        status = (
            await session.execute(
                text("SELECT status FROM deliveries WHERE id = :i"), {"i": view.delivery.id}
            )
        ).scalar_one()
    assert status == "cancelled"
    assert link is None


async def test_yandex_deliveries_enqueue_no_courier_cards_and_view_has_no_courier(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await assign(unit_of_work, order_id, crew["oper"])
    await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
    done = await run(unit_of_work, "yandex_delivered", order_id, crew["oper"])
    assert view.courier is None
    assert done.courier is None
    async with unit_of_work() as session:
        cards = list(
            await session.scalars(
                select(JobRow.id).where(
                    JobRow.store_id == store_id,
                    JobRow.kind == COURIER_CARD,
                    JobRow.payload["delivery_id"].astext == view.delivery.id,
                )
            )
        )
    assert cards == []


async def test_reassign_from_courier_to_yandex_and_back_audits_provider(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await assign(unit_of_work, order_id, crew["oper"])
    own = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    async with unit_of_work() as session:
        audit = await session.scalar(
            select(AuditLogRow).where(
                AuditLogRow.store_id == store_id,
                AuditLogRow.action == "delivery.assign",
                AuditLogRow.entity_id == own.delivery.id,
            )
        )
    assert audit.before == {"courier_id": None, "provider": "yandex"}
    assert audit.after["provider"] == "own"


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("yandex.uz,go.yandex", True),
        ("Yandex.uz", False),
        ("yandex.uz, go.yandex", False),
        ("https://yandex.uz", False),
        ("yandex.uz/path", False),
        ("", False),
        ("localhost", False),
    ],
)
def test_tracking_hosts_setting_accepts_only_bare_lowercase_hostnames(value, ok):
    assert is_host_list(value) is ok


@pytest.mark.parametrize("char", ["‮", "‏", "⁦", "\x00", "\x7f"])
def test_tracking_url_with_bidi_or_control_characters_is_refused(char):
    with pytest.raises(DeliveryTrackingInvalid):
        valid_tracking_url(LINK + char + "x", ["go.yandex"])
    with pytest.raises(DeliveryTrackingInvalid):
        valid_tracking_url(LINK + " " + char, ["go.yandex"])
