from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.api.deps import DbSession, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims

router = APIRouter(prefix="/api/admin/telegram", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]


class TelegramStatusOut(BaseModel):
    token_set: bool
    source: Literal["shop", "environment", "none"]
    bot_username: str | None
    webhook: Literal["ok", "pending", "error", "not_configured"]
    webhook_url: str | None
    last_error: str | None
    checked_at: datetime | None


@router.get("/status", response_model=TelegramStatusOut)
async def telegram_status(
    claims: AdminClaims, request: Request, session: DbSession
) -> TelegramStatusOut:
    view = await request.app.state.telegram_status(session).view(claims.store_id)
    return TelegramStatusOut(
        token_set=view.token_set,
        source=view.source,
        bot_username=view.bot_username,
        webhook=view.webhook,
        webhook_url=view.webhook_url,
        last_error=view.last_error,
        checked_at=view.checked_at,
    )
