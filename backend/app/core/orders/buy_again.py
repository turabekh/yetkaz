from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol

from app.core.catalog.entities import Product
from app.core.catalog.storefront import ProductCard
from app.core.clock import Clock
from app.core.inventory.entities import Availability
from app.core.inventory.ports import SettingsReader
from app.core.orders.cart import (
    CartOwner,
    CartService,
    CartView,
    SkipReason,
    line_cap,
    step_floor,
)
from app.core.orders.errors import OrderCustomersOnly, OrderNotFound
from app.core.orders.placement import OrderItem, OrderRepo, OrderStatus

FREQUENT_MAX_LIMIT = 30


def one_tap_qty(last_qty: Decimal, step: Decimal, max_line_qty: Decimal) -> Decimal:
    return min(max(step_floor(last_qty, step), step), line_cap(step, max_line_qty))


@dataclass(frozen=True)
class FrequentRow:
    product: Product
    order_count: int
    last_placed_at: datetime
    last_qty: Decimal


@dataclass(frozen=True)
class FrequentItem:
    card: ProductCard
    last_qty: Decimal


@dataclass(frozen=True)
class ReorderAdded:
    product_id: str
    qty: Decimal


@dataclass(frozen=True)
class ReorderSkipped:
    product_id: str
    name_uz: str
    name_ru: str
    reason: SkipReason


@dataclass(frozen=True)
class ReorderResult:
    cart: CartView
    added: list[ReorderAdded]
    skipped: list[ReorderSkipped]


class BuyAgainRepo(Protocol):
    async def products(self, store_id: str, product_ids: Collection[str]) -> dict[str, Product]: ...

    async def frequent(
        self,
        store_id: str,
        customer_id: str,
        since: datetime,
        excluded_status: str,
        limit: int,
    ) -> list[FrequentRow]: ...


def requested_lines(items: Sequence[OrderItem]) -> list[tuple[OrderItem, Decimal]]:
    wanted: dict[str, tuple[OrderItem, Decimal]] = {}
    for item in sorted(items, key=lambda i: i.sort):
        if item.substitute_for is not None:
            continue
        first, qty = wanted.get(item.product_id, (item, Decimal(0)))
        wanted[item.product_id] = (first, qty + item.requested_qty)
    return list(wanted.values())


def availability_last(items: list[FrequentItem]) -> list[FrequentItem]:
    return sorted(items, key=lambda i: i.card.availability is Availability.OUT)


@dataclass
class BuyAgainService:
    orders: OrderRepo
    cart: CartService
    repo: BuyAgainRepo
    settings: SettingsReader
    clock: Clock

    def customer_id(self, owner: CartOwner) -> str:
        if owner.user_id is None:
            raise OrderCustomersOnly()
        return owner.user_id

    async def reorder(self, owner: CartOwner, order_id: str) -> ReorderResult:
        customer_id = self.customer_id(owner)
        store_id = await self.cart.store_id()
        order = await self.orders.get_for_customer(store_id, customer_id, order_id)
        if order is None:
            raise OrderNotFound()
        wanted = requested_lines(order.items)
        products = await self.repo.products(store_id, [item.product_id for item, _ in wanted])
        outcome = await self.cart.add_requested(
            store_id,
            owner,
            [(item.product_id, products.get(item.product_id), qty) for item, qty in wanted],
        )
        names = {item.product_id: item for item, _ in wanted}
        return ReorderResult(
            outcome.view,
            [ReorderAdded(product_id, qty) for product_id, qty in outcome.added],
            [
                ReorderSkipped(
                    product_id, names[product_id].name_uz, names[product_id].name_ru, reason
                )
                for product_id, reason in outcome.skipped
            ],
        )

    async def frequent(
        self, owner: CartOwner | None, limit: int | None = None
    ) -> list[FrequentItem]:
        if owner is None:
            return []
        customer_id = self.customer_id(owner)
        store_id = await self.cart.store_id()
        if limit is None:
            limit = int(await self.settings.get("catalog.buy_again_count", store_id))
        limit = max(1, min(limit, FREQUENT_MAX_LIMIT))
        days = int(await self.settings.get("catalog.buy_again_days", store_id))
        since = self.clock.now() - timedelta(days=days)
        rows = await self.repo.frequent(
            store_id, customer_id, since, OrderStatus.CANCELLED.value, limit
        )
        cards = await self.cart.storefront.cards(store_id, [row.product for row in rows])
        max_qty, _ = await self.cart.limits(store_id)
        include_out = bool(await self.settings.get("catalog.show_out_of_stock", store_id))
        items = [
            FrequentItem(card, one_tap_qty(row.last_qty, row.product.step, max_qty))
            for card, row in zip(cards, rows, strict=True)
            if include_out or card.availability is not Availability.OUT
        ]
        return availability_last(items)
