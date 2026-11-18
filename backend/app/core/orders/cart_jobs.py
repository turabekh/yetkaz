from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core.clock import Clock
from app.core.inventory.alerts import next_daily_run
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import PRUNE_GUEST_CARTS, Handler
from app.core.jobs.service import JobsService
from app.core.orders.cart import CartService

PRUNE_SCHEDULED_KEY = f"{PRUNE_GUEST_CARTS}:scheduled"
PRUNE_DAILY_TIME = "03:30"


@dataclass
class CartPruneScheduler:
    jobs: JobsService
    clock: Clock

    async def ensure_daily(self, store_id: str) -> datetime:
        run_at = next_daily_run(self.clock.now(), PRUNE_DAILY_TIME)
        await self.jobs.enqueue(
            PRUNE_GUEST_CARTS,
            {"scheduled": True},
            store_id,
            run_at=run_at,
            dedupe_key=PRUNE_SCHEDULED_KEY,
        )
        return run_at


def prune_guest_carts_handler(
    carts: Callable[[Any], CartService],
    scheduler: Callable[[Any], CartPruneScheduler],
    unit_of_work: Callable[[], AbstractAsyncContextManager[Any]] | None = None,
) -> Handler:
    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        factory = unit_of_work or context.unit_of_work
        if factory is None:
            raise RuntimeError("unit of work missing")
        async with factory() as session:
            await scheduler(session).ensure_daily(context.store_id)
        async with factory() as session:
            await carts(session).prune_guest_carts(context.store_id)

    return handle
