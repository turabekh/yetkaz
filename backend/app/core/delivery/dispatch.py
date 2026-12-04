import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol

from app.core.clock import Clock
from app.core.delivery.couriers import DeliveryService
from app.core.delivery.prepayment import COD_ALLOWED, ENABLED
from app.core.delivery.providers import API, MODE, TOKEN
from app.core.errors import DomainError
from app.core.fulfilment.packing import amount_to_collect
from app.core.inventory.ports import SettingsReader
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import DISPATCH_AUTO, DISPATCH_SWEEP, DISPATCH_SWEEP_KICK_KEY, Handler
from app.core.jobs.service import JobsService
from app.core.orders.machine import Actor
from app.core.orders.placement import OrderStatus
from app.core.orders.status import OrderActor

AUTO_ENABLED = "dispatch.auto_enabled"
OWN_MAX_ACTIVE = "dispatch.own_max_active"
YANDEX_FALLBACK = "dispatch.yandex_fallback"
YANDEX_AFTER_MINUTES = "dispatch.yandex_after_minutes"


class Hold(StrEnum):
    NO_COURIER = "no_courier"
    YANDEX_MANUAL = "yandex_manual"
    PREPAYMENT = "prepayment"
    NEEDS_OPERATOR = "needs_operator"
    ERROR = "error"


STUCK = (Hold.NEEDS_OPERATOR.value, Hold.ERROR.value)


@dataclass(frozen=True)
class Candidate:
    id: str
    on_shift: bool
    telegram_linked: bool
    active_deliveries: int
    last_assigned_at: datetime | None


@dataclass(frozen=True)
class DispatchRules:
    enabled: bool
    own_max_active: int
    yandex_fallback: bool
    yandex_after: timedelta
    yandex_api: bool
    cod_allowed: bool


@dataclass(frozen=True)
class DispatchOrder:
    packed_at: datetime | None
    yandex_only: bool
    amount_due: int


@dataclass(frozen=True)
class Decision:
    courier_id: str | None = None
    yandex: bool = False
    hold: Hold | None = None


NOTHING = Decision()


def free_courier(candidates: list[Candidate], max_active: int) -> str | None:
    free = [
        c
        for c in candidates
        if c.on_shift and c.telegram_linked and c.active_deliveries < max_active
    ]
    if not free:
        return None
    oldest = datetime.min.replace(tzinfo=None)

    def key(c: Candidate) -> tuple[int, datetime, str]:
        last = c.last_assigned_at.replace(tzinfo=None) if c.last_assigned_at else oldest
        return (c.active_deliveries, last, c.id)

    return min(free, key=key).id


def decide(
    order: DispatchOrder, candidates: list[Candidate], rules: DispatchRules, now: datetime
) -> Decision:
    if not rules.enabled:
        return NOTHING
    if not order.yandex_only:
        courier = free_courier(candidates, rules.own_max_active)
        if courier is not None:
            return Decision(courier_id=courier)
    if not order.yandex_only and not rules.yandex_fallback:
        return Decision(hold=Hold.NO_COURIER)
    if not order.yandex_only:
        waited = now - (order.packed_at or now)
        if waited < rules.yandex_after:
            return Decision(hold=Hold.NO_COURIER)
    if not rules.yandex_api:
        return Decision(hold=Hold.YANDEX_MANUAL)
    if order.amount_due > 0 and not rules.cod_allowed:
        return Decision(hold=Hold.PREPAYMENT)
    return Decision(yandex=True)


SWEEP_EVERY = timedelta(seconds=60)
SWEEP_NEXT_KEY = f"{DISPATCH_SWEEP}:next"
log = logging.getLogger("app.dispatch")


class DispatchRepo(Protocol):
    async def lock_store(self, store_id: str) -> None: ...

    async def attempted(self, store_id: str, order_id: str) -> bool: ...

    async def candidates(self, store_id: str) -> list[Candidate]: ...

    async def yandex_only(self, store_id: str, zone_id: str | None) -> bool: ...

    async def waiting(self, store_id: str) -> list[str]: ...

    async def set_hold(self, store_id: str, order_id: str, hold: str | None) -> None: ...

    async def hold_if_waiting(self, store_id: str, order_id: str, hold: str) -> None: ...


@dataclass
class DispatchDeps:
    repo: DispatchRepo
    deliveries: DeliveryService
    settings: SettingsReader
    jobs: JobsService
    clock: Clock


async def read_rules(settings: SettingsReader, store_id: str) -> DispatchRules:
    mode = await settings.get(MODE, store_id)
    token = await settings.get(TOKEN, store_id)
    return DispatchRules(
        enabled=bool(await settings.get(AUTO_ENABLED, store_id)),
        own_max_active=int(await settings.get(OWN_MAX_ACTIVE, store_id) or 1),
        yandex_fallback=bool(await settings.get(YANDEX_FALLBACK, store_id)),
        yandex_after=timedelta(
            minutes=int(await settings.get(YANDEX_AFTER_MINUTES, store_id) or 0)
        ),
        yandex_api=bool(await settings.get(ENABLED, store_id))
        and mode == API
        and isinstance(token, str)
        and bool(token.strip()),
        cod_allowed=bool(await settings.get(COD_ALLOWED, store_id)),
    )


async def book_next_sweep(deps: DispatchDeps, store_id: str) -> None:
    await deps.jobs.enqueue(
        DISPATCH_SWEEP,
        {},
        store_id,
        run_at=deps.clock.now() + SWEEP_EVERY,
        dedupe_key=SWEEP_NEXT_KEY,
    )


async def kick_sweep(jobs: JobsService, store_id: str) -> None:
    await jobs.enqueue(DISPATCH_SWEEP, {}, store_id, dedupe_key=DISPATCH_SWEEP_KICK_KEY)


async def enqueue_auto(jobs: JobsService, store_id: str, order_id: str) -> None:
    await jobs.enqueue(
        DISPATCH_AUTO, {"order_id": order_id}, store_id, dedupe_key=f"{DISPATCH_AUTO}:{order_id}"
    )


@dataclass
class AutoDispatcher:
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]]
    deps: Callable[[Any], DispatchDeps]

    async def run(self, store_id: str, order_id: str) -> Decision:
        try:
            return await self.apply(store_id, order_id)
        except DomainError as failure:
            log.warning("auto dispatch failed", extra={"order_id": order_id, "code": failure.code})
        async with self.unit_of_work() as session:
            await self.deps(session).repo.hold_if_waiting(store_id, order_id, Hold.ERROR.value)
        return Decision(hold=Hold.ERROR)

    async def apply(self, store_id: str, order_id: str) -> Decision:
        async with self.unit_of_work() as session:
            deps = self.deps(session)
            service = deps.deliveries
            await deps.repo.lock_store(store_id)
            await service.repo.lock_order(store_id, order_id)
            rules = await read_rules(deps.settings, store_id)
            order = await service.status.orders.get(store_id, order_id)
            if (
                not rules.enabled
                or order is None
                or order.status != OrderStatus.PACKED.value
                or await service.repo.active_for_order(store_id, order_id) is not None
            ):
                await deps.repo.set_hold(store_id, order_id, None)
                return NOTHING
            if await deps.repo.attempted(store_id, order_id):
                await deps.repo.set_hold(store_id, order_id, Hold.NEEDS_OPERATOR.value)
                return Decision(hold=Hold.NEEDS_OPERATOR)
            target = DispatchOrder(
                order.packed_at,
                await deps.repo.yandex_only(store_id, order.delivery_zone_id),
                amount_to_collect(order),
            )
            candidates = await deps.repo.candidates(store_id)
            decision = decide(target, candidates, rules, deps.clock.now())
            actor = OrderActor(store_id, None, frozenset({Actor.SYSTEM}))
            if decision.courier_id is not None:
                await service.assign(order_id, decision.courier_id, actor, auto=True)
            elif decision.yandex:
                await service.assign_yandex(order_id, None, None, None, actor, auto=True)
            await deps.repo.set_hold(
                store_id, order_id, decision.hold.value if decision.hold else None
            )
            if decision.hold is not None:
                await book_next_sweep(deps, store_id)
            return decision

    async def sweep(self, store_id: str) -> list[str]:
        async with self.unit_of_work() as session:
            deps = self.deps(session)
            if not await deps.settings.get(AUTO_ENABLED, store_id):
                return []
            waiting = await deps.repo.waiting(store_id)
            if waiting:
                await book_next_sweep(deps, store_id)
        for order_id in waiting:
            await self.run(store_id, order_id)
        return waiting


def auto_handler(dispatcher: Callable[[Any], AutoDispatcher]) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        order_id = payload.get("order_id")
        if not isinstance(order_id, str):
            return
        await dispatcher(context.unit_of_work).run(context.store_id, order_id)

    return handle


def sweep_handler(dispatcher: Callable[[Any], AutoDispatcher]) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        await dispatcher(context.unit_of_work).sweep(context.store_id)

    return handle
