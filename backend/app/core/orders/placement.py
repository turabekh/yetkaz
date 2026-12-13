from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol

from app.core.accounts.addresses import Address, AddressService
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.delivery.errors import DeliveryOutside
from app.core.delivery.prepayment import requires_prepayment
from app.core.delivery.zones import DeliveryQuote, DeliveryZoneService
from app.core.flags.service import FlagsService
from app.core.ids import new_id
from app.core.inventory.entities import ReservationLine
from app.core.inventory.ports import SettingsReader
from app.core.inventory.service import InventoryService
from app.core.jobs.registry import ORDER_NOTIFY, ORDER_STAFF_ALERT
from app.core.jobs.service import JobsService
from app.core.notifications.staff_alerts import staff_alert_dedupe_key
from app.core.orders.cart import CartLine, CartOwner, CartService
from app.core.orders.errors import (
    OrderBelowMinimum,
    OrderCartEmpty,
    OrderImpersonationBlocked,
    OrderingPaused,
    OrderInsufficientStock,
    OrderLinesUnavailable,
    OrderNotFound,
    OrderOutsideZones,
    OrderPaymentInvalid,
    OrderPrepaymentRequired,
    OrderTotalChanged,
)
from app.core.orders.payment_due import amount_due
from app.core.payments.click_config import click_available, click_config, click_link
from app.core.payments.errors import ClickUnavailable, PaymeUnavailable
from app.core.payments.payme_config import payme_available, payme_config, payme_link

FIRST_NUMBER = 1001
NOTE_MAX = 500
ORDER_REF = "order"
PLACE_EVENT = "place"
CANCEL_EVENT = "cancel"
TRANSFER_CARD_KEY = "payment.transfer_card"
WEBAPP_URL_KEY = "telegram.webapp_url"


class OrderStatus(StrEnum):
    CONFIRMED = "confirmed"
    PICKING = "picking"
    AWAITING_CUSTOMER = "awaiting_customer"
    PACKED = "packed"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    DELIVERY_FAILED = "delivery_failed"
    CANCELLED = "cancelled"


class SubstitutionPolicy(StrEnum):
    CALL_ME = "call_me"
    BEST_MATCH = "best_match"
    NO_SUBSTITUTE = "no_substitute"


class OrderPayment(StrEnum):
    CASH = "cash"
    TRANSFER = "transfer"
    CLICK = "click"
    PAYME = "payme"


@dataclass(frozen=True)
class ApprovalRequest:
    id: str
    store_id: str
    order_id: str
    order_item_id: str
    kind: str
    proposed_qty: Decimal
    proposed_line_total: int
    status: str
    created_by: str | None
    created_at: datetime
    answered_at: datetime | None = None
    answered_by: str | None = None
    substitute_product_id: str | None = None
    substitute_unit_price: int | None = None
    expires_at: datetime | None = None
    telegram_chat_id: int | None = None
    telegram_message_id: int | None = None
    substitute_name_uz: str | None = None
    substitute_name_ru: str | None = None
    substitute_unit: str | None = None


@dataclass
class OrderItem:
    id: str
    store_id: str
    order_id: str
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    step: Decimal
    is_weighed: bool
    requested_qty: Decimal
    unit_price: int
    line_total: int
    sort: int
    status: str = "pending"
    picked_qty: Decimal | None = None
    weight_approval: str | None = None
    substitute_for: str | None = None
    request: ApprovalRequest | None = None
    returned_qty: Decimal = Decimal("0.000")


@dataclass
class Order:
    id: str
    store_id: str
    number: int
    customer_id: str
    status: str
    source: str
    substitution_policy: str
    payment_method: str
    payment_status: str
    address: dict[str, Any]
    delivery_zone_id: str | None
    delivery_zone_name: str | None
    subtotal: int
    delivery_fee: int
    total: int
    note: str | None
    client_id: str
    placed_at: datetime
    items: list[OrderItem] = field(default_factory=list)
    original_subtotal: int | None = None
    bag_count: int | None = None
    packed_at: datetime | None = None
    packed_by: str | None = None
    amount_paid: int = 0
    cancelled_at: datetime | None = None
    cancelled_by: str | None = None
    cancel_reason: str | None = None


@dataclass(frozen=True)
class OrderEvent:
    id: str
    store_id: str
    order_id: str
    from_status: str | None
    to_status: str
    event: str
    actor_id: str | None
    created_at: datetime
    note: str | None = None


@dataclass(frozen=True)
class TrackingStep:
    status: str
    at: datetime
    reason: str | None = None


@dataclass(frozen=True)
class OrderTracking:
    order: Order
    timeline: list[TrackingStep]
    version: str
    tracking_url: str | None = None
    delivery_provider: str | None = None


@dataclass(frozen=True)
class OrderStatusSnapshot:
    status: str
    version: str


@dataclass(frozen=True)
class PlaceRequest:
    client_id: str
    address_id: str
    substitution_policy: SubstitutionPolicy
    payment_method: OrderPayment
    note: str | None = None
    expected_total: int | None = None
    source: str = "catalog"


@dataclass(frozen=True)
class CheckoutOptions:
    payment_methods: list[str]
    transfer_card: str | None
    min_total: int
    substitution_policies: list[str]
    default_address: Address | None
    ordering_enabled: bool = True
    store_phone: str | None = None
    click_available: bool = False
    payme_available: bool = False


class OrderRepo(Protocol):
    async def tracking_link(self, store_id: str, order_id: str) -> tuple[str, str] | None: ...

    async def lock_placement(self, store_id: str) -> None: ...

    async def by_client_id(self, store_id: str, client_id: str) -> Order | None: ...

    async def next_number(self, store_id: str) -> int: ...

    async def add(self, order: Order, event: OrderEvent) -> None: ...

    async def get_for_customer(
        self, store_id: str, customer_id: str, order_id: str
    ) -> Order | None: ...

    async def list_for_customer(
        self, store_id: str, customer_id: str, limit: int, before: str | None
    ) -> list[Order]: ...

    async def events(self, store_id: str, order_id: str) -> list[OrderEvent]: ...

    async def status_for_customer(
        self, store_id: str, customer_id: str, order_id: str
    ) -> tuple[str, int, str] | None: ...


def address_snapshot(address: Address) -> dict[str, Any]:
    return {
        "lat": str(address.lat),
        "lng": str(address.lng),
        "landmark": address.landmark,
        "street": address.street,
        "house": address.house,
        "phone": address.phone,
        "label": address.label,
    }


def clean_note(note: str | None) -> str | None:
    if note is None:
        return None
    text = " ".join(note.split())
    return text[:NOTE_MAX] or None


def check_lines(lines: Sequence[CartLine]) -> None:
    if not lines:
        raise OrderCartEmpty()
    flagged = {line.product.id: "unavailable" for line in lines if line.flag is not None}
    if flagged:
        raise OrderLinesUnavailable(fields=flagged)


def check_totals(subtotal: int, fee: int, min_total: int, expected: int | None) -> int:
    if min_total > 0 and subtotal < min_total:
        raise OrderBelowMinimum(fields={"min_total": str(min_total)})
    total = subtotal + fee
    if expected is not None and expected != total:
        raise OrderTotalChanged(
            fields={"subtotal": str(subtotal), "delivery_fee": str(fee), "total": str(total)}
        )
    return total


def tracking_steps(events: Sequence[OrderEvent]) -> list[TrackingStep]:
    return [
        TrackingStep(
            e.to_status,
            e.created_at,
            e.note if e.to_status == OrderStatus.CANCELLED and e.event == CANCEL_EVENT else None,
        )
        for e in events
        if e.from_status != e.to_status
    ]


def payment_methods(transfer_card: str, click: bool = False, payme: bool = False) -> list[str]:
    methods = [OrderPayment.CASH.value]
    if transfer_card.strip():
        methods.append(OrderPayment.TRANSFER.value)
    if click:
        methods.append(OrderPayment.CLICK.value)
    if payme:
        methods.append(OrderPayment.PAYME.value)
    return methods


@dataclass
class OrderPlacementService:
    orders: OrderRepo
    cart: CartService
    addresses: AddressService
    zones: DeliveryZoneService
    inventory: InventoryService
    settings: SettingsReader
    audit: AuditService
    clock: Clock
    flags: FlagsService
    jobs: JobsService

    async def transfer_card(self, store_id: str) -> str:
        return str(await self.settings.get(TRANSFER_CARD_KEY, store_id) or "")

    async def options(self, owner: CartOwner) -> CheckoutOptions:
        user = await self.addresses.customer(owner.user_id or "")
        card = await self.transfer_card(user.store_id)
        saved = await self.addresses.addresses.list(user.store_id, user.id)
        chosen = next((a for a in saved if a.is_default), saved[0] if saved else None)
        click = await click_available(self.flags, self.settings, user.store_id)
        payme = await payme_available(self.flags, self.settings, user.store_id)
        return CheckoutOptions(
            payment_methods(card, click=click, payme=payme),
            card.strip() or None,
            int(await self.settings.get("order.min_total", user.store_id)),
            [p.value for p in SubstitutionPolicy],
            chosen,
            await self.flags.is_on("orders.enabled", user.store_id),
            str(await self.settings.get("store.phone", user.store_id) or "").strip() or None,
            click_available=click,
            payme_available=payme,
        )

    async def place(self, owner: CartOwner, request: PlaceRequest) -> tuple[Order, bool]:
        user = await self.addresses.customer(owner.user_id or "")
        store_id = user.store_id
        existing = await self.orders.by_client_id(store_id, request.client_id)
        if existing is not None and existing.customer_id == user.id:
            return existing, False
        await self.orders.lock_placement(store_id)
        existing = await self.orders.by_client_id(store_id, request.client_id)
        if existing is not None:
            if existing.customer_id != user.id:
                raise OrderNotFound()
            return existing, False
        if owner.impersonator_id is not None:
            raise OrderImpersonationBlocked()
        if not await self.flags.is_on("orders.enabled", store_id):
            raise OrderingPaused()
        allowed = payment_methods(
            await self.transfer_card(store_id),
            click=await click_available(self.flags, self.settings, store_id),
            payme=await payme_available(self.flags, self.settings, store_id),
        )
        if request.payment_method not in allowed:
            raise OrderPaymentInvalid(fields={"payment_method": "unavailable"})
        cart_id = await self.cart.find_cart(store_id, owner)
        if cart_id is not None:
            await self.cart.carts.lock(store_id, cart_id)
        view = await self.cart.view(store_id, cart_id)
        check_lines(view.lines)
        address = await self.addresses.owned(user, request.address_id)
        quote = await self.quote(store_id, address, view.subtotal)
        if request.payment_method == OrderPayment.CASH and await requires_prepayment(
            self.settings, store_id, quote.zone
        ):
            raise OrderPrepaymentRequired(fields={"payment_method": "prepayment_required"})
        min_total = int(await self.settings.get("order.min_total", store_id))
        total = check_totals(view.subtotal, quote.fee, min_total, request.expected_total)
        order_id = new_id()
        levels = await self.inventory.reserve(
            store_id,
            ORDER_REF,
            order_id,
            [ReservationLine(line.product.id, line.qty) for line in view.lines],
        )
        short = {
            product_id: "insufficient"
            for product_id, level in levels.items()
            if level.available < 0
        }
        if short:
            raise OrderInsufficientStock(fields=short)
        now = self.clock.now()
        order = Order(
            id=order_id,
            store_id=store_id,
            number=await self.orders.next_number(store_id),
            customer_id=user.id,
            status=OrderStatus.CONFIRMED.value,
            source=request.source,
            substitution_policy=request.substitution_policy.value,
            payment_method=request.payment_method.value,
            payment_status="unpaid",
            address=address_snapshot(address),
            delivery_zone_id=quote.zone.id,
            delivery_zone_name=quote.zone.name,
            subtotal=view.subtotal,
            original_subtotal=view.subtotal,
            delivery_fee=quote.fee,
            total=total,
            note=clean_note(request.note),
            client_id=request.client_id,
            placed_at=now,
        )
        order.items = [
            OrderItem(
                id=new_id(),
                store_id=store_id,
                order_id=order_id,
                product_id=line.product.id,
                name_uz=line.product.name_uz,
                name_ru=line.product.name_ru,
                unit=line.product.unit.value,
                step=line.product.step,
                is_weighed=line.product.is_weighed,
                requested_qty=line.qty,
                unit_price=line.product.price,
                line_total=line.line_total,
                sort=sort,
            )
            for sort, line in enumerate(view.lines)
        ]
        event = OrderEvent(
            new_id(), store_id, order_id, None, order.status, PLACE_EVENT, user.id, now
        )
        await self.orders.add(order, event)
        await self.jobs.enqueue(
            ORDER_NOTIFY, {"order_id": order.id, "event_id": event.id}, store_id
        )
        await self.jobs.enqueue(
            ORDER_STAFF_ALERT,
            {"order_id": order.id},
            store_id,
            dedupe_key=staff_alert_dedupe_key(order.id),
        )
        if cart_id is not None:
            await self.cart.carts.remove_lines(
                cart_id, [(i.product_id, i.requested_qty) for i in order.items], now
            )
        await self.audit.record(
            "order.place",
            "order",
            order.id,
            None,
            {
                "number": order.number,
                "total": total,
                "delivery_fee": quote.fee,
                "payment_method": order.payment_method,
                "lines": [
                    {"product_id": i.product_id, "qty": str(i.requested_qty)} for i in order.items
                ],
            },
            store_id=store_id,
        )
        return order, True

    async def quote(self, store_id: str, address: Address, subtotal: int) -> DeliveryQuote:
        try:
            return await self.zones.quote(store_id, address.lat, address.lng, subtotal)
        except DeliveryOutside as error:
            raise OrderOutsideZones() from error

    async def get(self, owner: CartOwner, order_id: str) -> Order:
        user = await self.addresses.customer(owner.user_id or "")
        order = await self.orders.get_for_customer(user.store_id, user.id, order_id)
        if order is None:
            raise OrderNotFound()
        return order

    async def track(self, owner: CartOwner, order_id: str) -> OrderTracking:
        order = await self.get(owner, order_id)
        found = await self.orders.status_for_customer(order.store_id, order.customer_id, order.id)
        if found is None:
            raise OrderNotFound()
        status, count, version = found
        events = (await self.orders.events(order.store_id, order.id))[:count]
        link = await self.orders.tracking_link(order.store_id, order.id)
        return OrderTracking(
            replace(order, status=status),
            tracking_steps(events),
            version,
            link[1] if link else None,
            link[0] if link else None,
        )

    async def status(self, owner: CartOwner, order_id: str) -> OrderStatusSnapshot:
        user = await self.addresses.customer(owner.user_id or "")
        found = await self.orders.status_for_customer(user.store_id, user.id, order_id)
        if found is None:
            raise OrderNotFound()
        return OrderStatusSnapshot(found[0], found[2])

    async def list(self, owner: CartOwner, limit: int, before: str | None) -> list[Order]:
        user = await self.addresses.customer(owner.user_id or "")
        return await self.orders.list_for_customer(user.store_id, user.id, limit, before)

    async def click_pay_link(self, owner: CartOwner, order_id: str) -> str:
        if owner.impersonator_id is not None:
            raise OrderImpersonationBlocked()
        order = await self.get(owner, order_id)
        config = await click_config(self.settings, order.store_id)
        due = amount_due(order.total, order.amount_paid, order.status)
        if (
            config is None
            or not await self.flags.is_on("pay.click", order.store_id)
            or order.payment_method != OrderPayment.CLICK
            or order.status == OrderStatus.CANCELLED
            or due <= 0
        ):
            raise ClickUnavailable()
        base = str(await self.settings.get(WEBAPP_URL_KEY, order.store_id) or "").strip()
        return_url = f"{base.rstrip('/')}/orders/{order.id}" if base else None
        return click_link(config, order.id, due, return_url)

    async def payme_pay_link(self, owner: CartOwner, order_id: str) -> str:
        if owner.impersonator_id is not None:
            raise OrderImpersonationBlocked()
        user = await self.addresses.customer(owner.user_id or "")
        order = await self.get(owner, order_id)
        config = await payme_config(self.settings, order.store_id)
        due = amount_due(order.total, order.amount_paid, order.status)
        if (
            config is None
            or not await self.flags.is_on("pay.payme", order.store_id)
            or order.payment_method != OrderPayment.PAYME
            or order.status == OrderStatus.CANCELLED
            or due <= 0
        ):
            raise PaymeUnavailable()
        base = str(await self.settings.get(WEBAPP_URL_KEY, order.store_id) or "").strip()
        return_url = f"{base.rstrip('/')}/orders/{order.id}" if base else None
        return payme_link(config, order.id, due, user.locale, return_url)
