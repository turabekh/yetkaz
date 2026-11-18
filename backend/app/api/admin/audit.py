from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.admin.schemas import AuditActorOut, AuditEntryOut, AuditFacetsOut, AuditPageOut
from app.api.deps import Audit, require_roles
from app.core.accounts.entities import ADMIN_ROLES, AccessClaims
from app.core.audit.entities import AuditEntry, AuditFilters
from app.core.audit.service import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE

router = APIRouter(prefix="/api/admin/audit", tags=["admin"])

AdminClaims = Annotated[AccessClaims, require_roles(ADMIN_ROLES)]


def entry_out(entry: AuditEntry) -> AuditEntryOut:
    return AuditEntryOut(
        id=entry.id,
        created_at=entry.created_at,
        actor_id=entry.actor_id,
        actor_username=entry.actor_username,
        impersonator_id=entry.impersonator_id,
        impersonator_username=entry.impersonator_username,
        action=entry.action,
        entity=entry.entity,
        entity_id=entry.entity_id,
        before=entry.before,
        after=entry.after,
        ip=entry.ip,
    )


@router.get("", response_model=AuditPageOut)
async def list_audit(
    claims: AdminClaims,
    audit: Audit,
    actor_id: UUID | None = None,
    action: str | None = None,
    entity: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: str | None = None,
) -> AuditPageOut:
    filters = AuditFilters(str(actor_id) if actor_id else None, action, entity, date_from, date_to)
    page = await audit.entries(claims.store_id, filters, limit, cursor)
    return AuditPageOut(items=[entry_out(e) for e in page.items], next_cursor=page.next_cursor)


@router.get("/facets", response_model=AuditFacetsOut)
async def audit_facets(claims: AdminClaims, audit: Audit) -> AuditFacetsOut:
    facets = await audit.facets(claims.store_id)
    return AuditFacetsOut(
        actions=facets.actions,
        entities=facets.entities,
        actors=[AuditActorOut(id=a.id, username=a.username) for a in facets.actors],
    )
