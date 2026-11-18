from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.flags.entities import FlagValue
from app.infra.db.models import FeatureFlagRow, UserRow


class SqlFlagRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def all(self, store_id: str) -> dict[str, FlagValue]:
        rows = await self.session.execute(
            select(FeatureFlagRow, UserRow.username)
            .outerjoin(UserRow, UserRow.id == FeatureFlagRow.updated_by)
            .where(FeatureFlagRow.store_id == store_id)
        )
        return {
            row.key: FlagValue(
                store_id=row.store_id,
                key=row.key,
                enabled=row.enabled,
                updated_by=row.updated_by,
                updated_at=row.updated_at,
                updated_by_username=username,
            )
            for row, username in rows.all()
        }

    async def upsert(self, value: FlagValue) -> None:
        statement = insert(FeatureFlagRow).values(
            store_id=value.store_id,
            key=value.key,
            enabled=value.enabled,
            updated_by=value.updated_by,
            created_at=value.updated_at,
            updated_at=value.updated_at,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[FeatureFlagRow.store_id, FeatureFlagRow.key],
            set_={
                "enabled": statement.excluded.enabled,
                "updated_by": statement.excluded.updated_by,
                "updated_at": statement.excluded.updated_at,
            },
        )
        await self.session.execute(statement)

    async def delete(self, store_id: str, key: str) -> None:
        await self.session.execute(
            delete(FeatureFlagRow).where(
                FeatureFlagRow.store_id == store_id, FeatureFlagRow.key == key
            )
        )
