from dataclasses import replace

from app.core.flags.entities import FlagValue


class InMemoryFlagRepo:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], FlagValue] = {}
        self.usernames: dict[str, str] = {}

    async def all(self, store_id: str) -> dict[str, FlagValue]:
        return {
            key: replace(row, updated_by_username=self.usernames.get(row.updated_by or ""))
            for (store, key), row in self.rows.items()
            if store == store_id
        }

    async def upsert(self, value: FlagValue) -> None:
        self.rows[(value.store_id, value.key)] = value

    async def delete(self, store_id: str, key: str) -> None:
        self.rows.pop((store_id, key), None)
