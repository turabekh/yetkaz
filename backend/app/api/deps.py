from collections.abc import AsyncIterator, Iterable
from typing import Annotated, Any

from fastapi import Depends, Request

from app.core.accounts.entities import AccessClaims, Role
from app.core.accounts.errors import ForbiddenRole, NotSignedIn
from app.core.accounts.service import AuthService
from app.core.accounts.staff import StaffService
from app.core.audit.entities import AuditContext
from app.core.audit.service import AuditService
from app.core.errors import DomainError
from app.core.flags.service import FlagsService
from app.core.settings.service import SettingsService

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"


async def get_session(request: Request) -> AsyncIterator[Any]:
    async with request.app.state.unit_of_work() as session:
        yield session


# AI-CONTEXT: keep scope="function" so commit runs before the response, not after a 200.
DbSession = Annotated[Any, Depends(get_session, scope="function")]


def optional_claims(request: Request) -> AccessClaims | None:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        return None
    try:
        return request.app.state.access_tokens.decode(token, request.app.state.clock.now())
    except DomainError:
        return None


def get_audit_context(request: Request) -> AuditContext:
    claims = optional_claims(request)
    return AuditContext(
        store_id=claims.store_id if claims else None,
        actor_id=claims.user_id if claims else None,
        ip=request.client.host if request.client else None,
    )


AuditCtx = Annotated[AuditContext, Depends(get_audit_context)]


def get_auth_service(request: Request, session: DbSession, context: AuditCtx) -> AuthService:
    return request.app.state.auth_service(session, context)


Auth = Annotated[AuthService, Depends(get_auth_service)]


def get_audit_service(request: Request, session: DbSession, context: AuditCtx) -> AuditService:
    return request.app.state.audit_service(session, context)


Audit = Annotated[AuditService, Depends(get_audit_service)]


def get_current_claims(request: Request) -> AccessClaims:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise NotSignedIn()
    return request.app.state.access_tokens.decode(token, request.app.state.clock.now())


CurrentClaims = Annotated[AccessClaims, Depends(get_current_claims)]


def require_roles(*roles: Role | Iterable[Role]) -> Any:
    allowed: set[Role] = set()
    for role in roles:
        allowed.update([role] if isinstance(role, Role) else role)
    wanted = frozenset(allowed)

    def check(claims: CurrentClaims) -> AccessClaims:
        if not claims.has_any(wanted):
            raise ForbiddenRole()
        return claims

    return Depends(check)


def get_settings_service(
    request: Request, session: DbSession, context: AuditCtx
) -> SettingsService:
    return request.app.state.settings_service(session, context)


Settings = Annotated[SettingsService, Depends(get_settings_service)]


def get_flags_service(request: Request, session: DbSession, context: AuditCtx) -> FlagsService:
    return request.app.state.flags_service(session, context)


Flags = Annotated[FlagsService, Depends(get_flags_service)]


def get_staff_service(request: Request, session: DbSession, context: AuditCtx) -> StaffService:
    return request.app.state.staff_service(session, context)


Staff = Annotated[StaffService, Depends(get_staff_service)]
