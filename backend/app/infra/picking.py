from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from app.core.accounts.service import DEFAULT_STORE_SLUG
from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.fulfilment.picking import PickingService, substitution_expire_handler
from app.core.fulfilment.substitution_notify import (
    SubstitutionNotifier,
    SubstitutionTapService,
    substitution_notify_handler,
)
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import Handler
from app.core.messaging.ports import Messenger
from app.core.orders.cancel_tap import OrderCancelTapService
from app.core.telegram.service import CallbackService
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.accounts import SqlStoreRepo
from app.infra.db.repos.picking import SqlPickingRepo
from app.infra.db.repos.substitution_notify import SqlRequestNoticeRepo
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramUsers
from app.infra.inventory import inventory_service_factory
from app.infra.order_placement import order_status_service_factory


def picking_service_factory(clock: Clock) -> Callable[..., PickingService]:
    status = order_status_service_factory(clock)
    inventory = inventory_service_factory(clock)
    audit = audit_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> PickingService:
        return PickingService(
            repo=SqlPickingRepo(session),
            status=status(session, context),
            inventory=inventory(session, context),
            audit=audit(session, context),
            clock=clock,
            settings=settings(session, context),
        )

    return build


def substitution_expire_job(clock: Clock) -> Handler:
    return substitution_expire_handler(picking_service_factory(clock))


def substitution_notifier_factory(clock: Clock, messenger: Messenger) -> Callable[..., Any]:
    settings = settings_service_factory(clock)

    def build(session: Any, store_id: str) -> SubstitutionNotifier:
        return SubstitutionNotifier(
            SqlRequestNoticeRepo(session),
            settings(session),
            messenger,
            CallbackService(SqlCallbackRepo(session), clock, store_id),
        )

    return build


def substitution_notify_job(clock: Clock, messenger: Messenger) -> Handler:
    build = substitution_notifier_factory(clock, messenger)

    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        def service(session: Any) -> SubstitutionNotifier:
            return build(session, context.store_id)

        await substitution_notify_handler(service)(payload, context)

    return handle


def substitution_tap_scope(unit_of_work: Any, clock: Clock) -> Any:
    picking = picking_service_factory(clock)

    @asynccontextmanager
    async def scope() -> AsyncIterator[SubstitutionTapService]:
        async with unit_of_work() as session:
            store_id = await main_store_id(session)
            if store_id is None:
                raise RuntimeError("store not seeded")
            yield SubstitutionTapService(
                CallbackService(SqlCallbackRepo(session), clock, store_id),
                SqlTelegramUsers(session),
                picking(session),
                SqlRequestNoticeRepo(session),
                store_id,
            )

    return scope


async def main_store_id(session: Any) -> str | None:
    store = await SqlStoreRepo(session).get_by_slug(DEFAULT_STORE_SLUG)
    return store.id if store else None


def order_cancel_tap_scope(unit_of_work: Any, clock: Clock) -> Any:
    status = order_status_service_factory(clock)
    settings = settings_service_factory(clock)

    @asynccontextmanager
    async def scope() -> AsyncIterator[OrderCancelTapService]:
        async with unit_of_work() as session:
            store_id = await main_store_id(session)
            if store_id is None:
                raise RuntimeError("store not seeded")
            yield OrderCancelTapService(
                CallbackService(SqlCallbackRepo(session), clock, store_id),
                SqlTelegramUsers(session),
                status(session),
                settings(session),
                store_id,
            )

    return scope
