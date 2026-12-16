import httpx
import pytest
from sqlalchemy import func, select, text

from app.core.delivery.errors import DeliveryYandexApiManaged, DeliveryYandexLocationMissing
from app.core.delivery.yandex_api import YandexUnavailable
from app.core.jobs.entities import JobContext
from app.core.orders.placement import OrderStatus
from app.infra.couriers import (
    delivery_service_factory,
    yandex_book_job,
    yandex_booker_factory,
    yandex_cancel_job,
    yandex_claims_factory,
    yandex_poll_job,
    yandex_poll_scheduler_factory,
)
from app.infra.db.models import AuditLogRow, DeliveryRow, JobRow
from app.infra.order_placement import order_status_service_factory
from app.infra.yandex.fake_server import FakeYandexServer
from tests.integration.test_f209_orders_db import clock, committed
from tests.integration.test_f216_courier_flow_db import crew
from tests.integration.test_f401_yandex_db import configure
from tests.integration.test_f401_yandex_review_db import paid_packed

committed = committed
crew = crew


@pytest.fixture
def server(monkeypatch, env_shop):
    monkeypatch.setenv("YANDEX_DELIVERY_TOKEN", "test-token")
    return FakeYandexServer()


def transport(server):
    return lambda: httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app()))


async def api_assigned(committed, crew):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(
        unit_of_work,
        store_id,
        delivery__yandex_enabled=True,
        delivery__yandex_mode="api",
    )
    order_id, _payment, _total = await paid_packed(unit_of_work, customer, crew["oper"])
    async with unit_of_work() as session:
        view = await delivery_service_factory(clock)(session).assign_yandex(
            order_id, None, None, None, crew["oper"]
        )
    return unit_of_work, store_id, order_id, view.delivery.id


def context(unit_of_work, store_id):
    return JobContext("job", store_id, 1, clock.now(), unit_of_work)


async def state(unit_of_work, order_id, delivery_id):
    async with unit_of_work() as session:
        order = (
            await session.execute(text("SELECT status FROM orders WHERE id = :i"), {"i": order_id})
        ).scalar_one()
        row = await session.get(DeliveryRow, delivery_id, populate_existing=True)
        return order, row.status, row.external_id, row.external_status, row.problem_note


async def book(unit_of_work, store_id, delivery_id, server):
    await yandex_book_job(clock, transport(server))(
        {"delivery_id": delivery_id}, context(unit_of_work, store_id)
    )


async def poll(unit_of_work, store_id, server):
    await yandex_poll_job(clock, transport(server))({}, context(unit_of_work, store_id))


async def test_api_booking_is_created_accepted_picked_up_and_delivered_through_polling(
    committed, crew, server
):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    await book(unit_of_work, store_id, delivery_id, server)
    claim = server.by_request(delivery_id)
    assert claim is not None
    assert claim.body["items"][0]["cost_currency"] == "UZS"
    assert isinstance(claim.body["items"][0]["cost_value"], str)
    _, status, external_id, _, _ = await state(unit_of_work, order_id, delivery_id)
    assert (status, external_id) == ("assigned", claim.id)
    await poll(unit_of_work, store_id, server)
    assert claim.status == "accepted"
    assert (await state(unit_of_work, order_id, delivery_id))[3] == "accepted"
    server.set_status(claim.id, "pickuped")
    await poll(unit_of_work, store_id, server)
    order, status, *_ = await state(unit_of_work, order_id, delivery_id)
    assert (order, status) == ("out_for_delivery", "picked_up")
    await poll(unit_of_work, store_id, server)
    assert (await state(unit_of_work, order_id, delivery_id))[:2] == (order, status)
    server.set_status(claim.id, "delivered")
    await poll(unit_of_work, store_id, server)
    order, status, *_ = await state(unit_of_work, order_id, delivery_id)
    assert (order, status) == ("delivered", "delivered")
    await poll(unit_of_work, store_id, server)
    assert (await state(unit_of_work, order_id, delivery_id))[:2] == ("delivered", "delivered")


async def test_booking_twice_creates_one_claim(committed, crew, server):
    unit_of_work, store_id, _order_id, delivery_id = await api_assigned(committed, crew)
    await book(unit_of_work, store_id, delivery_id, server)
    await book(unit_of_work, store_id, delivery_id, server)
    assert len(server.claims) == 1


async def test_performer_not_found_before_pickup_fails_delivery_and_order_stays_packed(
    committed, crew, server
):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    await book(unit_of_work, store_id, delivery_id, server)
    server.set_status(server.by_request(delivery_id).id, "performer_not_found")
    await poll(unit_of_work, store_id, server)
    order, status, _, external_status, note = await state(unit_of_work, order_id, delivery_id)
    assert (order, status, external_status) == ("packed", "failed", "performer_not_found")
    assert note == "Yandex: performer_not_found"


async def test_returning_after_pickup_marks_order_delivery_failed(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    await book(unit_of_work, store_id, delivery_id, server)
    claim_id = server.by_request(delivery_id).id
    server.set_status(claim_id, "pickuped")
    await poll(unit_of_work, store_id, server)
    server.set_status(claim_id, "returning")
    await poll(unit_of_work, store_id, server)
    order, status, _, _, note = await state(unit_of_work, order_id, delivery_id)
    assert (order, status, note) == ("delivery_failed", "failed", "Yandex: returning")


async def test_rejected_create_fails_delivery_before_pickup_and_audits(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    server.fail_next.append((400, {"code": "bad_request", "message": "no"}))
    await book(unit_of_work, store_id, delivery_id, server)
    order, status, external_id, _, _ = await state(unit_of_work, order_id, delivery_id)
    assert (order, status, external_id) == ("packed", "failed", None)
    async with unit_of_work() as session:
        actions = set(
            await session.scalars(
                select(AuditLogRow.action).where(
                    AuditLogRow.store_id == store_id, AuditLogRow.entity_id == delivery_id
                )
            )
        )
    assert "delivery.yandex_rejected" in actions


async def test_unavailable_create_raises_for_retry_and_writes_nothing(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    server.fail_next.append((503, {"code": "unavailable", "message": "down"}))
    with pytest.raises(YandexUnavailable):
        await book(unit_of_work, store_id, delivery_id, server)
    assert (await state(unit_of_work, order_id, delivery_id))[:3] == ("packed", "assigned", None)
    await book(unit_of_work, store_id, delivery_id, server)
    assert (await state(unit_of_work, order_id, delivery_id))[2] is not None


async def test_sharing_link_sets_tracking_url_and_enqueues_notify(
    committed, crew, monkeypatch, env_shop
):
    monkeypatch.setenv("YANDEX_DELIVERY_TOKEN", "test-token")
    server = FakeYandexServer(sharing_link="https://go.yandex/route/xyz")
    unit_of_work, store_id, _order_id, delivery_id = await api_assigned(committed, crew)
    await book(unit_of_work, store_id, delivery_id, server)
    await poll(unit_of_work, store_id, server)
    async with unit_of_work() as session:
        row = await session.get(DeliveryRow, delivery_id, populate_existing=True)
        kinds = list(
            await session.scalars(
                select(JobRow.kind).where(
                    JobRow.store_id == store_id, JobRow.kind.in_(["yandex.tracking", "yandex.poll"])
                )
            )
        )
    assert row.tracking_url == "https://go.yandex/route/xyz"
    assert "yandex.tracking" in kinds
    assert "yandex.poll" in kinds


async def cancel(unit_of_work, store_id, delivery_id, server):
    await yandex_cancel_job(clock, transport(server))(
        {"delivery_id": delivery_id}, context(unit_of_work, store_id)
    )


async def cancel_order(unit_of_work, order_id, oper):
    async with unit_of_work() as session:
        await order_status_service_factory(clock)(session).transition(
            order_id, "cancel", oper, "Customer left"
        )


async def cancel_jobs(unit_of_work, store_id, delivery_id):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(JobRow.payload).where(
                JobRow.store_id == store_id, JobRow.kind == "yandex.cancel"
            )
        )
        return [p for p in rows if p.get("delivery_id") == delivery_id]


async def audit_rows(unit_of_work, store_id, delivery_id, action):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(AuditLogRow.after).where(
                    AuditLogRow.store_id == store_id,
                    AuditLogRow.entity_id == delivery_id,
                    AuditLogRow.action == action,
                )
            )
        )


async def booked(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    await book(unit_of_work, store_id, delivery_id, server)
    return unit_of_work, store_id, order_id, delivery_id, server.by_request(delivery_id)


def cancel_calls(server):
    return [r for r in server.requests if r[0] == "claims/cancel"]


async def test_order_cancel_enqueues_yandex_cancel_and_free_cancel_cancels_the_claim(
    committed, crew, server
):
    unit_of_work, store_id, order_id, delivery_id, claim = await booked(committed, crew, server)
    await cancel_order(unit_of_work, order_id, crew["oper"])
    assert await cancel_jobs(unit_of_work, store_id, delivery_id) == [{"delivery_id": delivery_id}]
    await cancel(unit_of_work, store_id, delivery_id, server)
    assert claim.status == "cancelled"
    [after] = await audit_rows(unit_of_work, store_id, delivery_id, "delivery.yandex_cancelled")
    assert after["cancel_state"] == "free"
    assert (await state(unit_of_work, order_id, delivery_id))[1:4] == (
        "cancelled",
        claim.id,
        "cancelled",
    )


async def test_paid_cancel_uses_the_paid_state_and_current_version(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id, claim = await booked(committed, crew, server)
    server.set_status(claim.id, "performer_found")
    version = claim.version
    await cancel_order(unit_of_work, order_id, crew["oper"])
    await cancel(unit_of_work, store_id, delivery_id, server)
    [call] = cancel_calls(server)
    assert call[2] == {"version": version, "cancel_state": "paid"}
    assert claim.status == "cancelled_with_payment"
    [after] = await audit_rows(unit_of_work, store_id, delivery_id, "delivery.yandex_cancelled")
    assert after["cancel_state"] == "paid"


async def test_cancel_unavailable_is_audited_and_claim_left_running(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id, claim = await booked(committed, crew, server)
    server.set_status(claim.id, "pickuped")
    await cancel_order(unit_of_work, order_id, crew["oper"])
    await cancel(unit_of_work, store_id, delivery_id, server)
    assert cancel_calls(server) == []
    assert claim.status == "pickuped"
    [after] = await audit_rows(
        unit_of_work, store_id, delivery_id, "delivery.yandex_cancel_unavailable"
    )
    assert after["cancel_state"] == "unavailable"


async def test_cancel_of_an_already_cancelled_claim_is_a_no_op(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id, _claim = await booked(committed, crew, server)
    await cancel_order(unit_of_work, order_id, crew["oper"])
    await cancel(unit_of_work, store_id, delivery_id, server)
    await cancel(unit_of_work, store_id, delivery_id, server)
    assert len(cancel_calls(server)) == 1
    assert (
        len(await audit_rows(unit_of_work, store_id, delivery_id, "delivery.yandex_cancelled")) == 1
    )


async def test_cancel_when_yandex_is_down_raises_for_retry_then_cancels(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id, claim = await booked(committed, crew, server)
    await cancel_order(unit_of_work, order_id, crew["oper"])
    server.fail_next.append((503, {"code": "unavailable", "message": "down"}))
    with pytest.raises(YandexUnavailable):
        await cancel(unit_of_work, store_id, delivery_id, server)
    assert claim.status != "cancelled"
    await cancel(unit_of_work, store_id, delivery_id, server)
    assert claim.status == "cancelled"


async def test_cancel_job_does_nothing_while_the_delivery_is_still_active(committed, crew, server):
    unit_of_work, store_id, _order_id, delivery_id, claim = await booked(committed, crew, server)
    await cancel(unit_of_work, store_id, delivery_id, server)
    assert cancel_calls(server) == []
    assert claim.status != "cancelled"


async def test_override_back_to_picking_enqueues_yandex_cancel(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id, _claim = await booked(committed, crew, server)
    async with unit_of_work() as session:
        await order_status_service_factory(clock)(session).override(
            order_id, OrderStatus.PICKING, "Repack the order", crew["oper"]
        )
    assert len(await cancel_jobs(unit_of_work, store_id, delivery_id)) == 1


async def test_reassigning_to_own_courier_enqueues_yandex_cancel(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id, _claim = await booked(committed, crew, server)
    async with unit_of_work() as session:
        await delivery_service_factory(clock)(session).assign(
            order_id, crew["ali"].user_id, crew["oper"]
        )
    assert (await state(unit_of_work, order_id, delivery_id))[1] == "reassigned"
    assert len(await cancel_jobs(unit_of_work, store_id, delivery_id)) == 1


async def test_book_is_skipped_when_the_order_was_cancelled_before_booking(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    await cancel_order(unit_of_work, order_id, crew["oper"])
    assert await cancel_jobs(unit_of_work, store_id, delivery_id) == []
    await book(unit_of_work, store_id, delivery_id, server)
    assert server.claims == {}
    assert (await state(unit_of_work, order_id, delivery_id))[1:3] == ("cancelled", None)


async def queued_polls(unit_of_work, store_id):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(JobRow).where(
                JobRow.store_id == store_id,
                JobRow.kind == "yandex.poll",
                JobRow.status == "queued",
            )
        )
        return list(rows)


async def ensure_next(unit_of_work, store_id):
    async with unit_of_work() as session:
        await yandex_poll_scheduler_factory(clock)(session).ensure_next(store_id)


async def test_worker_start_schedules_a_poll_only_while_a_booked_api_delivery_is_active(
    committed, crew, server
):
    unit_of_work, store_id, _order_id, delivery_id = await api_assigned(committed, crew)
    await ensure_next(unit_of_work, store_id)
    assert await queued_polls(unit_of_work, store_id) == []
    await book(unit_of_work, store_id, delivery_id, server)
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM jobs WHERE store_id = :s AND kind = 'yandex.poll'"),
            {"s": store_id},
        )
    await ensure_next(unit_of_work, store_id)
    assert len(await queued_polls(unit_of_work, store_id)) == 1


async def delivery_actions(unit_of_work, store_id, delivery_id):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(AuditLogRow.action).where(
                AuditLogRow.store_id == store_id, AuditLogRow.entity_id == delivery_id
            )
        )
        return sorted(rows)


async def test_poll_driven_pickup_and_delivery_write_system_audit_rows(committed, crew, server):
    unit_of_work, store_id, _order_id, delivery_id, claim = await booked(committed, crew, server)
    server.set_status(claim.id, "pickuped")
    await poll(unit_of_work, store_id, server)
    assert "delivery.picked_up" in await delivery_actions(unit_of_work, store_id, delivery_id)
    server.set_status(claim.id, "delivered")
    await poll(unit_of_work, store_id, server)
    assert "delivery.delivered" in await delivery_actions(unit_of_work, store_id, delivery_id)


async def test_poll_driven_failure_before_pickup_writes_an_audit_row(committed, crew, server):
    unit_of_work, store_id, _order_id, delivery_id, claim = await booked(committed, crew, server)
    server.set_status(claim.id, "performer_not_found")
    await poll(unit_of_work, store_id, server)
    [after] = await audit_rows(unit_of_work, store_id, delivery_id, "delivery.problem")
    assert after["status"] == "failed"


async def test_poll_driven_failure_after_pickup_writes_an_audit_row(committed, crew, server):
    unit_of_work, store_id, _order_id, delivery_id, claim = await booked(committed, crew, server)
    server.set_status(claim.id, "pickuped")
    await poll(unit_of_work, store_id, server)
    server.set_status(claim.id, "returning")
    await poll(unit_of_work, store_id, server)
    [after] = await audit_rows(unit_of_work, store_id, delivery_id, "delivery.problem")
    assert after["problem_reason"] == "other"


def hooked(server, op, hook):
    inner = server.app()
    fired: list[bool] = []

    async def app(scope, receive, send):
        if scope["type"] == "http" and scope["path"].endswith(op) and not fired:
            fired.append(True)
            await hook()
        await inner(scope, receive, send)

    return lambda: httpx.AsyncClient(transport=httpx.ASGITransport(app=app))


async def test_order_cancelled_while_claim_create_is_in_flight_stores_claim_and_cancels_it(
    committed, crew, server
):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)

    async def close_order():
        await cancel_order(unit_of_work, order_id, crew["oper"])

    await yandex_book_job(clock, hooked(server, "claims/create", close_order))(
        {"delivery_id": delivery_id}, context(unit_of_work, store_id)
    )
    claim = server.by_request(delivery_id)
    assert claim is not None
    assert (await state(unit_of_work, order_id, delivery_id))[1:3] == ("cancelled", claim.id)
    assert await cancel_jobs(unit_of_work, store_id, delivery_id) == [{"delivery_id": delivery_id}]
    await cancel(unit_of_work, store_id, delivery_id, server)
    assert claim.status == "cancelled"
    assert await audit_rows(unit_of_work, store_id, delivery_id, "delivery.yandex_cancelled")


async def test_claims_adapter_is_not_built_for_a_non_yandex_api_host(committed, crew, server):
    unit_of_work, store_id, _order_id, _delivery_id = await api_assigned(committed, crew)
    async with unit_of_work() as session:
        await session.execute(
            text(
                "UPDATE config_values SET value = to_jsonb('https://evil.example'::text)"
                " WHERE store_id = :s AND key = 'delivery.yandex_api_url'"
            ),
            {"s": store_id},
        )
        await session.execute(
            text(
                "INSERT INTO config_values (id, store_id, key, value) SELECT gen_random_uuid(),"
                " :s, 'delivery.yandex_api_url', to_jsonb('https://evil.example'::text)"
                " WHERE NOT EXISTS (SELECT 1 FROM config_values WHERE store_id = :s"
                " AND key = 'delivery.yandex_api_url')"
            ),
            {"s": store_id},
        )
    async with unit_of_work() as session:
        assert await yandex_claims_factory(clock, transport(server))(session, store_id) is None


async def test_cancel_retries_once_after_a_version_race_and_cancels(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id, claim = await booked(committed, crew, server)
    await cancel_order(unit_of_work, order_id, crew["oper"])

    async def bump():
        claim.version += 1

    await yandex_cancel_job(clock, hooked(server, "claims/cancel", bump))(
        {"delivery_id": delivery_id}, context(unit_of_work, store_id)
    )
    assert claim.status == "cancelled"
    assert len(cancel_calls(server)) == 2
    assert await audit_rows(unit_of_work, store_id, delivery_id, "delivery.yandex_cancelled")
    assert not await audit_rows(
        unit_of_work, store_id, delivery_id, "delivery.yandex_cancel_rejected"
    )


async def test_cancel_raises_for_retry_when_the_version_race_repeats(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id, claim = await booked(committed, crew, server)
    await cancel_order(unit_of_work, order_id, crew["oper"])
    inner = server.app()

    async def racing(scope, receive, send):
        if scope["type"] == "http" and scope["path"].endswith("claims/cancel"):
            claim.version += 1
        await inner(scope, receive, send)

    client = lambda: httpx.AsyncClient(transport=httpx.ASGITransport(app=racing))  # noqa: E731
    with pytest.raises(YandexUnavailable):
        await yandex_cancel_job(clock, client)(
            {"delivery_id": delivery_id}, context(unit_of_work, store_id)
        )
    assert claim.status != "cancelled"
    assert not await audit_rows(
        unit_of_work, store_id, delivery_id, "delivery.yandex_cancel_rejected"
    )


async def test_reassign_in_api_mode_requeues_a_booking_that_never_got_a_claim(
    committed, crew, server
):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM jobs WHERE store_id = :s AND kind = 'yandex.book'"), {"s": store_id}
        )
    async with unit_of_work() as session:
        view = await delivery_service_factory(clock)(session).assign_yandex(
            order_id, None, None, None, crew["oper"]
        )
    assert view.delivery.id == delivery_id
    async with unit_of_work() as session:
        payloads = list(
            await session.scalars(
                select(JobRow.payload).where(
                    JobRow.store_id == store_id, JobRow.kind == "yandex.book"
                )
            )
        )
    assert payloads == [{"delivery_id": delivery_id}]


async def test_booked_and_polled_claim_price_is_stored_as_delivery_fee(committed, crew, server):
    server.price = "21000.10"
    unit_of_work, store_id, _order_id, delivery_id, claim = await booked(committed, crew, server)
    await poll(unit_of_work, store_id, server)
    async with unit_of_work() as session:
        assert (await session.get(DeliveryRow, delivery_id, populate_existing=True)).fee == 21001
    server.price = "25000"
    server.set_status(claim.id, "accepted")
    await poll(unit_of_work, store_id, server)
    async with unit_of_work() as session:
        assert (await session.get(DeliveryRow, delivery_id, populate_existing=True)).fee == 25000


async def test_pickup_email_setting_is_sent_with_the_source_contact(committed, crew, server):
    unit_of_work, store_id, *_ = committed
    await configure(unit_of_work, store_id, delivery__yandex_pickup_email="shop@example.uz")
    _uow, _store, _order_id, delivery_id, claim = await booked(committed, crew, server)
    source = claim.body["route_points"][0]
    assert source["contact"]["email"] == "shop@example.uz"
    assert delivery_id


async def clear_store_location(unit_of_work, store_id):
    await configure(unit_of_work, store_id, store__location_lat=None, store__location_lng=None)


async def test_book_job_with_missing_coordinates_fails_before_pickup_without_calling_yandex(
    committed, crew, server
):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET address = address - 'lat' WHERE id = :i"), {"i": order_id}
        )
    await book(unit_of_work, store_id, delivery_id, server)
    assert server.claims == {}
    order, status, external_id, _, note = await state(unit_of_work, order_id, delivery_id)
    assert (order, status, external_id) == ("packed", "failed", None)
    assert note == "Yandex: location_missing"
    [after] = await audit_rows(unit_of_work, store_id, delivery_id, "delivery.yandex_rejected")
    assert after["yandex_code"] == "location_missing"


async def test_api_assign_with_missing_customer_coordinates_is_refused(committed, crew, server):
    unit_of_work, store_id, _, customer, _ = committed
    await configure(
        unit_of_work, store_id, delivery__yandex_enabled=True, delivery__yandex_mode="api"
    )
    order_id, _payment, _total = await paid_packed(unit_of_work, customer, crew["oper"])
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET address = address - 'lng' WHERE id = :i"), {"i": order_id}
        )
    with pytest.raises(DeliveryYandexLocationMissing) as refused:
        async with unit_of_work() as session:
            await delivery_service_factory(clock)(session).assign_yandex(
                order_id, None, None, None, crew["oper"]
            )
    assert refused.value.fields == {"address": "missing"}
    async with unit_of_work() as session:
        count = await session.scalar(
            select(func.count()).select_from(DeliveryRow).where(DeliveryRow.order_id == order_id)
        )
    assert count == 0


async def test_staff_cannot_step_an_api_booked_delivery_by_hand(committed, crew, server):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    await book(unit_of_work, store_id, delivery_id, server)
    for step in ("yandex_picked_up", "yandex_delivered"):
        with pytest.raises(DeliveryYandexApiManaged):
            async with unit_of_work() as session:
                await getattr(delivery_service_factory(clock)(session), step)(
                    order_id, crew["oper"]
                )
    with pytest.raises(DeliveryYandexApiManaged):
        async with unit_of_work() as session:
            await delivery_service_factory(clock)(session).yandex_failed(
                order_id, "other", None, crew["oper"]
            )
    order, status, *_ = await state(unit_of_work, order_id, delivery_id)
    assert (order, status) == ("packed", "assigned")


async def test_rejection_after_the_order_was_cancelled_writes_no_rejected_audit(
    committed, crew, server
):
    unit_of_work, store_id, order_id, delivery_id = await api_assigned(committed, crew)
    await cancel_order(unit_of_work, order_id, crew["oper"])
    await yandex_booker_factory(clock, transport(server))(unit_of_work).rejected(
        store_id, delivery_id, "bad_request"
    )
    async with unit_of_work() as session:
        rejected = await session.scalar(
            select(func.count())
            .select_from(AuditLogRow)
            .where(
                AuditLogRow.entity_id == delivery_id,
                AuditLogRow.action == "delivery.yandex_rejected",
            )
        )
    assert rejected == 0
    assert (await state(unit_of_work, order_id, delivery_id))[1] == "cancelled"
