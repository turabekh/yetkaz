from collections import deque
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request

from app.api.deps import DbSession
from app.core.payments.errors import ClickThrottled

click_router = APIRouter(prefix="/api/click", tags=["payments"])

CLICK_WINDOW = timedelta(minutes=1)


class ClickThrottle:
    def __init__(self, window: timedelta = CLICK_WINDOW) -> None:
        self.window = window
        self.hits: dict[str, deque[datetime]] = {}

    def allow(self, key: str, now: datetime, limit: int) -> bool:
        cutoff = now - self.window
        for stale in [k for k, v in self.hits.items() if not v or v[-1] <= cutoff]:
            del self.hits[stale]
        hits = self.hits.setdefault(key, deque())
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True


async def form_fields(request: Request) -> dict[str, str]:
    form = await request.form()
    return {k: v for k, v in form.items() if isinstance(v, str)}


async def handle(request: Request, session: Any, endpoint: str) -> dict[str, Any]:
    callbacks = request.app.state.click_callbacks(session)
    fields = await form_fields(request)
    limit = await callbacks.callbacks_per_minute(fields)
    ip = request.client.host if request.client else "unknown"
    if not request.app.state.click_throttle.allow(
        f"click:{endpoint}:{ip}", request.app.state.clock.now(), limit
    ):
        raise ClickThrottled()
    if endpoint == "prepare":
        return await callbacks.prepare(fields)
    return await callbacks.complete(fields)


@click_router.post("/prepare")
async def click_prepare(request: Request, session: DbSession) -> dict[str, Any]:
    return await handle(request, session, "prepare")


@click_router.post("/complete")
async def click_complete(request: Request, session: DbSession) -> dict[str, Any]:
    return await handle(request, session, "complete")
