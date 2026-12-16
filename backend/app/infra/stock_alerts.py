from collections.abc import Callable
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.inventory.alerts import (
    AlertRequests,
    AlertScheduler,
    AlertService,
    daily_alerts_handler,
)
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.messaging.fakes import FakeMessenger
from app.core.messaging.ports import Messenger
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.stock_alerts import SqlAlertRepo


def alert_service_factory(
    clock: Clock, messenger: Messenger | None = None
) -> Callable[..., AlertService]:
    settings = settings_service_factory(clock)

    def build(
        session: Any, context: AuditContext | None = None, messenger: Messenger | None = messenger
    ) -> AlertService:
        return AlertService(
            SqlAlertRepo(session), settings(session, context), messenger or FakeMessenger(), clock
        )

    return build


def alert_scheduler_factory(clock: Clock) -> Callable[..., AlertScheduler]:
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> AlertScheduler:
        return AlertScheduler(JobsService(SqlJobRepo(session), clock), settings(session), clock)

    return build


def alert_requests_factory(clock: Clock) -> Callable[..., AlertRequests]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> AlertRequests:
        return AlertRequests(JobsService(SqlJobRepo(session), clock), audit(session, context))

    return build


def alert_handler(clock: Clock, messenger: Messenger) -> Handler:
    return daily_alerts_handler(
        alert_service_factory(clock, messenger), alert_scheduler_factory(clock)
    )
