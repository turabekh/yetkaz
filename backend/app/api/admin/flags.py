from typing import Annotated

from fastapi import APIRouter

from app.api.admin.schemas import FlagIn, FlagOut, FlagsListOut
from app.api.deps import Flags, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.flags.entities import FlagView

router = APIRouter(prefix="/api/admin/flags", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]


def flag_out(view: FlagView) -> FlagOut:
    d = view.definition
    return FlagOut(
        key=d.key,
        label=d.label,
        description=d.description,
        default=d.default,
        enabled=view.enabled,
        overridden=view.overridden,
        updated_by=view.updated_by,
        updated_by_username=view.updated_by_username,
        updated_at=view.updated_at,
    )


@router.get("", response_model=FlagsListOut)
async def list_flags(claims: AdminClaims, flags: Flags) -> FlagsListOut:
    views = await flags.list(claims.store_id)
    return FlagsListOut(items=[flag_out(v) for v in views])


@router.put("/{key}", response_model=FlagOut)
async def update_flag(key: str, body: FlagIn, claims: AdminClaims, flags: Flags) -> FlagOut:
    await flags.set(key, body.enabled, claims.store_id)
    return flag_out(await flags.one(key, claims.store_id))


@router.delete("/{key}", response_model=FlagOut)
async def reset_flag(key: str, claims: AdminClaims, flags: Flags) -> FlagOut:
    await flags.reset(key, claims.store_id)
    return flag_out(await flags.one(key, claims.store_id))
