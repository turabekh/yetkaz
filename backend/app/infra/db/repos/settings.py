from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings.entities import ConfigValue
from app.infra.db.models import ConfigValueRow, UserRow


class SqlConfigRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def all(self, store_id: str) -> dict[str, ConfigValue]:
        rows = await self.session.execute(
            select(ConfigValueRow, UserRow.username)
            .outerjoin(UserRow, UserRow.id == ConfigValueRow.updated_by)
            .where(ConfigValueRow.store_id == store_id)
        )
        return {
            row.key: ConfigValue(
                store_id=row.store_id,
                key=row.key,
                value=row.value,
                updated_by=row.updated_by,
                updated_at=row.updated_at,
                updated_by_username=username,
            )
            for row, username in rows.all()
        }

    async def upsert(self, value: ConfigValue) -> None:
        statement = insert(ConfigValueRow).values(
            store_id=value.store_id,
            key=value.key,
            value=value.value,
            updated_by=value.updated_by,
            created_at=value.updated_at,
            updated_at=value.updated_at,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[ConfigValueRow.store_id, ConfigValueRow.key],
            set_={
                "value": statement.excluded.value,
                "updated_by": statement.excluded.updated_by,
                "updated_at": statement.excluded.updated_at,
            },
        )
        await self.session.execute(statement)

    async def delete(self, store_id: str, key: str) -> None:
        await self.session.execute(
            delete(ConfigValueRow).where(
                ConfigValueRow.store_id == store_id, ConfigValueRow.key == key
            )
        )
