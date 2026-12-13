import pytest
from sqlalchemy import delete, select, update

from app.core.accounts.entities import Role
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import ORDER_STAFF_ALERT
from app.core.messaging.fakes import FakeMessenger
from app.core.notifications.staff_alerts import ADMIN_ALERT_ROLES, ALERT_ROLES
from app.core.settings.fakes import FakeEnvironment
from app.infra.accounts import settings_service_factory
from app.infra.db.models import AuditLogRow, JobRow, OrderRow, UserRow
from app.infra.db.repos.staff_alerts import SqlStaffAlertRepo
from app.infra.orders import order_staff_alert_job
from tests.integration.test_f209_orders_db import clock, committed, place

committed = committed


@pytest.fixture(autouse=True)
async def cleanup(committed):
    unit_of_work, store_id, *_ = committed
    yield
    async with unit_of_work() as session:
        await session.execute(delete(JobRow).where(JobRow.store_id == store_id))
        await session.execute(delete(AuditLogRow).where(AuditLogRow.store_id == store_id))
        await session.execute(
            delete(UserRow).where(
                UserRow.store_id == store_id, UserRow.username.like("staffalert%")
            )
        )


async def add_staff(unit_of_work, store_id, roles, telegram_id, active=True, locale="uz"):
    user_id = new_id()
    async with unit_of_work() as session:
        session.add(
            UserRow(
                id=user_id,
                store_id=store_id,
                username=f"staffalert{user_id[-8:]}",
                password_hash="x",
                roles=roles,
                full_name="Sam",
                telegram_id=telegram_id,
                active=active,
                locale=locale,
            )
        )
    return user_id


async def test_placing_an_order_enqueues_exactly_one_staff_alert_job(committed):
    unit_of_work, store_id, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        jobs = (
            await session.scalars(
                select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == ORDER_STAFF_ALERT)
            )
        ).all()
    assert [(j.payload, j.dedupe_key, j.status) for j in jobs] == [
        ({"order_id": order_id}, f"order.staff_alert:{order_id}", "queued")
    ]


async def test_recipient_query_returns_active_alert_roles_with_telegram_once(committed):
    unit_of_work, store_id, _, ali, _ = committed
    async with unit_of_work() as session:
        await session.execute(update(UserRow).where(UserRow.id == ali[0]).values(telegram_id=9100))
    await add_staff(unit_of_work, store_id, ["operator"], 9101, locale="ru")
    await add_staff(unit_of_work, store_id, ["picker"], 9102)
    await add_staff(unit_of_work, store_id, ["admin"], 9103)
    await add_staff(unit_of_work, store_id, ["owner"], 9104)
    await add_staff(unit_of_work, store_id, ["courier"], 9105)
    await add_staff(unit_of_work, store_id, ["cashier"], 9106)
    await add_staff(unit_of_work, store_id, ["operator"], None)
    await add_staff(unit_of_work, store_id, ["picker"], 9107, active=False)
    await add_staff(unit_of_work, store_id, ["operator", "picker", "admin"], 9108)
    async with unit_of_work() as session:
        repo = SqlStaffAlertRepo(session)
        everyone = await repo.recipients(store_id, ALERT_ROLES | ADMIN_ALERT_ROLES)
        floor = await repo.recipients(store_id, ALERT_ROLES)
        other_store = await repo.recipients(new_id(), ALERT_ROLES | ADMIN_ALERT_ROLES)
    assert sorted(r.telegram_id for r in everyone) == [9101, 9102, 9103, 9104, 9108]
    assert sorted(r.telegram_id for r in floor) == [9101, 9102, 9108]
    assert {r.telegram_id: r.locale for r in everyone}[9101] == "ru"
    assert other_store == []
    assert Role.CUSTOMER not in ALERT_ROLES | ADMIN_ALERT_ROLES


async def test_order_summary_counts_lines_and_reads_status_and_total(committed):
    unit_of_work, store_id, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        row = await session.get(OrderRow, order_id)
        summary = await SqlStaffAlertRepo(session).order(store_id, order_id)
        missing = await SqlStaffAlertRepo(session).order(store_id, new_id())
    assert summary is not None
    assert (summary.number, summary.total, summary.status, summary.items) == (
        row.number,
        row.total,
        "confirmed",
        1,
    )
    assert missing is None


async def test_staff_alert_job_messages_staff_through_real_unit_of_work_and_respects_setting(
    committed,
):
    unit_of_work, store_id, _, ali, _ = committed
    order_id = await place(unit_of_work, ali)
    await add_staff(unit_of_work, store_id, ["operator"], 9201)
    await add_staff(unit_of_work, store_id, ["courier"], 9202)
    messenger = FakeMessenger()
    handler = order_staff_alert_job(clock, messenger)
    context = JobContext(new_id(), store_id, 1, clock.now(), unit_of_work)
    await handler({"order_id": order_id}, context)
    assert [m.chat_id for m in messenger.sent()] == [9201]
    async with unit_of_work() as session:
        settings = settings_service_factory(clock, FakeEnvironment())(session)
        await settings.set("orders.staff_alert_enabled", False, store_id)
    await handler({"order_id": order_id}, context)
    assert len(messenger.sent()) == 1
