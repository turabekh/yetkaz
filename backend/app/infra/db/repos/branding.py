from typing import Any

from sqlalchemy.dialects.postgresql import insert

from app.core.branding.ports import StoreBrand
from app.infra.db.models import StoreBrandRow


class SqlBrandRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def get(self, store_id: str) -> StoreBrand | None:
        row = await self.session.get(StoreBrandRow, store_id, populate_existing=True)
        if row is None:
            return None
        return StoreBrand(row.store_id, row.logo_key, row.logo_version, row.updated_at)

    async def save(self, brand: StoreBrand) -> None:
        statement = insert(StoreBrandRow).values(
            store_id=brand.store_id,
            logo_key=brand.logo_key,
            logo_version=brand.logo_version,
            updated_at=brand.updated_at,
        )
        await self.session.execute(
            statement.on_conflict_do_update(
                index_elements=[StoreBrandRow.store_id],
                set_={
                    "logo_key": statement.excluded.logo_key,
                    "logo_version": statement.excluded.logo_version,
                    "updated_at": statement.excluded.updated_at,
                },
            )
        )
