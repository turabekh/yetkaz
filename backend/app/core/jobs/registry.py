from collections.abc import Awaitable, Callable
from typing import Any

from app.core.jobs.entities import JobContext

Handler = Callable[[dict[str, Any], JobContext], Awaitable[None]]


async def noop(payload: dict[str, Any], context: JobContext) -> None:
    return None


HANDLERS: dict[str, Handler] = {"system.noop": noop}
