from typing import Any

from sqlalchemy import text

from app.core.orders.new_orders import NewOrder, NewOrdersRepo

COUNT_SQL = text("SELECT count(*) FROM orders WHERE store_id = :store_id AND status = :status")

NEWEST_SQL = text(
    "SELECT id, number, created_at FROM orders"
    " WHERE store_id = :store_id AND status = :status"
    " ORDER BY created_at DESC, number DESC LIMIT :limit"
)


class SqlNewOrdersRepo(NewOrdersRepo):
    def __init__(self, session: Any) -> None:
        self.session = session

    async def count(self, store_id: str, status: str) -> int:
        found = await self.session.scalar(COUNT_SQL, {"store_id": store_id, "status": status})
        return int(found or 0)

    async def newest(self, store_id: str, status: str, limit: int) -> list[NewOrder]:
        result = await self.session.execute(
            NEWEST_SQL, {"store_id": store_id, "status": status, "limit": limit}
        )
        return [NewOrder(str(row.id), int(row.number), row.created_at) for row in result.all()]
