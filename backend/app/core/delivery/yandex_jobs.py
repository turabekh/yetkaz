import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import ROUND_CEILING, Decimal
from typing import Any, TypeGuard

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.delivery.couriers import (
    Delivery,
    DeliveryRepo,
    DeliveryService,
    DeliveryStatus,
    enqueue_yandex_cancel,
)
from app.core.delivery.errors import (
    DeliveryOrderNotReady,
    DeliveryYandexApiUnavailable,
    DeliveryYandexDisabled,
    DeliveryYandexLocationMissing,
)
from app.core.delivery.prepayment import ENABLED
from app.core.delivery.providers import yandex_provider
from app.core.delivery.yandex_api import (
    BOOKING_API,
    DELIVERED,
    FAILED_AFTER_PICKUP,
    FAILED_BEFORE_PICKUP,
    NEEDS_ACCEPT,
    PICKED_UP,
    POLL_JOB,
    YandexCancelInfo,
    YandexClaim,
    YandexClaims,
    YandexEstimate,
    YandexItem,
    YandexOrder,
    YandexPoint,
    YandexRejected,
    YandexUnavailable,
    map_status,
)
from app.core.delivery.yandex_location import (
    address_location,
    require_locations,
    store_location,
)
from app.core.errors import DomainError
from app.core.inventory.ports import SettingsReader
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.orders.errors import OrderNotFound
from app.core.orders.machine import Actor
from app.core.orders.placement import Order, OrderStatus
from app.core.orders.status import OrderActor, PersonRef

log = logging.getLogger("app.yandex")
POLL_NEXT_KEY = f"{POLL_JOB}:next"
POLL_SOON = timedelta(seconds=5)
CANCEL_UNAVAILABLE = "unavailable"
LOCATION_MISSING = "location_missing"
CANCEL_RACE_CODES = frozenset({"old_version", "state_mismatch"})
OPEN_STATUSES = frozenset({DeliveryStatus.ASSIGNED.value, DeliveryStatus.PICKED_UP.value})
FINAL_STATUSES = frozenset(
    {
        "cancelled",
        "cancelled_with_payment",
        "cancelled_by_taxi",
        "cancelled_with_items_on_hands",
        "estimating_failed",
        "performer_not_found",
        "failed",
        "delivered_finish",
        "returned_finish",
    }
)


def system_actor(store_id: str) -> OrderActor:
    return OrderActor(store_id, None, frozenset({Actor.SYSTEM}))


def _quantity(value: Decimal) -> int:
    return max(1, int(value.to_integral_value(rounding=ROUND_CEILING)))


async def _text(settings: SettingsReader, key: str, store_id: str) -> str:
    value = await settings.get(key, store_id)
    return value if isinstance(value, str) else ""


async def pickup_point(settings: SettingsReader, store_id: str) -> YandexPoint:
    name = await _text(settings, "store.name", store_id)
    location = await store_location(settings, store_id)
    if location is None:
        raise DeliveryYandexLocationMissing(fields={"store": "missing"})
    return YandexPoint(
        lat=location[0],
        lng=location[1],
        address=await _text(settings, "delivery.yandex_pickup_address", store_id) or name,
        name=name,
        phone=await _text(settings, "store.phone", store_id),
        email=await _text(settings, "delivery.yandex_pickup_email", store_id) or None,
    )


def dropoff_point(order: Order, customer: PersonRef | None) -> YandexPoint:
    address = order.address
    location = address_location(order)
    if location is None:
        raise DeliveryYandexLocationMissing(fields={"address": "missing"})
    parts = [address.get("street"), address.get("house")]
    text = ", ".join(str(p) for p in parts if p) or str(address.get("landmark") or "")
    return YandexPoint(
        lat=location[0],
        lng=location[1],
        address=text or f"{address.get('lat')},{address.get('lng')}",
        name=(customer.name if customer and customer.name else "Mijoz"),
        phone=str(address.get("phone") or (customer.phone if customer else "") or ""),
        comment=address.get("landmark") or None,
    )


def order_items(order: Order) -> list[YandexItem]:
    return [
        YandexItem(
            item.name_uz, 1 if item.is_weighed else _quantity(item.requested_qty), item.line_total
        )
        for item in order.items
        if item.line_total > 0 or not item.is_weighed
    ]


async def route(
    settings: SettingsReader, store_id: str, order: Order, customer: PersonRef | None
) -> tuple[YandexPoint, YandexPoint, str]:
    taxi_class = await _text(settings, "delivery.yandex_taxi_class", store_id)
    return (
        await pickup_point(settings, store_id),
        dropoff_point(order, customer),
        taxi_class or "courier",
    )


@dataclass
class YandexEstimator:
    deliveries: DeliveryService
    settings: SettingsReader
    claims: Callable[[str], Awaitable[YandexClaims | None]]

    async def estimate(self, order_id: str, actor: OrderActor) -> YandexEstimate:
        self.deliveries.dispatcher(actor)
        store_id = actor.store_id
        if not await self.settings.get(ENABLED, store_id):
            raise DeliveryYandexDisabled()
        provider = await yandex_provider(self.settings, store_id)
        if provider.booking != BOOKING_API:
            raise DeliveryYandexApiUnavailable()
        orders = self.deliveries.status.orders
        order = await orders.get(store_id, order_id)
        if order is None:
            raise OrderNotFound()
        if order.status not in (OrderStatus.PACKED.value, OrderStatus.DELIVERY_FAILED.value):
            raise DeliveryOrderNotReady(fields={"status": order.status})
        customer = await orders.person(store_id, order.customer_id)
        await require_locations(self.settings, store_id, order)
        claims = await self.claims(store_id)
        if claims is None:
            raise DeliveryYandexApiUnavailable()
        source, destination, taxi_class = await route(self.settings, store_id, order, customer)
        return await claims.estimate(source, destination, taxi_class)


Scope = Callable[[], AbstractAsyncContextManager[Any]]


@dataclass
class YandexJobDeps:
    repo: DeliveryRepo
    deliveries: DeliveryService
    settings: SettingsReader
    jobs: JobsService
    audit: AuditService


@dataclass
class YandexBooker:
    unit_of_work: Scope
    deps: Callable[[Any], YandexJobDeps]
    claims: Callable[[Any, str], Awaitable[YandexClaims | None]]
    clock: Clock

    async def schedule_poll(self, deps: YandexJobDeps, store_id: str, soon: bool) -> None:
        seconds = await deps.settings.get("delivery.yandex_poll_seconds", store_id)
        delay = POLL_SOON if soon else timedelta(seconds=int(seconds or 30))
        await deps.jobs.enqueue(
            POLL_JOB,
            {"scheduled": True},
            store_id,
            run_at=self.clock.now() + delay,
            dedupe_key=POLL_NEXT_KEY,
        )

    async def prepare(
        self, store_id: str, delivery_id: str
    ) -> tuple[Delivery, YandexClaims, YandexOrder] | None:
        async with self.unit_of_work() as session:
            deps = self.deps(session)
            delivery = await deps.repo.get(store_id, delivery_id)
            if not _bookable(delivery):
                return None
            view = await deps.deliveries.view(delivery)
            claims = await self.claims(session, store_id)
            if claims is None:
                raise YandexUnavailable(message="Yandex token is not configured.")
            source, destination, taxi_class = await route(
                deps.settings, store_id, view.order, view.customer
            )
            return (
                delivery,
                claims,
                YandexOrder(
                    request_id=delivery_id,
                    source=source,
                    destination=destination,
                    items=order_items(view.order),
                    taxi_class=taxi_class,
                    comment=f"#{view.order.number}",
                ),
            )

    async def book(self, store_id: str, delivery_id: str) -> None:
        try:
            prepared = await self.prepare(store_id, delivery_id)
        except DeliveryYandexLocationMissing:
            await self.rejected(store_id, delivery_id, LOCATION_MISSING)
            return
        if prepared is None:
            return
        delivery, claims, request = prepared
        try:
            claim = await claims.create(request)
        except YandexRejected as rejected:
            await self.rejected(store_id, delivery_id, (rejected.fields or {}).get("yandex_code"))
            return
        async with self.unit_of_work() as session:
            deps = self.deps(session)
            await deps.repo.lock_order(store_id, delivery.order_id)
            current = await deps.repo.get(store_id, delivery_id)
            if _closed_before_booked(current):
                await self.orphaned(deps, current, claim)
                return
            if not _bookable(current):
                return
            current.external_id = claim.id
            current.external_status = claim.status
            current.external_version = claim.version
            if claim.price is not None:
                current.fee = claim.price
            await deps.repo.save(current)
            await deps.audit.record(
                "delivery.yandex_booked",
                "delivery",
                delivery_id,
                None,
                {"external_id": claim.id, "external_status": claim.status},
                store_id=store_id,
            )
            await self.schedule_poll(deps, store_id, soon=True)

    async def orphaned(self, deps: YandexJobDeps, delivery: Delivery, claim: YandexClaim) -> None:
        delivery.external_id = claim.id
        delivery.external_status = claim.status
        delivery.external_version = claim.version
        await deps.repo.save(delivery)
        await enqueue_yandex_cancel(deps.jobs, delivery)

    async def cancel(self, store_id: str, delivery_id: str) -> None:
        async with self.unit_of_work() as session:
            deps = self.deps(session)
            delivery = await deps.repo.get(store_id, delivery_id)
            if delivery is None or delivery.booking != BOOKING_API or not delivery.external_id:
                return
            if delivery.status in OPEN_STATUSES:
                return
            claims = await self.claims(session, store_id)
            if claims is None:
                raise YandexUnavailable(message="Yandex token is not configured.")
        claim_id = delivery.external_id
        for attempt in range(2):
            claim = await claims.info(claim_id)
            if claim.status in FINAL_STATUSES:
                return
            info = await claims.cancel_info(claim_id)
            if info.state == CANCEL_UNAVAILABLE:
                await self.cancel_outcome(
                    store_id, delivery_id, claim, "delivery.yandex_cancel_unavailable", info
                )
                return
            try:
                cancelled = await claims.cancel(claim_id, claim.version, info.state)
            except YandexRejected as rejected:
                code = (rejected.fields or {}).get("yandex_code")
                if code not in CANCEL_RACE_CODES:
                    await self.cancel_outcome(
                        store_id, delivery_id, claim, "delivery.yandex_cancel_rejected", info, code
                    )
                    return
                if attempt:
                    raise YandexUnavailable(
                        message="Yandex claim kept changing during cancel."
                    ) from rejected
                continue
            await self.cancel_outcome(
                store_id, delivery_id, cancelled, "delivery.yandex_cancelled", info
            )
            return

    async def cancel_outcome(
        self,
        store_id: str,
        delivery_id: str,
        claim: YandexClaim,
        action: str,
        info: YandexCancelInfo,
        code: object = None,
    ) -> None:
        async with self.unit_of_work() as session:
            deps = self.deps(session)
            delivery = await deps.repo.get(store_id, delivery_id)
            if delivery is None:
                return
            delivery.external_status = claim.status
            delivery.external_version = claim.version
            await deps.repo.save(delivery)
            after: dict[str, object] = {
                "external_id": claim.id,
                "external_status": claim.status,
                "cancel_state": info.state,
                "cancel_price": info.price,
            }
            if code is not None:
                after["yandex_code"] = code
            await deps.audit.record(action, "delivery", delivery_id, None, after, store_id=store_id)

    async def rejected(self, store_id: str, delivery_id: str, code: object) -> None:
        async with self.unit_of_work() as session:
            deps = self.deps(session)
            view = await deps.deliveries.failed_before_pickup(
                delivery_id, f"Yandex: {code or 'rejected'}", system_actor(store_id)
            )
            if view.delivery.status != "failed":
                return
            await deps.audit.record(
                "delivery.yandex_rejected",
                "delivery",
                delivery_id,
                None,
                {"yandex_code": code},
                store_id=store_id,
            )

    async def poll(self, store_id: str) -> None:
        async with self.unit_of_work() as session:
            deps = self.deps(session)
            active = [d for d in await deps.repo.active_api(store_id) if d.external_id]
            if active:
                await self.schedule_poll(deps, store_id, soon=False)
            claims = await self.claims(session, store_id) if active else None
        if claims is None:
            return
        for delivery in active:
            try:
                claim = await self.fetch(claims, delivery)
                await self.apply(store_id, delivery.id, claim)
            except DomainError as failure:
                log.warning(
                    "yandex poll failed",
                    extra={"delivery_id": delivery.id, "code": failure.code},
                )

    async def fetch(self, claims: YandexClaims, delivery: Delivery) -> YandexClaim:
        claim = await claims.info(str(delivery.external_id))
        if map_status(claim.status, False) == NEEDS_ACCEPT:
            accepted = await claims.accept(claim.id, claim.version)
            claim = replace(
                accepted,
                sharing_url=accepted.sharing_url or claim.sharing_url,
                price=accepted.price if accepted.price is not None else claim.price,
            )
        return claim

    async def apply(self, store_id: str, delivery_id: str, claim: YandexClaim) -> None:
        actor = system_actor(store_id)
        async with self.unit_of_work() as session:
            deps = self.deps(session)
            service = deps.deliveries
            delivery, _order = await service.locked(delivery_id, actor)
            if delivery.status not in (
                DeliveryStatus.ASSIGNED.value,
                DeliveryStatus.PICKED_UP.value,
            ):
                return
            fee = claim.price if claim.price is not None else delivery.fee
            changed = (delivery.external_status, delivery.external_version, delivery.fee) != (
                claim.status,
                claim.version,
                fee,
            )
            if changed:
                delivery.external_status = claim.status
                delivery.external_version = claim.version
                delivery.fee = fee
            link = claim.sharing_url if claim.sharing_url != delivery.tracking_url else None
            if link:
                delivery.tracking_url = link
            if changed or link:
                await deps.repo.save(delivery)
            if link:
                await service.tracking(delivery)
            picked = delivery.status == DeliveryStatus.PICKED_UP.value
            outcome = map_status(claim.status, picked)
            note = f"Yandex: {claim.status}"
            if outcome in (PICKED_UP, DELIVERED) and not picked:
                await service.picked_up(delivery_id, actor)
            if outcome == DELIVERED:
                await service.delivered(delivery_id, None, actor)
            elif outcome == FAILED_BEFORE_PICKUP:
                await service.failed_before_pickup(delivery_id, note, actor)
            elif outcome == FAILED_AFTER_PICKUP:
                await service.problem(delivery_id, "other", note, actor)


def _closed_before_booked(delivery: Delivery | None) -> TypeGuard[Delivery]:
    return (
        delivery is not None
        and delivery.booking == BOOKING_API
        and delivery.external_id is None
        and delivery.status not in OPEN_STATUSES
    )


def _bookable(delivery: Delivery | None) -> bool:
    return (
        delivery is not None
        and delivery.booking == BOOKING_API
        and delivery.external_id is None
        and delivery.status == DeliveryStatus.ASSIGNED.value
    )


def book_handler(booker: Callable[[Scope], YandexBooker]) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        if context.unit_of_work is None:
            raise RuntimeError("unit of work missing")
        delivery_id = payload.get("delivery_id")
        if not isinstance(delivery_id, str):
            return
        await booker(context.unit_of_work).book(context.store_id, delivery_id)

    return handle


def cancel_handler(booker: Callable[[Scope], YandexBooker]) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        if context.unit_of_work is None:
            raise RuntimeError("unit of work missing")
        delivery_id = payload.get("delivery_id")
        if not isinstance(delivery_id, str):
            return
        await booker(context.unit_of_work).cancel(context.store_id, delivery_id)

    return handle


def poll_handler(booker: Callable[[Scope], YandexBooker]) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        if context.unit_of_work is None:
            raise RuntimeError("unit of work missing")
        await booker(context.unit_of_work).poll(context.store_id)

    return handle


@dataclass
class YandexPollScheduler:
    jobs: JobsService
    clock: Clock
    repo: DeliveryRepo

    async def ensure_next(self, store_id: str) -> None:
        if not any(d.external_id for d in await self.repo.active_api(store_id)):
            return
        await self.jobs.enqueue(
            POLL_JOB,
            {"scheduled": True},
            store_id,
            run_at=self.clock.now() + POLL_SOON,
            dedupe_key=POLL_NEXT_KEY,
        )
