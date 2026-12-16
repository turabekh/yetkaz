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
    authorization = request.headers.get("authorization")
    raw = await request.body()
    try:
        body = json.loads(raw, parse_constant=lambda _: None)
        parsed = True
    except (ValueError, UnicodeDecodeError, RecursionError):
        body = None
        parsed = False
    params = body.get("params") if isinstance(body, dict) else None
    store_id = await callbacks.shop_of(authorization, params)
    limit = await callbacks.callbacks_per_minute(store_id)
    ip = request.client.host if request.client else "unknown"
    if not request.app.state.payme_throttle.allow(
        f"payme:{store_id or ip}", request.app.state.clock.now(), limit
    ):
        raise PaymeThrottled()
    if not parsed:
        return error_body(None, PaymeCode.PARSE_ERROR)
    return await callbacks.handle(body, authorization)
