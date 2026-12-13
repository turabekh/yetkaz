from typing import Any

from sqlalchemy import any_, func, or_, select

from app.core.accounts.entities import Role
from app.core.notifications.staff_alerts import StaffAlertOrder, StaffRecipient
from app.infra.db.models import OrderItemRow, OrderRow, UserRow


class SqlStaffAlertRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def order(self, store_id: str, order_id: str) -> StaffAlertOrder | None:
        items = (
            select(func.count())
            .where(OrderItemRow.store_id == store_id, OrderItemRow.order_id == order_id)
            .scalar_subquery()
        )
        row = (
            await self.session.execute(
                select(OrderRow.number, OrderRow.total, OrderRow.status, items).where(
                    OrderRow.store_id == store_id, OrderRow.id == order_id
                )
            )
        ).first()
        if row is None:
            return None
        number, total, status, count = row
        return StaffAlertOrder(int(number), int(total), str(status), int(count))

    async def recipients(self, store_id: str, roles: frozenset[Role]) -> list[StaffRecipient]:
        rows = await self.session.execute(
            select(UserRow.id, UserRow.telegram_id, UserRow.locale)
            .where(
                UserRow.store_id == store_id,
                UserRow.active.is_(True),
                UserRow.telegram_id.is_not(None),
                or_(*(role.value == any_(UserRow.roles) for role in sorted(roles))),
            )
            .order_by(UserRow.id)
        )
        return [StaffRecipient(str(uid), int(tid), locale) for uid, tid, locale in rows.all()]
