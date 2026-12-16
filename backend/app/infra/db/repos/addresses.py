from datetime import datetime
from typing import Any

from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.addresses import Address
from app.core.accounts.errors import AddressDefaultConflict
from app.infra.db.models import AddressRow, TelegramChatRow


def address_from_row(row: AddressRow) -> Address:
    return Address(
        id=row.id,
        store_id=row.store_id,
        user_id=row.user_id,
        lat=row.lat,
        lng=row.lng,
        landmark=row.landmark,
        phone=row.phone,
        is_default=row.is_default,
        label=row.label,
        street=row.street,
        house=row.house,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SqlAddressRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock_owner(self, store_id: str, user_id: str) -> None:
        # AI-CONTEXT: advisory lock; FOR UPDATE on users deadlocks against FK key-share locks.
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"addresses:{store_id}:{user_id}"},
        )

    async def list(self, store_id: str, user_id: str) -> list[Address]:
        rows = await self.session.scalars(
            select(AddressRow)
            .where(AddressRow.store_id == store_id, AddressRow.user_id == user_id)
            .order_by(
                AddressRow.is_default.desc(), AddressRow.created_at.desc(), AddressRow.id.desc()
            )
        )
        return [address_from_row(row) for row in rows]

    async def get(self, store_id: str, user_id: str, address_id: str) -> Address | None:
        row = await self.session.scalar(
            select(AddressRow).where(
                AddressRow.store_id == store_id,
                AddressRow.user_id == user_id,
                AddressRow.id == address_id,
            )
        )
        return address_from_row(row) if row else None

    async def add(self, address: Address) -> None:
        self.session.add(
            AddressRow(
                id=address.id,
                store_id=address.store_id,
                user_id=address.user_id,
                lat=address.lat,
                lng=address.lng,
                landmark=address.landmark,
                phone=address.phone,
                is_default=address.is_default,
                label=address.label,
                street=address.street,
                house=address.house,
                created_at=address.created_at,
                updated_at=address.updated_at,
            )
        )
        await self.flush_guarded()

    async def flush_guarded(self) -> None:
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if "uq_addresses_one_default_per_user" in str(exc.orig):
                raise AddressDefaultConflict() from exc
            raise

    async def save(self, address: Address) -> None:
        try:
            await self.session.execute(
                update(AddressRow)
                .where(AddressRow.store_id == address.store_id, AddressRow.id == address.id)
                .values(
                    lat=address.lat,
                    lng=address.lng,
                    landmark=address.landmark,
                    phone=address.phone,
                    is_default=address.is_default,
                    label=address.label,
                    street=address.street,
                    house=address.house,
                    updated_at=address.updated_at,
                )
                .execution_options(synchronize_session=False)
            )
        except IntegrityError as exc:
            if "uq_addresses_one_default_per_user" in str(exc.orig):
                raise AddressDefaultConflict() from exc
            raise

    async def delete(self, store_id: str, address_id: str) -> None:
        await self.session.execute(
            delete(AddressRow)
            .where(AddressRow.store_id == store_id, AddressRow.id == address_id)
            .execution_options(synchronize_session=False)
        )

    async def clear_default(self, store_id: str, user_id: str) -> None:
        await self.session.execute(
            update(AddressRow)
            .where(
                AddressRow.store_id == store_id,
                AddressRow.user_id == user_id,
                AddressRow.is_default.is_(True),
            )
            .values(is_default=False)
            .execution_options(synchronize_session=False)
        )


class SqlChatStateRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_state(self, store_id: str, telegram_id: int) -> dict[str, Any] | None:
        return await self.session.scalar(
            select(TelegramChatRow.state).where(
                TelegramChatRow.store_id == store_id, TelegramChatRow.telegram_id == telegram_id
            )
        )

    async def set_state(
        self, store_id: str, telegram_id: int, state: dict[str, Any] | None, now: datetime
    ) -> None:
        statement = insert(TelegramChatRow).values(
            store_id=store_id, telegram_id=telegram_id, first_seen=now, last_seen=now, state=state
        )
        await self.session.execute(
            statement.on_conflict_do_update(
                index_elements=["store_id", "telegram_id"],
                set_={"state": statement.excluded.state},
            )
        )
