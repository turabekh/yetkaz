import hashlib
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Protocol

from app.core.accounts.entities import ThrottleLimits
from app.core.accounts.ports import LoginThrottle
from app.core.audit.service import AuditService
from app.core.catalog.entities import Product, ProductPhoto
from app.core.catalog.ports import ProductRepo
from app.core.catalog.storefront import AvailabilitySource, StorefrontService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.entities import Availability
from app.core.inventory.ports import SettingsReader
from app.core.orders.errors import (
    CartProductOutOfStock,
    CartProductUnavailable,
    CartQtyStep,
    CartQtyTooLarge,
    CartTooManyLines,
    CartTooManyWrites,
)

GUEST_TOKEN_BYTES = 32
GUEST_COOKIE_DAYS = 30
GUEST_THROTTLE_PREFIX = "cart-guest-write-ip:"
UNKNOWN_IP = "unknown"
QTY_PLACES = Decimal("0.001")
FLAG_UNAVAILABLE = "unavailable"
CART_UPDATE_ACTION = "cart.update"


def hash_guest_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_guest_token() -> str:
    return secrets.token_urlsafe(GUEST_TOKEN_BYTES)


@dataclass(frozen=True)
class CartOwner:
    user_id: str | None = None
    guest_token: str | None = None
    ip: str | None = None
    impersonator_id: str | None = None

    @property
    def is_guest(self) -> bool:
        return self.user_id is None


@dataclass(frozen=True)
class CartLine:
    product: Product
    qty: Decimal
    line_total: int
    availability: Availability
    photo: ProductPhoto | None
    flag: str | None
    max_qty: Decimal


@dataclass(frozen=True)
class CartView:
    lines: list[CartLine]
    subtotal: int
    unavailable_count: int

    @property
    def count(self) -> int:
        return len(self.lines)


class SkipReason(StrEnum):
    INACTIVE = "inactive"
    OUT_OF_STOCK = "out_of_stock"
    LIMIT = "limit"


@dataclass(frozen=True)
class AddOutcome:
    view: CartView
    added: list[tuple[str, Decimal]]
    skipped: list[tuple[str, SkipReason]]


@dataclass(frozen=True)
class CartResult:
    view: CartView
    new_guest_token: str | None = None


class CartRepo(Protocol):
    async def find(
        self, store_id: str, user_id: str | None, guest_token_hash: str | None
    ) -> str | None: ...

    async def ensure(
        self,
        store_id: str,
        cart_id: str,
        user_id: str | None,
        guest_token_hash: str | None,
        now: datetime,
    ) -> str: ...

    async def lock_guest(self, store_id: str, guest_token_hash: str) -> str | None: ...

    async def lines(self, store_id: str, cart_id: str) -> list[tuple[Product, Decimal]]: ...

    async def line_ids(self, cart_id: str) -> set[str]: ...

    async def upsert(
        self, store_id: str, cart_id: str, product_id: str, qty: Decimal, now: datetime
    ) -> None: ...

    async def remove(self, cart_id: str, product_id: str, now: datetime) -> None: ...

    async def lock(self, store_id: str, cart_id: str) -> None: ...

    async def remove_lines(
        self, cart_id: str, lines: list[tuple[str, Decimal]], now: datetime
    ) -> None: ...

    async def clear(self, cart_id: str, now: datetime) -> None: ...

    async def delete(self, cart_id: str) -> None: ...

    async def prune_guests(self, store_id: str, idle_before: datetime) -> int: ...


def line_total(price: int, qty: Decimal) -> int:
    return int((Decimal(price) * qty).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def check_qty(qty: Decimal, step: Decimal, max_line_qty: Decimal) -> None:
    if not qty.is_finite() or qty <= 0 or qty != qty.quantize(QTY_PLACES):
        raise CartQtyStep(fields={"qty": "step"})
    if qty % step != 0:
        raise CartQtyStep(fields={"qty": "step"})
    if qty > max_line_qty:
        raise CartQtyTooLarge(fields={"qty": "too_large"})


def step_floor(qty: Decimal, step: Decimal) -> Decimal:
    return (qty // step) * step


def line_cap(step: Decimal, max_line_qty: Decimal) -> Decimal:
    return step_floor(max_line_qty, step)


def capped_sum(current: Decimal, added: Decimal, step: Decimal, max_line_qty: Decimal) -> Decimal:
    return min(step_floor(current + added, step), line_cap(step, max_line_qty))


@dataclass
class CartService:
    storefront: StorefrontService
    products: ProductRepo
    carts: CartRepo
    inventory: AvailabilitySource
    audit: AuditService
    settings: SettingsReader
    throttle: LoginThrottle
    clock: Clock

    async def store_id(self) -> str:
        return await self.storefront.store_id()

    async def find_cart(self, store_id: str, owner: CartOwner) -> str | None:
        if owner.user_id is not None:
            return await self.carts.find(store_id, owner.user_id, None)
        if owner.guest_token:
            return await self.carts.find(store_id, None, hash_guest_token(owner.guest_token))
        return None

    async def get(self, owner: CartOwner) -> CartView:
        store_id = await self.store_id()
        cart_id = await self.find_cart(store_id, owner)
        return await self.view(store_id, cart_id)

    async def view(self, store_id: str, cart_id: str | None) -> CartView:
        if cart_id is None:
            return CartView([], 0, 0)
        rows = await self.carts.lines(store_id, cart_id)
        max_qty, _ = await self.limits(store_id)
        cards = await self.storefront.cards(store_id, [product for product, _ in rows])
        lines = []
        for card, (product, qty) in zip(cards, rows, strict=True):
            unavailable = not product.active or card.availability is Availability.OUT
            lines.append(
                CartLine(
                    product,
                    qty,
                    line_total(product.price, qty),
                    card.availability,
                    card.photo,
                    FLAG_UNAVAILABLE if unavailable else None,
                    line_cap(product.step, max_qty),
                )
            )
        subtotal = sum(line.line_total for line in lines if line.flag is None)
        flagged = sum(1 for line in lines if line.flag is not None)
        return CartView(lines, subtotal, flagged)

    async def count_guest_write(self, store_id: str, owner: CartOwner) -> None:
        if not owner.is_guest:
            return
        limit = int(await self.settings.get("cart.guest_writes_per_minute", store_id))
        limits = ThrottleLimits(
            max_per_username=limit, max_per_ip=limit, window=timedelta(minutes=1)
        )
        key = GUEST_THROTTLE_PREFIX + (owner.ip or UNKNOWN_IP)
        now = self.clock.now()
        if await self.throttle.blocked(key, None, now, limits):
            raise CartTooManyWrites()
        await self.throttle.record_failure(key, None, now)

    async def writable_cart(self, store_id: str, owner: CartOwner) -> tuple[str, str | None]:
        cart_id = await self.find_cart(store_id, owner)
        if cart_id is not None:
            return cart_id, None
        now = self.clock.now()
        if owner.user_id is not None:
            return await self.carts.ensure(store_id, new_id(), owner.user_id, None, now), None
        token = new_guest_token()
        cart_id = await self.carts.ensure(store_id, new_id(), None, hash_guest_token(token), now)
        return cart_id, token

    async def limits(self, store_id: str) -> tuple[Decimal, int]:
        max_qty = Decimal(str(await self.settings.get("cart.max_line_qty", store_id)))
        max_lines = int(await self.settings.get("cart.max_lines", store_id))
        return max_qty, max_lines

    async def set_qty(self, owner: CartOwner, product_id: str, qty: Decimal) -> CartResult:
        store_id = await self.store_id()
        await self.count_guest_write(store_id, owner)
        if qty == 0:
            return await self.remove(owner, product_id, counted=True)
        product = await self.products.get(store_id, product_id)
        if product is None or not product.active:
            raise CartProductUnavailable(fields={"product_id": "unavailable"})
        max_qty, max_lines = await self.limits(store_id)
        check_qty(qty, product.step, max_qty)
        existing = await self.find_cart(store_id, owner)
        present = await self.carts.line_ids(existing) if existing else set()
        if product_id not in present:
            states = await self.inventory.availability_for(store_id, [product_id])
            if states.get(product_id, Availability.OUT) is Availability.OUT:
                raise CartProductOutOfStock(fields={"product_id": "out_of_stock"})
            if len(present) >= max_lines:
                raise CartTooManyLines(fields={"product_id": "too_many_lines"})
        cart_id, token = await self.writable_cart(store_id, owner)
        await self.carts.upsert(store_id, cart_id, product_id, qty, self.clock.now())
        await self.audit_support_write(store_id, owner, cart_id, product_id, qty)
        return CartResult(await self.view(store_id, cart_id), token)

    async def remove(self, owner: CartOwner, product_id: str, counted: bool = False) -> CartResult:
        store_id = await self.store_id()
        if not counted:
            await self.count_guest_write(store_id, owner)
        cart_id = await self.find_cart(store_id, owner)
        if cart_id is not None:
            await self.carts.remove(cart_id, product_id, self.clock.now())
            await self.audit_support_write(store_id, owner, cart_id, product_id, Decimal(0))
        return CartResult(await self.view(store_id, cart_id))

    async def clear(self, owner: CartOwner) -> CartResult:
        store_id = await self.store_id()
        await self.count_guest_write(store_id, owner)
        cart_id = await self.find_cart(store_id, owner)
        if cart_id is not None:
            await self.carts.clear(cart_id, self.clock.now())
            await self.audit_support_write(store_id, owner, cart_id, None, Decimal(0))
        return CartResult(CartView([], 0, 0))

    async def audit_support_write(
        self,
        store_id: str,
        owner: CartOwner,
        cart_id: str,
        product_id: str | None,
        qty: Decimal,
    ) -> None:
        if owner.impersonator_id is None:
            return
        after = {
            "product_id": product_id,
            "qty": str(qty.quantize(QTY_PLACES)),
            "impersonator": owner.impersonator_id,
        }
        await self.audit.record(CART_UPDATE_ACTION, "cart", cart_id, None, after, store_id=store_id)

    async def prune_guest_carts(self, store_id: str) -> int:
        idle_before = self.clock.now() - timedelta(days=GUEST_COOKIE_DAYS)
        return await self.carts.prune_guests(store_id, idle_before)

    async def merge_guest_into(self, user_id: str, guest_token: str | None) -> bool:
        if not guest_token:
            return False
        store_id = await self.store_id()
        guest_cart = await self.carts.lock_guest(store_id, hash_guest_token(guest_token))
        if guest_cart is None:
            return False
        guest_lines = await self.carts.lines(store_id, guest_cart)
        if guest_lines:
            await self.add_requested(
                store_id,
                CartOwner(user_id=user_id),
                [(product.id, product, qty) for product, qty in guest_lines],
                check_available=False,
            )
        await self.carts.delete(guest_cart)
        return True

    async def add_requested(
        self,
        store_id: str,
        owner: CartOwner,
        lines: Sequence[tuple[str, Product | None, Decimal]],
        check_available: bool = True,
    ) -> AddOutcome:
        ids = [product_id for product_id, _, _ in lines]
        states = await self.inventory.availability_for(store_id, ids) if check_available else {}
        max_qty, max_lines = await self.limits(store_id)
        cart_id, _ = await self.writable_cart(store_id, owner)
        await self.carts.lock(store_id, cart_id)
        current = {p.id: q for p, q in await self.carts.lines(store_id, cart_id)}
        now = self.clock.now()
        added: list[tuple[str, Decimal]] = []
        skipped: list[tuple[str, SkipReason]] = []
        for product_id, product, qty in lines:
            if product is None or (check_available and not product.active):
                skipped.append((product_id, SkipReason.INACTIVE))
                continue
            if check_available and states.get(product.id, Availability.OUT) is Availability.OUT:
                skipped.append((product_id, SkipReason.OUT_OF_STOCK))
                continue
            if product.id not in current and len(current) >= max_lines:
                skipped.append((product_id, SkipReason.LIMIT))
                continue
            before = current.get(product.id, Decimal(0))
            wanted = step_floor(qty, product.step)
            if check_available:
                wanted = max(wanted, product.step)
            merged = capped_sum(before, wanted, product.step, max_qty)
            if merged <= before:
                skipped.append((product_id, SkipReason.LIMIT))
                continue
            current[product.id] = merged
            await self.carts.upsert(store_id, cart_id, product.id, merged, now)
            await self.audit_support_write(store_id, owner, cart_id, product.id, merged)
            added.append((product.id, merged - before))
        return AddOutcome(await self.view(store_id, cart_id), added, skipped)
