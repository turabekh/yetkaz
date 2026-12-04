from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx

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
from app.core.delivery.dispatch import (
    AutoDispatcher,
    DispatchDeps,
    auto_handler,
    kick_sweep,
    sweep_handler,
)
from app.core.delivery.tracking import TrackingNotifier, tracking_handler
from app.core.delivery.yandex_api import YandexClaims
from app.core.delivery.yandex_jobs import (
    YandexBooker,
    YandexEstimator,
    YandexJobDeps,
    YandexPollScheduler,
    book_handler,
    cancel_handler,
    poll_handler,
)
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.settings.entities import is_yandex_api_url
from app.core.telegram.service import CallbackService
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.db.repos.accounts import SqlStoreRepo
from app.infra.db.repos.couriers import (
    SqlCourierCardRepo,
    SqlDeliveryRepo,
    SqlDispatchRepo,
    SqlTrackingRepo,
)
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.telegram import SqlCallbackRepo
from app.infra.order_placement import order_status_service_factory
from app.infra.payments import payment_service_factory
from app.infra.yandex.claims import HttpYandexClaims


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


YandexTransport = Callable[[], httpx.AsyncClient]


def default_yandex_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(10.0))


def yandex_claims_factory(
    clock: Clock, client: YandexTransport | None = None
) -> Callable[[Any, str], Awaitable[YandexClaims | None]]:
    settings = settings_service_factory(clock)
    make = client or default_yandex_client
    shared: list[httpx.AsyncClient] = []

    async def build(session: Any, store_id: str) -> YandexClaims | None:
        reader = settings(session)
        token = await reader.get("delivery.yandex_token", store_id)
        if not isinstance(token, str) or not token.strip():
            return None
        url = await reader.get("delivery.yandex_api_url", store_id)
        if not isinstance(url, str) or not is_yandex_api_url(url):
            return None
        if not shared:
            shared.append(make())
        return HttpYandexClaims(shared[0], str(url), token.strip())

    return build


def yandex_booker_factory(
    clock: Clock, client: YandexTransport | None = None
) -> Callable[[Any], YandexBooker]:
    settings = settings_service_factory(clock)
    audit = audit_service_factory(clock)
    deliveries = delivery_service_factory(clock)
    claims = yandex_claims_factory(clock, client)

    def deps(session: Any) -> YandexJobDeps:
        return YandexJobDeps(
            repo=SqlDeliveryRepo(session),
            deliveries=deliveries(session),
            settings=settings(session),
            jobs=JobsService(SqlJobRepo(session), clock),
            audit=audit(session),
        )

    def build(unit_of_work: Any) -> YandexBooker:
        return YandexBooker(unit_of_work, deps, claims, clock)

    return build


def yandex_book_job(clock: Clock, client: YandexTransport | None = None) -> Handler:
    return book_handler(yandex_booker_factory(clock, client))


def yandex_poll_job(clock: Clock, client: YandexTransport | None = None) -> Handler:
    return poll_handler(yandex_booker_factory(clock, client))


def yandex_cancel_job(clock: Clock, client: YandexTransport | None = None) -> Handler:
    return cancel_handler(yandex_booker_factory(clock, client))


def yandex_estimator_factory(
    clock: Clock, client: YandexTransport | None = None
) -> Callable[..., YandexEstimator]:
    settings = settings_service_factory(clock)
    deliveries = delivery_service_factory(clock)
    claims = yandex_claims_factory(clock, client)

    def build(session: Any, context: AuditContext | None = None) -> YandexEstimator:
        async def store_claims(store_id: str) -> YandexClaims | None:
            return await claims(session, store_id)

        service = deliveries(session, context)
        return YandexEstimator(service, settings(session), store_claims)

    return build


def yandex_poll_scheduler_factory(clock: Clock) -> Callable[[Any], YandexPollScheduler]:
    def build(session: Any) -> YandexPollScheduler:
        return YandexPollScheduler(
            JobsService(SqlJobRepo(session), clock), clock, SqlDeliveryRepo(session)
        )

    return build


def auto_dispatcher_factory(clock: Clock) -> Callable[[Any], AutoDispatcher]:
    settings = settings_service_factory(clock)
    deliveries = delivery_service_factory(clock)

    def deps(session: Any) -> DispatchDeps:
        return DispatchDeps(
            SqlDispatchRepo(session),
            deliveries(session),
            settings(session),
            JobsService(SqlJobRepo(session), clock),
            clock,
        )

    def build(unit_of_work: Any) -> AutoDispatcher:
        return AutoDispatcher(unit_of_work, deps)

    return build


def dispatch_auto_job(clock: Clock) -> Handler:
    return auto_handler(auto_dispatcher_factory(clock))


def dispatch_sweep_job(clock: Clock) -> Handler:
    return sweep_handler(auto_dispatcher_factory(clock))


def dispatch_kick_factory(clock: Clock) -> Callable[[Any, str], Awaitable[None]]:
    async def kick(session: Any, store_id: str) -> None:
        await kick_sweep(JobsService(SqlJobRepo(session), clock), store_id)

    return kick
