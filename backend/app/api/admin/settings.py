from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Request

from app.api.admin.schemas import SettingIn, SettingOut, SettingsListOut
from app.api.deps import DbSession, Settings, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.delivery.dispatch import AUTO_ENABLED
from app.core.settings.entities import SettingView

router = APIRouter(prefix="/api/admin/settings", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]


def plain(value: Any) -> Any:
    return str(value) if isinstance(value, Decimal) else value


def setting_out(view: SettingView) -> SettingOut:
    d = view.definition
    return SettingOut(
        key=d.key,
        group=d.group,
        type=str(d.type),
        label=d.label,
        description=d.description,
        default=None if d.env_only else plain(d.default),
        value=None if d.secret or d.platform_only else plain(view.value),
        min=plain(d.min),
        max=plain(d.max),
        options=list(d.options),
        secret=d.secret,
        env_var=d.env_var,
        read_only=d.platform_only,
        scope=d.visible_scope,
        source=view.source,
        hint=view.hint,
        is_set=view.is_set,
        overridden=view.overridden,
        updated_by=view.updated_by,
        updated_by_username=view.updated_by_username,
        updated_at=view.updated_at,
    )


@router.get("", response_model=SettingsListOut)
async def list_settings(claims: AdminClaims, settings: Settings) -> SettingsListOut:
    views = await settings.list(claims.store_id)
    return SettingsListOut(items=[setting_out(v) for v in views])


@router.put("/{key}", response_model=SettingOut)
async def update_setting(
    key: str,
    body: SettingIn,
    claims: AdminClaims,
    settings: Settings,
    request: Request,
    session: DbSession,
) -> SettingOut:
    await settings.set(key, body.value, claims.store_id)
    if key == AUTO_ENABLED and await settings.get(key, claims.store_id):
        await request.app.state.dispatch_kick(session, claims.store_id)
    return setting_out(await settings.one(key, claims.store_id))


@router.delete("/{key}", response_model=SettingOut)
async def reset_setting(key: str, claims: AdminClaims, settings: Settings) -> SettingOut:
    await settings.reset(key, claims.store_id)
    return setting_out(await settings.one(key, claims.store_id))
