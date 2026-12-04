import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.delivery.errors import (
    DeliveryForbidden,
    DeliveryIllegalState,
    DeliveryNotFound,
    DeliveryPrepaymentRequired,
    DeliveryTrackingInvalid,
    DeliveryWrongProvider,
)
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.messaging.fakes import FakeMessenger
from app.core.orders.cart import CartOwner
from app.core.orders.errors import OrderNotFound, OrderPrepaymentRequired
from app.core.orders.placement import (
    OrderPayment,
    OrderStatus,
    PlaceRequest,
    SubstitutionPolicy,
)
from app.core.orders.status import OrderActor
from app.infra.accounts import settings_service_factory
from app.infra.couriers import yandex_tracking_job
from app.infra.db.models import AuditLogRow, DeliveryRow, JobRow, PaymentRow, UserRow
from app.infra.order_placement import order_placement_service_factory
from app.infra.payments import payment_service_factory
from tests.integration.test_f209_orders_db import clock, committed
from tests.integration.test_f216_courier_flow_db import (
    build_status,
    crew,
    delivery_status,
    order_status,
    packed,
    run,
)

committed = committed
crew = crew
LINK = "https://go.yandex/route/abc"
place_service = order_placement_service_factory(clock)
TRACKING = "yandex.tracking"


async def configure(unit_of_work, store_id, **values):
    async with unit_of_work() as session:
        service = settings_service_factory(clock)(session)
        for key, value in values.items():
            await service.set(key.replace("__", "."), value, store_id)


async def yandex_only(unit_of_work, store_id):
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE delivery_zones SET yandex_only = true WHERE store_id = :s"),
            {"s": store_id},
        )


async def place_with(unit_of_work, customer, method):
    user_id, address_id = customer
    if method == OrderPayment.TRANSFER:
        async with unit_of_work() as session:
            store_id = (await session.get(UserRow, user_id)).store_id
        await configure(unit_of_work, store_id, payment__transfer_card="8600 1234 5678 9012")
    async with unit_of_work() as session:
        order, _ = await place_service(session).place(
            CartOwner(user_id=user_id),
            PlaceRequest(
                client_id=str(uuid.uuid4()),
                address_id=address_id,
                substitution_policy=SubstitutionPolicy.CALL_ME,
                payment_method=method,
            ),
        )
        return order.id


async def order_count(unit_of_work, store_id):
    async with unit_of_work() as session:
        return (
            await session.execute(
                text("SELECT count(*) FROM orders WHERE store_id = :s"), {"s": store_id}
            )
        ).scalar_one()


async def assign(unit_of_work, order_id, actor, url=LINK, external_id=None, fee=None):
    return await run(unit_of_work, "assign_yandex", order_id, url, external_id, fee, actor)


async def test_checkout_refuses_cash_in_a_yandex_only_zone_and_writes_no_order(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await yandex_only(unit_of_work, store_id)
    with pytest.raises(OrderPrepaymentRequired) as refused:
        await place_with(unit_of_work, customer, OrderPayment.CASH)
    assert refused.value.fields == {"payment_method": "prepayment_required"}
    assert await order_count(unit_of_work, store_id) == 0


async def test_checkout_in_a_yandex_only_zone_accepts_transfer(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await yandex_only(unit_of_work, store_id)
    assert await place_with(unit_of_work, customer, OrderPayment.TRANSFER)


async def test_checkout_in_a_yandex_only_zone_accepts_cash_when_cod_is_allowed(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await yandex_only(unit_of_work, store_id)
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    assert await place_with(unit_of_work, customer, OrderPayment.CASH)


async def test_assigning_an_unpaid_order_to_yandex_is_refused_and_nothing_is_written(
    committed, crew
):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    with pytest.raises(DeliveryPrepaymentRequired) as refused:
        await assign(unit_of_work, order_id, crew["oper"])
    assert int(refused.value.fields["amount_due"]) > 0
    async with unit_of_work() as session:
        rows = list(
            await session.scalars(select(DeliveryRow).where(DeliveryRow.order_id == order_id))
        )
        jobs = list(
            await session.scalars(
                select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == TRACKING)
            )
        )
    assert rows == []
    assert jobs == []


async def test_assigning_a_paid_transfer_order_to_yandex_creates_the_delivery_and_audits(
    committed, crew
):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await place_with(unit_of_work, customer, OrderPayment.TRANSFER)
    async with unit_of_work() as session:
        await build_status(session).override(
            order_id, OrderStatus.PACKED, "Packed by test", crew["oper"]
        )
    async with unit_of_work() as session:
        total = (
            await session.execute(text("SELECT total FROM orders WHERE id = :i"), {"i": order_id})
        ).scalar_one()
        await payment_service_factory(clock)(session).mark_transfer_received(
            order_id, total, None, crew["oper"]
        )
    view = await assign(unit_of_work, order_id, crew["oper"], external_id="Y-1", fee=15000)
    assert (view.delivery.provider, view.delivery.status) == ("yandex", "assigned")
    assert (view.delivery.tracking_url, view.delivery.external_id, view.delivery.fee) == (
        LINK,
        "Y-1",
        15000,
    )
    assert view.delivery.courier_id is None
    async with unit_of_work() as session:
        audit = await session.scalar(
            select(AuditLogRow).where(
                AuditLogRow.store_id == store_id,
                AuditLogRow.action == "delivery.assign",
                AuditLogRow.entity_id == view.delivery.id,
            )
        )
    assert audit.after["provider"] == "yandex"


async def test_assigning_cash_order_to_yandex_passes_when_cod_is_allowed(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await assign(unit_of_work, order_id, crew["oper"])
    assert view.delivery.status == "assigned"


@pytest.mark.parametrize(
    ("url", "field"),
    [
        ("http://go.yandex/route/abc", "tracking_url"),
        ("https://evil.example.com/yandex.uz", "tracking_url"),
        ("https://go.yandex/" + "a" * 600, "tracking_url"),
    ],
)
async def test_tracking_link_must_be_https_on_a_yandex_host(committed, crew, url, field):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    with pytest.raises(DeliveryTrackingInvalid) as refused:
        await assign(unit_of_work, order_id, crew["oper"], url=url)
    assert field in refused.value.fields


async def test_yandex_reassign_from_own_courier_before_pickup_marks_old_reassigned(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    own = await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    view = await assign(unit_of_work, order_id, crew["oper"])
    assert await delivery_status(unit_of_work, own.delivery.id) == "reassigned"
    assert view.delivery.provider == "yandex"
    with pytest.raises(DeliveryIllegalState):
        await run(unit_of_work, "picked_up", own.delivery.id, crew["ali"])


async def test_yandex_picked_up_delivered_with_cod_records_yandex_cash_and_is_idempotent(
    committed, crew
):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await assign(unit_of_work, order_id, crew["oper"])
    for _ in range(2):
        picked = await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
        assert picked.order.status == "out_for_delivery"
    for _ in range(2):
        done = await run(unit_of_work, "yandex_delivered", order_id, crew["oper"])
        assert done.order.status == "delivered"
    async with unit_of_work() as session:
        payments = list(
            await session.scalars(select(PaymentRow).where(PaymentRow.order_id == order_id))
        )
    assert [(p.method, p.amount, p.note, p.delivery_id) for p in payments] == [
        ("cash", view.order.total, "Yandex", view.delivery.id)
    ]


async def test_yandex_failed_moves_order_to_delivery_failed_and_repeat_is_idempotent(
    committed, crew
):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    await assign(unit_of_work, order_id, crew["oper"])
    with pytest.raises(DeliveryIllegalState):
        await run(unit_of_work, "yandex_delivered", order_id, crew["oper"])
    await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
    for _ in range(2):
        failed = await run(unit_of_work, "yandex_failed", order_id, "no_answer", None, crew["oper"])
        assert (failed.delivery.status, failed.order.status) == ("failed", "delivery_failed")


async def test_yandex_status_on_own_delivery_is_wrong_provider_and_missing_is_not_found(
    committed, crew
):
    unit_of_work, _, _, customer, _other = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    with pytest.raises(DeliveryNotFound):
        await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])
    await run(unit_of_work, "assign", order_id, crew["ali"].user_id, crew["oper"])
    for method in ("yandex_picked_up", "yandex_delivered"):
        with pytest.raises(DeliveryWrongProvider):
            await run(unit_of_work, method, order_id, crew["oper"])
    assert await order_status(unit_of_work, order_id) == "packed"


async def test_courier_and_other_store_cannot_assign_yandex(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    with pytest.raises(DeliveryForbidden):
        await assign(unit_of_work, order_id, crew["ali"])
    stranger = OrderActor(new_id(), crew["oper"].user_id, crew["oper"].actors)
    with pytest.raises(OrderNotFound):
        await assign(unit_of_work, order_id, stranger)
    assert await order_status(unit_of_work, order_id) == "packed"


async def test_cancel_closes_the_active_yandex_delivery(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True)
    order_id = await packed(unit_of_work, customer, crew["oper"])
    view = await assign(unit_of_work, order_id, crew["oper"])
    async with unit_of_work() as session:
        await build_status(session).transition(order_id, "cancel", crew["oper"], "Customer left")
    assert await delivery_status(unit_of_work, view.delivery.id) == "cancelled"
    with pytest.raises((DeliveryIllegalState, DeliveryNotFound)):
        await run(unit_of_work, "yandex_picked_up", order_id, crew["oper"])


async def drain_tracking(unit_of_work, store_id, messenger):
    async with unit_of_work() as session:
        jobs = list(
            await session.scalars(
                select(JobRow)
                .where(
                    JobRow.store_id == store_id, JobRow.kind == TRACKING, JobRow.status == "queued"
                )
                .order_by(JobRow.created_at, JobRow.id)
            )
        )
    handler = yandex_tracking_job(clock, messenger)
    for job in jobs:
        await handler(job.payload, JobContext(job.id, store_id, 1, clock.now(), unit_of_work))
        async with unit_of_work() as session:
            (await session.get(JobRow, job.id)).status = "done"
    return len(jobs)


async def test_tracking_link_reaches_the_customer_once_per_link_change(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(unit_of_work, store_id, delivery__yandex_cod_allowed=True, notify__enabled=True)
    async with unit_of_work() as session:
        (await session.get(UserRow, customer[0])).telegram_id = 7301
    order_id = await packed(unit_of_work, customer, crew["oper"])
    messenger = FakeMessenger()
    await assign(unit_of_work, order_id, crew["oper"])
    await assign(unit_of_work, order_id, crew["oper"])
    await drain_tracking(unit_of_work, store_id, messenger)
    second = "https://go.yandex/route/xyz"
    await assign(unit_of_work, order_id, crew["oper"], url=second)
    await drain_tracking(unit_of_work, store_id, messenger)
    await drain_tracking(unit_of_work, store_id, messenger)
    sent = [(m.chat_id, LINK in m.text, second in m.text) for m in messenger.outbox]
    assert sent == [(7301, True, False), (7301, False, True)]


async def test_yandex_delivery_without_tracking_link_is_refused_by_the_db(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    order_id = await packed(unit_of_work, customer, crew["oper"])
    async with unit_of_work() as session:
        with pytest.raises(IntegrityError, match="ck_deliveries_provider_courier"):
            await session.execute(
                text(
                    "INSERT INTO deliveries (id, store_id, order_id, courier_id, status, "
                    "assigned_at, provider) VALUES (:i, :s, :o, :c, 'assigned', now(), 'yandex')"
                ),
                {"i": new_id(), "s": store_id, "o": order_id, "c": crew["ali"].user_id},
            )
        await session.rollback()
