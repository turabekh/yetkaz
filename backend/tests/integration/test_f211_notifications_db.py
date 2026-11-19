from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select, update

from app.core.jobs.entities import JobContext
from app.core.jobs.service import Worker
from app.core.messaging.fakes import FakeMessenger
from app.core.settings.fakes import FakeEnvironment
from app.infra.accounts import settings_service_factory
from app.infra.db.models import (
    JobRow,
    NotificationRow,
    OrderEventRow,
    OrderRow,
    UserRow,
    WorkerHeartbeatRow,
)
from app.infra.db.repos.jobs import SqlHeartbeatRepo, SqlJobRepo
from app.infra.orders import order_notify_job
from tests.integration.test_f209_orders_db import clock, committed, place

committed = committed
WORKER_ID = "test-f211-notify"


@pytest.fixture(autouse=True)
async def cleanup(committed):
    unit_of_work, store_id, *_ = committed
    yield
    async with unit_of_work() as session:
        await session.execute(delete(NotificationRow).where(NotificationRow.store_id == store_id))
        await session.execute(delete(JobRow).where(JobRow.store_id == store_id))
        await session.execute(
            delete(WorkerHeartbeatRow).where(WorkerHeartbeatRow.worker_id == WORKER_ID)
        )


def make_worker(unit_of_work, store_id, messenger):
    async def resolve(session):
        return store_id

    return Worker(
        worker_id=WORKER_ID,
        version="test",
        clock=clock,
        unit_of_work=unit_of_work,
        jobs=SqlJobRepo,
        heartbeats=SqlHeartbeatRepo,
        settings=settings_service_factory(clock, FakeEnvironment()),
        resolve_store=resolve,
        handlers={"order.notify": order_notify_job(clock, messenger)},
    )


async def test_committed_order_is_notified_in_uzbek_by_the_worker_and_retry_does_not_resend(
    committed,
):
    unit_of_work, store_id, _, ali, _ = committed
    async with unit_of_work() as session:
        await session.execute(
            update(UserRow).where(UserRow.id == ali[0]).values(telegram_id=7001, locale="uz")
        )
    order_id = await place(unit_of_work, ali)
    async with unit_of_work() as session:
        await session.execute(
            update(JobRow)
            .where(JobRow.store_id == store_id, JobRow.kind == "order.notify")
            .values(run_at=datetime(2000, 1, 1, tzinfo=UTC))
        )
    messenger = FakeMessenger()
    worker = make_worker(unit_of_work, store_id, messenger)
    assert await worker.run_once() == 1
    async with unit_of_work() as session:
        number = await session.scalar(select(OrderRow.number).where(OrderRow.id == order_id))
        event_id = await session.scalar(
            select(OrderEventRow.id).where(OrderEventRow.order_id == order_id)
        )
        row = await session.scalar(
            select(NotificationRow).where(NotificationRow.order_event_id == event_id)
        )
        job = await session.scalar(
            select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == "order.notify")
        )
    sent = messenger.sent()
    assert len(sent) == 1
    assert sent[0].chat_id == 7001
    assert sent[0].text.startswith(f"Buyurtmangiz №{number} qabul qilindi")
    assert (row.status, row.template_key, row.error) == ("sent", "notify.confirmed_uz", None)
    assert row.sent_at is not None
    assert job.status == "done"
    retry = order_notify_job(clock, messenger)
    context = JobContext(job.id, store_id, 2, clock.now(), unit_of_work)
    await retry({"order_id": order_id, "event_id": event_id}, context)
    assert len(messenger.sent()) == 1
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(NotificationRow.status).where(NotificationRow.order_event_id == event_id)
        )
        assert rows.all() == ["sent"]
