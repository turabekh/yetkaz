from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.core.orders.placement import OrderStatus

NEW_ORDERS_LIMIT = 20
NEW_ORDER_STATUS = OrderStatus.CONFIRMED.value


@dataclass(frozen=True)
class NewOrder:
    id: str
    number: int
    created_at: datetime


@dataclass(frozen=True)
class NewOrders:
    count: int
    orders: list[NewOrder]


class NewOrdersRepo(Protocol):
    async def count(self, store_id: str, status: str) -> int: ...

    async def newest(self, store_id: str, status: str, limit: int) -> list[NewOrder]: ...


@dataclass
class NewOrdersService:
    repo: NewOrdersRepo

    async def new_orders(self, store_id: str) -> NewOrders:
        count = await self.repo.count(store_id, NEW_ORDER_STATUS)
        orders = await self.repo.newest(store_id, NEW_ORDER_STATUS, NEW_ORDERS_LIMIT)
        return NewOrders(count, orders)
