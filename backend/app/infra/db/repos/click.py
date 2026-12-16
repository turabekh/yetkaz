from typing import Any

from sqlalchemy import select, text

from app.core.payments.click import ClickTransaction
from app.infra.db.models import ClickTransactionRow, OrderRow, StoreRow


def to_entity(row: ClickTransactionRow) -> ClickTransaction:
    return ClickTransaction(
        row.id,
        row.store_id,
        row.order_id,
        row.click_trans_id,
        row.click_paydoc_id,
        row.amount,
        row.status,
        row.payment_id,
        row.completed_at,
    )


class SqlClickRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def resolve_store(self, order_id: str | None, click_trans_id: int | None) -> str | None:
        if order_id is not None:
            store = await self.session.scalar(
                select(OrderRow.store_id).where(OrderRow.id == order_id)
            )
            if store is not None:
                return str(store)
        if click_trans_id is None:
            return None
        owners = list(
            await self.session.scalars(
                select(ClickTransactionRow.store_id)
                .where(ClickTransactionRow.click_trans_id == click_trans_id)
                .distinct()
                .limit(2)
            )
        )
        return str(owners[0]) if len(owners) == 1 else None

    async def store_ids(self) -> list[str]:
        rows = await self.session.scalars(select(StoreRow.id).order_by(StoreRow.id))
        return [str(row) for row in rows]

    async def lock_click(self, click_trans_id: int) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"click:{click_trans_id}"},
        )

    async def by_click_id(self, store_id: str, click_trans_id: int) -> ClickTransaction | None:
        row = await self.session.scalar(
            select(ClickTransactionRow)
            .where(
                ClickTransactionRow.store_id == store_id,
                ClickTransactionRow.click_trans_id == click_trans_id,
            )
            .execution_options(populate_existing=True)
        )
        return to_entity(row) if row else None

    async def get(self, store_id: str, transaction_id: int) -> ClickTransaction | None:
        row = await self.session.scalar(
            select(ClickTransactionRow)
            .where(
                ClickTransactionRow.store_id == store_id,
                ClickTransactionRow.id == transaction_id,
            )
            .execution_options(populate_existing=True)
        )
        return to_entity(row) if row else None

    async def add(self, transaction: ClickTransaction) -> int:
        row = ClickTransactionRow(
            store_id=transaction.store_id,
            order_id=transaction.order_id,
            click_trans_id=transaction.click_trans_id,
            click_paydoc_id=transaction.click_paydoc_id,
            amount=transaction.amount,
            status=transaction.status,
        )
        self.session.add(row)
        await self.session.flush()
        return int(row.id)

    async def save(self, transaction: ClickTransaction) -> None:
        row = await self.session.get(ClickTransactionRow, transaction.id)
        if row is None:
            return
        row.status = transaction.status
        row.payment_id = transaction.payment_id
        row.completed_at = transaction.completed_at
        await self.session.flush()
