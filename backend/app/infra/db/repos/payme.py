from typing import Any

from sqlalchemy import select, text

from app.core.payments.payme import STATEMENT_CAP, PaymeState, PaymeTransaction
from app.infra.db.models import OrderRow, PaymeTransactionRow, StoreRow

FIELDS = (
    "id",
    "store_id",
    "order_id",
    "payme_id",
    "time",
    "amount",
    "state",
    "reason",
    "create_time",
    "perform_time",
    "cancel_time",
    "payment_id",
    "refund_id",
)
MUTABLE = ("state", "reason", "perform_time", "cancel_time", "payment_id", "refund_id")


def to_entity(row: PaymeTransactionRow) -> PaymeTransaction:
    return PaymeTransaction(**{name: getattr(row, name) for name in FIELDS})


class SqlPaymeRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def resolve_store(self, order_id: str | None, payme_id: str | None = None) -> str | None:
        if order_id is not None:
            store = await self.session.scalar(
                select(OrderRow.store_id).where(OrderRow.id == order_id)
            )
            if store is not None:
                return str(store)
        if payme_id is None:
            return None
        owners = list(
            await self.session.scalars(
                select(PaymeTransactionRow.store_id)
                .where(PaymeTransactionRow.payme_id == payme_id)
                .distinct()
                .limit(2)
            )
        )
        return str(owners[0]) if len(owners) == 1 else None

    async def store_ids(self) -> list[str]:
        rows = await self.session.scalars(select(StoreRow.id).order_by(StoreRow.id))
        return [str(row) for row in rows]

    async def lock_key(self, key: str) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key}
        )

    async def by_payme_id(self, store_id: str, payme_id: str) -> PaymeTransaction | None:
        row = await self.session.scalar(
            select(PaymeTransactionRow)
            .where(
                PaymeTransactionRow.store_id == store_id,
                PaymeTransactionRow.payme_id == payme_id,
            )
            .execution_options(populate_existing=True)
        )
        return to_entity(row) if row else None

    async def active_for_order(self, store_id: str, order_id: str) -> PaymeTransaction | None:
        row = await self.session.scalar(
            select(PaymeTransactionRow)
            .where(
                PaymeTransactionRow.store_id == store_id,
                PaymeTransactionRow.order_id == order_id,
                PaymeTransactionRow.state == int(PaymeState.CREATED),
            )
            .order_by(PaymeTransactionRow.id)
            .limit(1)
            .execution_options(populate_existing=True)
        )
        return to_entity(row) if row else None

    async def add(self, transaction: PaymeTransaction) -> int:
        values = {n: getattr(transaction, n) for n in FIELDS if n != "id"}
        values["state"] = int(transaction.state)
        row = PaymeTransactionRow(**values)
        self.session.add(row)
        await self.session.flush()
        return int(row.id)

    async def save(self, transaction: PaymeTransaction) -> None:
        row = await self.session.get(PaymeTransactionRow, transaction.id)
        if row is None:
            return
        for name in MUTABLE:
            value = getattr(transaction, name)
            setattr(row, name, int(value) if name in ("state", "reason") and value else value)
        await self.session.flush()

    async def statement(self, store_id: str, start: int, end: int) -> list[PaymeTransaction]:
        rows = await self.session.scalars(
            select(PaymeTransactionRow)
            .where(
                PaymeTransactionRow.store_id == store_id,
                PaymeTransactionRow.time >= start,
                PaymeTransactionRow.time <= end,
            )
            .order_by(PaymeTransactionRow.time, PaymeTransactionRow.id)
            .limit(STATEMENT_CAP)
        )
        return [to_entity(row) for row in rows]
