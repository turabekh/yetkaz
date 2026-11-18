from collections.abc import AsyncIterator, Iterable
from typing import Annotated, Any

from fastapi import Depends, Request

from app.core.accounts.entities import AccessClaims, Role
from app.core.accounts.errors import ForbiddenRole, NotSignedIn
from app.core.accounts.service import AuthService

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"


async def get_session(request: Request) -> AsyncIterator[Any]:
    async with request.app.state.unit_of_work() as session:
        yield session


# AI-CONTEXT: keep scope="function" so commit runs before the response, not after a 200.
DbSession = Annotated[Any, Depends(get_session, scope="function")]


def get_auth_service(request: Request, session: DbSession) -> AuthService:
    return request.app.state.auth_service(session)


Auth = Annotated[AuthService, Depends(get_auth_service)]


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
