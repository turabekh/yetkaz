from datetime import datetime

from sqlalchemy import func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.audit.entities import AuditActor, AuditEntry
from app.infra.db.models import AuditLogRow, UserRow


class SqlAuditRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, entry: AuditEntry) -> None:
        self.session.add(
            AuditLogRow(
                id=entry.id,
                store_id=entry.store_id,
                actor_id=entry.actor_id,
                impersonator_id=entry.impersonator_id,
                action=entry.action,
                entity=entry.entity,
                entity_id=entry.entity_id,
                before=entry.before,
                after=entry.after,
                ip=entry.ip,
                created_at=entry.created_at,
            )
        )
        await self.session.flush()

    async def find(
        self,
        store_id: str,
        actor_id: str | None,
        action: str | None,
        entity: str | None,
        start: datetime | None,
        end: datetime | None,
        after: tuple[datetime, str] | None,
        limit: int,
    ) -> list[AuditEntry]:
        actor = aliased(UserRow)
        impersonator = aliased(UserRow)
        query = (
            select(
                AuditLogRow,
                func.coalesce(actor.username, actor.phone),
                func.coalesce(impersonator.username, impersonator.phone),
            )
            .outerjoin(actor, actor.id == AuditLogRow.actor_id)
            .outerjoin(impersonator, impersonator.id == AuditLogRow.impersonator_id)
            .where(AuditLogRow.store_id == store_id)
        )
        if actor_id is not None:
            query = query.where(AuditLogRow.actor_id == actor_id)
        if action is not None:
            query = query.where(AuditLogRow.action == action)
        if entity is not None:
            query = query.where(AuditLogRow.entity == entity)
        if start is not None:
            query = query.where(AuditLogRow.created_at >= start)
        if end is not None:
            query = query.where(AuditLogRow.created_at < end)
        if after is not None:
            query = query.where(tuple_(AuditLogRow.created_at, AuditLogRow.id) < after)
        query = query.order_by(AuditLogRow.created_at.desc(), AuditLogRow.id.desc()).limit(limit)
        rows = await self.session.execute(query)
        return [
            AuditEntry(
                id=row.id,
                store_id=row.store_id,
                actor_id=row.actor_id,
                impersonator_id=row.impersonator_id,
                action=row.action,
                entity=row.entity,
                entity_id=row.entity_id,
                before=row.before,
                after=row.after,
                ip=row.ip,
                created_at=row.created_at,
                actor_username=actor_name,
                impersonator_username=impersonator_name,
            )
            for row, actor_name, impersonator_name in rows.all()
        ]

    async def actions(self, store_id: str) -> list[str]:
        result = await self.session.scalars(
            select(AuditLogRow.action)
            .where(AuditLogRow.store_id == store_id)
            .distinct()
            .order_by(AuditLogRow.action)
        )
        return list(result.all())

    async def entities(self, store_id: str) -> list[str]:
        result = await self.session.scalars(
            select(AuditLogRow.entity)
            .where(AuditLogRow.store_id == store_id)
            .distinct()
            .order_by(AuditLogRow.entity)
        )
        return list(result.all())

    async def actors(self, store_id: str) -> list[AuditActor]:
        used = select(AuditLogRow.actor_id).where(AuditLogRow.store_id == store_id)
        result = await self.session.execute(
            select(UserRow.id, func.coalesce(UserRow.username, UserRow.phone))
            .where(UserRow.store_id == store_id, UserRow.id.in_(used))
            .order_by(func.coalesce(UserRow.username, UserRow.phone), UserRow.id)
        )
        return [AuditActor(id=user_id, username=name) for user_id, name in result.all()]
