from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.api.deps import DbSession, Flags, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.dev.entities import DevHealth, DevSummary
from app.core.dev.errors import DevPageUnavailable
from app.core.dev.service import DevService
from app.core.flags.service import FlagsService

router = APIRouter(prefix="/api/admin/dev", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]
DEV_ENV = "dev"


class AvailabilityOut(BaseModel):
    available: bool


async def is_available(request: Request, claims: AccessClaims, flags: FlagsService) -> bool:
    if request.app.state.app_env == DEV_ENV:
        return True
    return await flags.is_on("admin.dev_page", claims.store_id)


async def require_available(request: Request, claims: AdminClaims, flags: Flags) -> AccessClaims:
    if not await is_available(request, claims, flags):
        raise DevPageUnavailable()
    return claims


AvailableClaims = Annotated[AccessClaims, Depends(require_available)]


def dev_service(request: Request) -> DevService:
    return request.app.state.dev_service


@router.get("/available", response_model=AvailabilityOut)
async def availability(request: Request, claims: AdminClaims, flags: Flags) -> AvailabilityOut:
    return AvailabilityOut(available=await is_available(request, claims, flags))


@router.get("/summary", response_model=DevSummary)
async def summary(request: Request, claims: AvailableClaims) -> DevSummary:
    return dev_service(request).summary()


@router.get("/health", response_model=DevHealth)
async def health(request: Request, claims: AvailableClaims, session: DbSession) -> DevHealth:
    probe = request.app.state.health_probe(session)
    return await dev_service(request).health(probe, request.app.state.app_env)
