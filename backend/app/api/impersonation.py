import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request, Response, status
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.admin.schemas import StaffOut
from app.api.admin.staff import staff_out
from app.api.deps import (
    IMPERSONATION_CLEAR_STATE,
    IMPERSONATION_COOKIE,
    IMPERSONATION_STATE,
    ActorClaims,
    Impersonation,
    clear_impersonation,
)
from app.core.accounts.entities import AccessClaims
from app.core.audit.entities import AuditContext

IMPERSONATION_PATH = "/api"

logger = logging.getLogger("app.api.impersonation")

router = APIRouter(prefix="/api/admin/impersonate", tags=["admin"])


def cleared_cookie_header(secure: bool) -> tuple[bytes, bytes]:
    response = Response()
    response.delete_cookie(
        IMPERSONATION_COOKIE, path=IMPERSONATION_PATH, httponly=True, secure=secure, samesite="lax"
    )
    return response.raw_headers[-1]


@router.post("/stop", status_code=status.HTTP_204_NO_CONTENT)
async def stop_impersonation(request: Request, claims: ActorClaims, service: Impersonation) -> None:
    clear_impersonation(request)
    await service.stop(claims, request.cookies.get(IMPERSONATION_COOKIE))


@router.post("/{user_id}", response_model=StaffOut)
async def start_impersonation(
    user_id: UUID,
    request: Request,
    response: Response,
    claims: ActorClaims,
    service: Impersonation,
) -> StaffOut:
    grant = await service.start(claims, str(user_id), request.cookies.get(IMPERSONATION_COOKIE))
    now = request.app.state.clock.now()
    response.set_cookie(
        IMPERSONATION_COOKIE,
        grant.token,
        max_age=max(int((grant.expires_at - now).total_seconds()), 0),
        path=IMPERSONATION_PATH,
        httponly=True,
        secure=request.app.state.secure_cookies,
        samesite="lax",
    )
    return staff_out(grant.target)


class ImpersonationAuditMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        sent = {"status": 500}

        async def capture(message: Message) -> None:
            if message["type"] == "http.response.start":
                sent["status"] = message["status"]
                if state.get(IMPERSONATION_CLEAR_STATE):
                    header = cleared_cookie_header(scope["app"].state.secure_cookies)
                    message["headers"] = [*message.get("headers", []), header]
            await send(message)

        try:
            await self.app(scope, receive, capture)
        finally:
            claims = state.get(IMPERSONATION_STATE)
            if isinstance(claims, AccessClaims):
                await record_request(scope, claims, sent["status"])


async def record_request(scope: Scope, claims: AccessClaims, status_code: int) -> None:
    app_state: Any = scope["app"].state
    client = scope.get("client")
    context = AuditContext(
        store_id=claims.store_id,
        actor_id=claims.user_id,
        impersonator_id=claims.impersonator_id,
        ip=client[0] if client else None,
    )
    try:
        async with app_state.unit_of_work() as session:
            service = app_state.impersonation_service(session, context)
            await service.record_request(scope["method"], scope["path"], status_code)
    except Exception:
        logger.exception("could not record impersonated request %s", scope["path"])
