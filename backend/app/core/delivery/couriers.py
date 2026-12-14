from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from enum import StrEnum
from typing import Protocol

from app.core.accounts.errors import PhoneInvalid
from app.core.accounts.phone import normalise_phone
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.delivery.errors import (
    DeliveryAlreadyPickedUp,
    DeliveryCashInvalid,
    DeliveryCourierInvalid,
    DeliveryForbidden,
    DeliveryIllegalState,
    DeliveryNotFound,
    DeliveryOrderNotReady,
    DeliveryOutsideInvalid,
    DeliveryPickerAssignDisabled,
    DeliveryPrepaymentRequired,
    DeliveryProblemInvalid,
    DeliverySelfDeliveryDisabled,
    DeliveryWrongProvider,
    DeliveryYandexApiManaged,
    DeliveryYandexDisabled,
)
from app.core.delivery.link import LINK_ENABLED, LINK_HOURS, link_url, new_link_token
from app.core.delivery.prepayment import COD_ALLOWED, ENABLED
from app.core.delivery.providers import yandex_provider
from app.core.delivery.yandex import (
    TRACKING_HOSTS,
    TRACKING_JOB,
    YANDEX,
    allowed_hosts,
    clean_external_id,
    tracking_dedupe,
    valid_fee,
    valid_tracking_url,
)
from app.core.delivery.yandex_api import BOOK_JOB, BOOKING_API, CANCEL_JOB
from app.core.delivery.yandex_location import require_locations
from app.core.fulfilment.packing import amount_to_collect
from app.core.ids import new_id
from app.core.inventory.ports import SettingsReader
from app.core.jobs.registry import COURIER_CARD, DISPATCH_SWEEP, DISPATCH_SWEEP_KICK_KEY
from app.core.jobs.service import JobsService
from app.core.orders.errors import OrderNotFound
from app.core.orders.machine import Actor, OrderEventKind
from app.core.orders.placement import Order, OrderStatus
from app.core.orders.status import OrderActor, OrderStatusService, PersonRef
from app.core.timezone import STORE_TIME_ZONE

OWN = "own"
OUTSIDE = "outside"
OUTSIDE_RULE = "outside"
OUTSIDE_NAME_MIN = 2
OUTSIDE_NAME_MAX = 80
WEBAPP_URL = "telegram.webapp_url"
CASH_MAX = 2**53 - 1
NOTE_MAX = 500
DISPATCHERS = frozenset({Actor.OPERATOR, Actor.ADMIN})
SELF_DELIVERY = "delivery.self_delivery_enabled"
PICKER_ASSIGN = "delivery.picker_can_assign"
SENDERS = DISPATCHERS | {Actor.PICKER}
SELF_RULE = "self"
SELF_TAKERS = frozenset({Actor.ADMIN, Actor.OPERATOR, Actor.PICKER, Actor.COURIER})


class DeliveryStatus(StrEnum):
    ASSIGNED = "assigned"
    PICKED_UP = "picked_up"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REASSIGNED = "reassigned"


class ProblemReason(StrEnum):
    NO_ANSWER = "no_answer"
    WRONG_ADDRESS = "wrong_address"
    REFUSED = "refused"
    OTHER = "other"


ACTIVE = frozenset({DeliveryStatus.ASSIGNED.value, DeliveryStatus.PICKED_UP.value})


@dataclass
class Delivery:
    id: str
    store_id: str
    order_id: str
    courier_id: str | None
    status: str
    assigned_at: datetime
    assigned_by: str | None
    provider: str = OWN
    tracking_url: str | None = None
    external_id: str | None = None
    fee: int | None = None
    picked_up_at: datetime | None = None
    delivered_at: datetime | None = None
    failed_at: datetime | None = None
    problem_reason: str | None = None
    problem_note: str | None = None
    cash_expected: int | None = None
    cash_collected: int | None = None
    booking: str = "manual"
    external_status: str | None = None
    external_version: int | None = None
    auto: bool = False
    courier_name: str | None = None
    courier_phone: str | None = None
    link_token: str | None = None
    link_expires_at: datetime | None = None


@dataclass(frozen=True)
class Courier:
    id: str
    name: str | None
    telegram_linked: bool
    active_deliveries: int
    on_shift: bool = False


@dataclass(frozen=True)
class DeliveryView:
    delivery: Delivery
    courier: PersonRef | None
    order: Order
    customer: PersonRef
    amount_to_collect: int
    link_url: str | None = None


@dataclass(frozen=True)
class SendState:
    order_status: str
    view: DeliveryView | None


class DeliveryRepo(Protocol):
    async def lock_order(self, store_id: str, order_id: str) -> None: ...

    async def couriers(self, store_id: str) -> list[Courier]: ...

    async def courier(self, store_id: str, user_id: str) -> Courier | None: ...

    async def set_on_shift(self, store_id: str, user_id: str, on_shift: bool) -> None: ...

    async def get(self, store_id: str, delivery_id: str) -> Delivery | None: ...

    async def by_link_token(self, token: str) -> Delivery | None: ...

    async def active_for_order(self, store_id: str, order_id: str) -> Delivery | None: ...

    async def latest_for_order(self, store_id: str, order_id: str) -> Delivery | None: ...

    async def active_api(self, store_id: str) -> list[Delivery]: ...

    async def for_courier(
        self, store_id: str, courier_id: str, done_since: datetime
    ) -> list[Delivery]: ...

    async def add(self, delivery: Delivery) -> None: ...

    async def save(self, delivery: Delivery) -> None: ...


class CashRecorder(Protocol):
    async def record_cash(
        self,
        order: Order,
        delivery_id: str,
        amount: int,
        actor: OrderActor,
        note: str | None = None,
    ) -> object: ...


def clean_note(note: str | None) -> str | None:
    if note is None:
        return None
    text = " ".join(note.split())
    if len(text) > NOTE_MAX:
        raise DeliveryProblemInvalid(fields={"note": "length"})
    return text or None


def clean_outside(name: object, phone: object) -> tuple[str, str]:
    fields: dict[str, str] = {}
    text = " ".join(name.split()) if isinstance(name, str) else ""
    if not OUTSIDE_NAME_MIN <= len(text) <= OUTSIDE_NAME_MAX:
        fields["name"] = "length"
    number = ""
    try:
        number = normalise_phone(phone if isinstance(phone, str) else "")
    except PhoneInvalid:
        fields["phone"] = "invalid"
    if fields:
        raise DeliveryOutsideInvalid(fields=fields)
    return text, number


def valid_cash(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= CASH_MAX:
        raise DeliveryCashInvalid(fields={"cash_collected": "invalid"})
    return value


@dataclass
class DeliveryService:
    repo: DeliveryRepo
    status: OrderStatusService
    jobs: JobsService
    audit: AuditService
    clock: Clock
    cash: CashRecorder | None = None
    settings: SettingsReader | None = None

    async def setting(self, key: str, store_id: str) -> object:
        return await self.settings.get(key, store_id) if self.settings else None

    async def assign_yandex(
        self,
        order_id: str,
        tracking_url: str | None,
        external_id: str | None,
        fee: int | None,
        actor: OrderActor,
        auto: bool = False,
    ) -> DeliveryView:
        self.dispatcher(actor, auto)
        store_id = actor.store_id
        if not await self.setting(ENABLED, store_id):
            raise DeliveryYandexDisabled()
        provider = await yandex_provider(self.settings, store_id)
        api = provider.booking == BOOKING_API
        url = (
            None
            if api
            else valid_tracking_url(
                tracking_url, allowed_hosts(await self.setting(TRACKING_HOSTS, store_id))
            )
        )
        ref = clean_external_id(external_id)
        cost = valid_fee(fee)
        await self.repo.lock_order(store_id, order_id)
        order = await self.status.orders.lock(store_id, order_id)
        if order is None:
            raise OrderNotFound()
        active = await self.repo.active_for_order(store_id, order_id)
        if active is not None and active.status == DeliveryStatus.PICKED_UP.value:
            raise DeliveryAlreadyPickedUp()
        if order.status not in (OrderStatus.PACKED.value, OrderStatus.DELIVERY_FAILED.value):
            raise DeliveryOrderNotReady(fields={"status": order.status})
        await self.prepaid(order, store_id)
        if api and self.settings is not None:
            await require_locations(self.settings, store_id, order)
        booking = await provider.book(order_id, url, ref, cost)
        url = booking.tracking_url or url
        ref, cost = booking.external_id, booking.fee
        if api and active is not None and active.provider == YANDEX:
            if active.booking == BOOKING_API and not active.external_id:
                await self.enqueue_book(active)
            return await self.view(active)
        if active is not None and active.provider == YANDEX:
            before = {
                "tracking_url": active.tracking_url,
                "external_id": active.external_id,
                "fee": active.fee,
            }
            active.tracking_url, active.external_id, active.fee = url, ref, cost
            await self.repo.save(active)
            await self.audit.record(
                "delivery.yandex_update",
                "delivery",
                active.id,
                before,
                {"tracking_url": url, "external_id": ref, "fee": cost},
                store_id=store_id,
            )
            await self.tracking(active)
            return await self.view(active)
        if active is not None:
            active.status = DeliveryStatus.REASSIGNED.value
            await self.repo.save(active)
            await self.card(active)
        delivery = Delivery(
            new_id(),
            store_id,
            order_id,
            None,
            DeliveryStatus.ASSIGNED.value,
            self.clock.now(),
            actor.user_id,
            YANDEX,
            url,
            ref,
            cost,
            booking=booking.booking,
            auto=auto,
        )
        await self.repo.add(delivery)
        await self.audit.record(
            "delivery.assign",
            "delivery",
            delivery.id,
            {"courier_id": active.courier_id, "provider": active.provider} if active else None,
            {
                "order_id": order_id,
                "provider": YANDEX,
                "tracking_url": url,
                "external_id": ref,
                "fee": cost,
                "booking": delivery.booking,
                "rule": "auto" if auto else "manual",
            },
            store_id=store_id,
        )
        if api:
            await self.enqueue_book(delivery)
        await self.tracking(delivery)
        return await self.view(delivery)

    async def enqueue_book(self, delivery: Delivery) -> None:
        await self.jobs.enqueue(
            BOOK_JOB,
            {"delivery_id": delivery.id},
            delivery.store_id,
            dedupe_key=f"{BOOK_JOB}:{delivery.id}",
        )

    async def prepaid(self, order: Order, store_id: str) -> None:
        due = amount_to_collect(order)
        if due > 0 and not await self.setting(COD_ALLOWED, store_id):
            raise DeliveryPrepaymentRequired(fields={"amount_due": str(due)})

    async def tracking(self, delivery: Delivery) -> None:
        if delivery.tracking_url is None:
            return
        await self.jobs.enqueue(
            TRACKING_JOB,
            {"delivery_id": delivery.id, "tracking_url": delivery.tracking_url},
            delivery.store_id,
            dedupe_key=tracking_dedupe(delivery.id, delivery.tracking_url),
        )

    async def couriers(self, actor: OrderActor) -> list[Courier]:
        self.dispatcher(actor)
        return await self.repo.couriers(actor.store_id)

    async def assign(
        self, order_id: str, courier_id: str, actor: OrderActor, auto: bool = False
    ) -> DeliveryView:
        self.dispatcher(actor, auto)
        return await self.give(order_id, courier_id, actor, "auto" if auto else "manual")

    async def assign_outside(
        self, order_id: str, name: object, phone: object, actor: OrderActor
    ) -> DeliveryView:
        self.dispatcher(actor)
        outside = clean_outside(name, phone)
        view = await self.give(order_id, None, actor, OUTSIDE_RULE, outside)
        return await self.picked_up(view.delivery.id, actor)

    async def sender(self, actor: OrderActor) -> OrderActor:
        if actor.actors & DISPATCHERS:
            return actor
        if Actor.PICKER not in actor.actors:
            raise DeliveryForbidden()
        if not await self.setting(PICKER_ASSIGN, actor.store_id):
            raise DeliveryPickerAssignDisabled()
        # AI-CONTEXT: a picker allowed to send acts as an operator for this one call only.
        return replace(actor, actors=frozenset({Actor.OPERATOR}))

    async def send_couriers(self, actor: OrderActor) -> list[Courier]:
        return await self.couriers(await self.sender(actor))

    async def send(self, order_id: str, courier_id: str, actor: OrderActor) -> SendState:
        view = await self.assign(order_id, courier_id, await self.sender(actor))
        return SendState(view.order.status, view)

    async def send_outside(
        self, order_id: str, name: object, phone: object, actor: OrderActor
    ) -> SendState:
        view = await self.assign_outside(order_id, name, phone, await self.sender(actor))
        return SendState(view.order.status, view)

    async def sent(self, order_id: str, actor: OrderActor) -> SendState:
        if not actor.actors & SENDERS:
            raise DeliveryForbidden()
        order = await self.status.orders.get(actor.store_id, order_id)
        if order is None:
            raise OrderNotFound()
        return SendState(order.status, await self.for_order(order_id, actor))

    async def take(self, order_id: str, actor: OrderActor) -> DeliveryView:
        if actor.user_id is None or not actor.actors & SELF_TAKERS:
            raise DeliveryForbidden()
        if not await self.setting(SELF_DELIVERY, actor.store_id):
            raise DeliverySelfDeliveryDisabled()
        view = await self.give(order_id, actor.user_id, actor, SELF_RULE)
        return await self.picked_up(view.delivery.id, actor)

    async def give(
        self,
        order_id: str,
        courier_id: str | None,
        actor: OrderActor,
        rule: str,
        outside: tuple[str, str] | None = None,
    ) -> DeliveryView:
        own = rule == SELF_RULE
        await self.repo.lock_order(actor.store_id, order_id)
        order = await self.status.orders.lock(actor.store_id, order_id)
        if order is None:
            raise OrderNotFound()
        if outside is None and courier_id is None:
            raise DeliveryCourierInvalid(fields={"courier_id": "invalid"})
        if (
            courier_id is not None
            and not own
            and await self.repo.courier(actor.store_id, courier_id) is None
        ):
            raise DeliveryCourierInvalid(fields={"courier_id": "invalid"})
        active = await self.repo.active_for_order(actor.store_id, order_id)
        if active is not None and active.status == DeliveryStatus.PICKED_UP.value:
            if own and active.courier_id == courier_id:
                return await self.view(active)
            if outside is not None and self.same_outside(active, outside):
                return await self.view(active)
            raise DeliveryAlreadyPickedUp()
        ready = order.status in (OrderStatus.PACKED.value, OrderStatus.DELIVERY_FAILED.value) or (
            order.status == OrderStatus.OUT_FOR_DELIVERY.value and active is not None
        )
        if not ready:
            raise DeliveryOrderNotReady(fields={"status": order.status})
        if active is not None and courier_id is not None and active.courier_id == courier_id:
            return await self.view(active)
        now = self.clock.now()
        hours = await self.setting(LINK_HOURS, actor.store_id)
        if active is not None:
            active.status = DeliveryStatus.REASSIGNED.value
            await self.repo.save(active)
            await self.card(active)
            await enqueue_yandex_cancel(self.jobs, active)
        delivery = Delivery(
            new_id(),
            actor.store_id,
            order_id,
            courier_id,
            DeliveryStatus.ASSIGNED.value,
            now,
            actor.user_id,
            OUTSIDE if outside else OWN,
            auto=rule == "auto",
            courier_name=outside[0] if outside else None,
            courier_phone=outside[1] if outside else None,
            link_token=new_link_token(),
            link_expires_at=now + timedelta(hours=hours if isinstance(hours, int) else 48),
        )
        await self.repo.add(delivery)
        await self.audit.record(
            "delivery.assign",
            "delivery",
            delivery.id,
            {"courier_id": active.courier_id, "provider": active.provider} if active else None,
            {
                "order_id": order_id,
                "courier_id": courier_id,
                "provider": delivery.provider,
                "rule": rule,
                "courier_name": delivery.courier_name,
                "courier_phone": delivery.courier_phone,
            },
            store_id=actor.store_id,
        )
        await self.card(delivery)
        return await self.view(delivery)

    async def picked_up(self, delivery_id: str, actor: OrderActor) -> DeliveryView:
        delivery, order = await self.locked(delivery_id, actor)
        self.manual_step(delivery, actor)
        if delivery.status == DeliveryStatus.PICKED_UP.value:
            return await self.view(delivery)
        if delivery.status != DeliveryStatus.ASSIGNED.value:
            raise DeliveryIllegalState(fields={"status": delivery.status})
        if delivery.provider == YANDEX:
            await self.prepaid(order, actor.store_id)
        if order.status == OrderStatus.PACKED.value:
            await self.status.transition(
                order.id, OrderEventKind.DISPATCH.value, self.mover(delivery, actor)
            )
        elif order.status == OrderStatus.DELIVERY_FAILED.value:
            await self.status.transition(
                order.id, OrderEventKind.REDISPATCH.value, self.mover(delivery, actor)
            )
        elif order.status != OrderStatus.OUT_FOR_DELIVERY.value:
            raise DeliveryOrderNotReady(fields={"status": order.status})
        delivery.status = DeliveryStatus.PICKED_UP.value
        delivery.picked_up_at = self.clock.now()
        await self.finish(delivery, actor, "delivery.picked_up")
        return await self.view(delivery)

    async def delivered(
        self, delivery_id: str, cash_collected: int | None, actor: OrderActor
    ) -> DeliveryView:
        delivery, order = await self.locked(delivery_id, actor)
        self.manual_step(delivery, actor)
        if delivery.status == DeliveryStatus.DELIVERED.value:
            return await self.view(delivery)
        if delivery.status != DeliveryStatus.PICKED_UP.value:
            raise DeliveryIllegalState(fields={"status": delivery.status})
        if delivery.provider == YANDEX:
            await self.prepaid(order, actor.store_id)
        expected = amount_to_collect(order)
        if expected == 0:
            if cash_collected not in (None, 0):
                raise DeliveryCashInvalid(fields={"cash_collected": "nothing_to_collect"})
            cash = 0
        else:
            cash = expected if cash_collected is None else valid_cash(cash_collected)
        await self.status.transition(
            order.id, OrderEventKind.DELIVER.value, self.mover(delivery, actor)
        )
        delivery.status = DeliveryStatus.DELIVERED.value
        delivery.delivered_at = self.clock.now()
        delivery.cash_expected = expected
        delivery.cash_collected = cash
        await self.finish(delivery, actor, "delivery.delivered", force=cash != expected)
        if self.cash is not None:
            note = "Yandex" if delivery.provider == YANDEX else None
            await self.cash.record_cash(order, delivery.id, cash, actor, note)
        return await self.view(delivery)

    async def problem(
        self, delivery_id: str, reason: str, note: str | None, actor: OrderActor
    ) -> DeliveryView:
        try:
            problem = ProblemReason(reason)
        except ValueError as error:
            raise DeliveryProblemInvalid(fields={"reason": "invalid"}) from error
        text = clean_note(note)
        delivery, order = await self.locked(delivery_id, actor)
        self.manual_step(delivery, actor)
        if delivery.status == DeliveryStatus.FAILED.value:
            return await self.view(delivery)
        if delivery.status != DeliveryStatus.PICKED_UP.value:
            raise DeliveryIllegalState(fields={"status": delivery.status})
        await self.status.transition(
            order.id,
            OrderEventKind.FAIL_DELIVERY.value,
            self.mover(delivery, actor),
            problem.value,
        )
        delivery.status = DeliveryStatus.FAILED.value
        delivery.failed_at = self.clock.now()
        delivery.problem_reason = problem.value
        delivery.problem_note = text
        await self.finish(delivery, actor, "delivery.problem")
        return await self.view(delivery)

    async def failed_before_pickup(
        self, delivery_id: str, note: str, actor: OrderActor
    ) -> DeliveryView:
        delivery, _order = await self.locked(delivery_id, actor)
        if delivery.status != DeliveryStatus.ASSIGNED.value:
            return await self.view(delivery)
        delivery.status = DeliveryStatus.FAILED.value
        delivery.failed_at = self.clock.now()
        delivery.problem_reason = ProblemReason.OTHER.value
        delivery.problem_note = clean_note(note)
        await self.finish(delivery, actor, "delivery.problem")
        return await self.view(delivery)

    async def yandex(self, order_id: str, actor: OrderActor) -> str:
        self.dispatcher(actor)
        delivery = await self.repo.latest_for_order(actor.store_id, order_id)
        if delivery is None:
            raise DeliveryNotFound()
        if delivery.provider != YANDEX:
            raise DeliveryWrongProvider()
        return delivery.id

    async def yandex_picked_up(self, order_id: str, actor: OrderActor) -> DeliveryView:
        return await self.picked_up(await self.yandex(order_id, actor), actor)

    async def yandex_delivered(self, order_id: str, actor: OrderActor) -> DeliveryView:
        return await self.delivered(await self.yandex(order_id, actor), None, actor)

    async def yandex_failed(
        self, order_id: str, reason: str, note: str | None, actor: OrderActor
    ) -> DeliveryView:
        return await self.problem(await self.yandex(order_id, actor), reason, note, actor)

    async def on_shift(self, actor: OrderActor) -> bool:
        if actor.user_id is None:
            return False
        courier = await self.repo.courier(actor.store_id, actor.user_id)
        return courier.on_shift if courier else False

    async def set_shift(self, on_shift: bool, actor: OrderActor) -> bool:
        if actor.user_id is None or Actor.COURIER not in actor.actors:
            raise DeliveryForbidden()
        courier = await self.repo.courier(actor.store_id, actor.user_id)
        if courier is None:
            raise DeliveryForbidden()
        if courier.on_shift == on_shift:
            return on_shift
        await self.repo.set_on_shift(actor.store_id, actor.user_id, on_shift)
        await self.audit.record(
            "courier.shift",
            "user",
            actor.user_id,
            {"on_shift": courier.on_shift},
            {"on_shift": on_shift},
            store_id=actor.store_id,
        )
        if on_shift:
            await self.jobs.enqueue(
                DISPATCH_SWEEP, {}, actor.store_id, dedupe_key=DISPATCH_SWEEP_KICK_KEY
            )
        return on_shift

    async def mine(self, actor: OrderActor) -> list[DeliveryView]:
        if actor.user_id is None:
            return []
        today = datetime.combine(self.clock.now().astimezone(STORE_TIME_ZONE).date(), time.min)
        since = today.replace(tzinfo=STORE_TIME_ZONE)
        rows = await self.repo.for_courier(actor.store_id, actor.user_id, since)
        return [await self.view(d) for d in rows]

    async def for_order(self, order_id: str, actor: OrderActor) -> DeliveryView | None:
        delivery = await self.repo.latest_for_order(actor.store_id, order_id)
        return await self.view(delivery) if delivery else None

    async def get(self, delivery_id: str, actor: OrderActor) -> DeliveryView:
        delivery = await self.repo.get(actor.store_id, delivery_id)
        if delivery is None or not self.owns(delivery, actor):
            raise DeliveryNotFound()
        if not actor.actors & DISPATCHERS:
            mine = await self.mine(actor)
            if delivery.id not in {v.delivery.id for v in mine}:
                raise DeliveryNotFound()
        return await self.view(delivery)

    def same_outside(self, delivery: Delivery, outside: tuple[str, str]) -> bool:
        return (
            delivery.provider == OUTSIDE
            and (delivery.courier_name, delivery.courier_phone) == outside
        )

    def dispatcher(self, actor: OrderActor, auto: bool = False) -> None:
        if auto and Actor.SYSTEM in actor.actors:
            return
        if not actor.actors & DISPATCHERS:
            raise DeliveryForbidden()

    def manual_step(self, delivery: Delivery, actor: OrderActor) -> None:
        if delivery.booking == BOOKING_API and Actor.SYSTEM not in actor.actors:
            raise DeliveryYandexApiManaged()

    def owns(self, delivery: Delivery, actor: OrderActor) -> bool:
        return (
            bool(actor.actors & DISPATCHERS)
            or self.own_courier(delivery, actor)
            or (Actor.SYSTEM in actor.actors and delivery.booking == BOOKING_API)
        )

    def own_courier(self, delivery: Delivery, actor: OrderActor) -> bool:
        return (
            actor.user_id is not None
            and delivery.courier_id == actor.user_id
            and bool(actor.actors & SELF_TAKERS)
        )

    def mover(self, delivery: Delivery, actor: OrderActor) -> OrderActor:
        # AI-CONTEXT: a picker who took the delivery moves the order as its courier only.
        if self.own_courier(delivery, actor) and not actor.actors & DISPATCHERS:
            return replace(actor, actors=frozenset({Actor.COURIER}))
        return actor

    async def locked(self, delivery_id: str, actor: OrderActor) -> tuple[Delivery, Order]:
        found = await self.repo.get(actor.store_id, delivery_id)
        if found is None or not self.owns(found, actor):
            raise DeliveryNotFound()
        await self.repo.lock_order(actor.store_id, found.order_id)
        order = await self.status.orders.lock(actor.store_id, found.order_id)
        delivery = await self.repo.get(actor.store_id, delivery_id)
        if delivery is None or order is None or not self.owns(delivery, actor):
            raise DeliveryNotFound()
        return delivery, order

    async def finish(
        self, delivery: Delivery, actor: OrderActor, action: str, force: bool = False
    ) -> None:
        await self.repo.save(delivery)
        on_behalf = Actor.SYSTEM in actor.actors or (
            actor.user_id != delivery.courier_id and bool(actor.actors & DISPATCHERS)
        )
        if on_behalf or force:
            await self.audit.record(
                action,
                "delivery",
                delivery.id,
                None,
                {
                    "order_id": delivery.order_id,
                    "status": delivery.status,
                    "courier_id": delivery.courier_id,
                    "cash_expected": delivery.cash_expected,
                    "cash_collected": delivery.cash_collected,
                    "problem_reason": delivery.problem_reason,
                },
                store_id=actor.store_id,
            )
        await self.card(delivery)
        if delivery.status in (DeliveryStatus.DELIVERED.value, DeliveryStatus.FAILED.value):
            await self.jobs.enqueue(
                DISPATCH_SWEEP, {}, delivery.store_id, dedupe_key=DISPATCH_SWEEP_KICK_KEY
            )

    async def card(self, delivery: Delivery) -> None:
        if delivery.provider != OWN:
            return
        await enqueue_card(self.jobs, delivery)

    async def view(self, delivery: Delivery) -> DeliveryView:
        order = await self.status.orders.get(delivery.store_id, delivery.order_id)
        if order is None:
            raise DeliveryNotFound()
        courier = (
            (await self.status.orders.person(delivery.store_id, delivery.courier_id))
            or PersonRef(delivery.courier_id, None)
            if delivery.courier_id
            else None
        )
        customer = await self.status.orders.person(delivery.store_id, order.customer_id)
        return DeliveryView(
            replace(delivery),
            courier,
            order,
            customer or PersonRef(order.customer_id, None),
            amount_to_collect(order),
            await self.staff_link(delivery),
        )

    async def staff_link(self, delivery: Delivery) -> str | None:
        if (
            delivery.link_token is None
            or delivery.link_expires_at is None
            or delivery.link_expires_at <= self.clock.now()
            or delivery.status in (DeliveryStatus.REASSIGNED.value, DeliveryStatus.CANCELLED.value)
            or not await self.setting(LINK_ENABLED, delivery.store_id)
        ):
            return None
        base = await self.setting(WEBAPP_URL, delivery.store_id)
        return link_url(str(base or ""), delivery.link_token)


async def enqueue_card(jobs: JobsService, delivery: Delivery) -> None:
    await jobs.enqueue(
        COURIER_CARD,
        {"delivery_id": delivery.id, "status": delivery.status},
        delivery.store_id,
        dedupe_key=f"{COURIER_CARD}:{delivery.id}:{delivery.status}",
    )


async def enqueue_yandex_cancel(jobs: JobsService, delivery: Delivery) -> None:
    if delivery.booking != BOOKING_API or not delivery.external_id:
        return
    await jobs.enqueue(
        CANCEL_JOB,
        {"delivery_id": delivery.id},
        delivery.store_id,
        dedupe_key=f"{CANCEL_JOB}:{delivery.id}",
    )


@dataclass
class ActiveDeliveryCloser:
    repo: DeliveryRepo
    jobs: JobsService

    async def close_active(self, store_id: str, order_id: str) -> None:
        active = await self.repo.active_for_order(store_id, order_id)
        if active is None:
            return
        active.status = DeliveryStatus.CANCELLED.value
        await self.repo.save(active)
        if active.provider == OWN:
            await enqueue_card(self.jobs, active)
        await enqueue_yandex_cancel(self.jobs, active)
