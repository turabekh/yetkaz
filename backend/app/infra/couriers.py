from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from app.core.accounts.service import DEFAULT_STORE_SLUG
from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.delivery.courier_card import (
    CourierCardNotifier,
    CourierCards,
    CourierTapService,
    courier_card_handler,
)
from app.core.delivery.couriers import DeliveryService
from app.core.delivery.tracking import TrackingNotifier, tracking_handler
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.telegram.service import CallbackService
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.accounts import SqlStoreRepo
from app.infra.db.repos.couriers import SqlCourierCardRepo, SqlDeliveryRepo, SqlTrackingRepo
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.telegram import SqlCallbackRepo
from app.infra.order_placement import order_status_service_factory
from app.infra.payments import payment_service_factory


def delivery_service_factory(clock: Clock) -> Callable[..., DeliveryService]:
    settings = settings_service_factory(clock)
    status = order_status_service_factory(clock)
    audit = audit_service_factory(clock)
    payments = payment_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> DeliveryService:
        return DeliveryService(
            repo=SqlDeliveryRepo(session),
            status=status(session, context),
            jobs=JobsService(SqlJobRepo(session), clock),
            audit=audit(session, context),
            clock=clock,
            cash=payments(session, context),
            settings=settings(session),
        )

    return build


def courier_cards_factory(clock: Clock) -> Callable[[Any, str], CourierCards]:
    settings = settings_service_factory(clock)

    def build(session: Any, store_id: str) -> CourierCards:
        return CourierCards(
            SqlCourierCardRepo(session),
            settings(session),
            CallbackService(SqlCallbackRepo(session), clock, store_id),
        )

    return build


def courier_card_job(clock: Clock, messenger: Messenger) -> Handler:
    cards = courier_cards_factory(clock)
    deliveries = delivery_service_factory(clock)

    def service(session: Any, store_id: str) -> CourierCardNotifier:
        return CourierCardNotifier(cards(session, store_id), deliveries(session), messenger)

    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        await courier_card_handler(service)(payload, context)

    return handle


def courier_tap_scope(unit_of_work: Any, clock: Clock) -> Any:
    cards = courier_cards_factory(clock)
    deliveries = delivery_service_factory(clock)

    @asynccontextmanager
    async def scope() -> AsyncIterator[CourierTapService]:
        async with unit_of_work() as session:
            store = await SqlStoreRepo(session).get_by_slug(DEFAULT_STORE_SLUG)
            if store is None:
                raise RuntimeError("store not seeded")
            yield CourierTapService(cards(session, store.id), deliveries(session), store.id)

    return scope


def yandex_tracking_job(clock: Clock, messenger: Messenger) -> Handler:
    settings = settings_service_factory(clock)

    def service(session: Any) -> TrackingNotifier:
        return TrackingNotifier(SqlTrackingRepo(session), settings(session), messenger)

    return tracking_handler(service)
