from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from app.api.deps import DbSession

router = APIRouter(prefix="/api/internal", tags=["internal"])


@router.get("/tls-check")
async def tls_check(
    request: Request, session: DbSession, domain: Annotated[str, Query(max_length=1000)] = ""
) -> Response:
    allowed = await request.app.state.certificate_hosts(session).allowed(domain)
    return Response(status_code=200 if allowed else 404)
