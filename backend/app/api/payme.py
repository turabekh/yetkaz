import json
from typing import Any

from fastapi import APIRouter, Request

from app.api.deps import DbSession
from app.core.payments.errors import PaymeThrottled
from app.core.payments.payme import PaymeCode, error_body

payme_router = APIRouter(prefix="/api/payme", tags=["payments"])


@payme_router.post("")
async def payme_callback(request: Request, session: DbSession) -> dict[str, Any]:
    callbacks = request.app.state.payme_callbacks(session)
    limit = await callbacks.callbacks_per_minute()
    ip = request.client.host if request.client else "unknown"
    if not request.app.state.payme_throttle.allow(
        f"payme:{ip}", request.app.state.clock.now(), limit
    ):
        raise PaymeThrottled()
    raw = await request.body()
    try:
        body = json.loads(raw, parse_constant=lambda _: None)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return error_body(None, PaymeCode.PARSE_ERROR)
    return await callbacks.handle(body, request.headers.get("authorization"))
