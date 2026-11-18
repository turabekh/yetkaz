from datetime import datetime
from decimal import Decimal

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.catalog.entities import Product
from app.infra.db.models import CartItemRow, CartRow, ProductRow
from app.infra.db.repos.catalog import product_from_row


class SqlCartRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def owner_filter(self, store_id: str, user_id: str | None, guest_token_hash: str | None):
        if user_id is not None:
            return (CartRow.store_id == store_id, CartRow.user_id == user_id)
        return (CartRow.store_id == store_id, CartRow.guest_token_hash == guest_token_hash)

    async def find(
        self, store_id: str, user_id: str | None, guest_token_hash: str | None
    ) -> str | None:
        return await self.session.scalar(
            select(CartRow.id).where(*self.owner_filter(store_id, user_id, guest_token_hash))
        )

    async def ensure(
        self,
        store_id: str,
        cart_id: str,
        user_id: str | None,
        guest_token_hash: str | None,
        now: datetime,
    ) -> str:
        await self.session.execute(
            insert(CartRow)
            .values(
                id=cart_id,
                store_id=store_id,
                user_id=user_id,
                guest_token_hash=guest_token_hash,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing()
        )
        found = await self.find(store_id, user_id, guest_token_hash)
        assert found is not None
        return found

    async def lock_guest(self, store_id: str, guest_token_hash: str) -> str | None:
        return await self.session.scalar(
            select(CartRow.id)
            .where(*self.owner_filter(store_id, None, guest_token_hash))
            .with_for_update()
        )

    async def lines(self, store_id: str, cart_id: str) -> list[tuple[Product, Decimal]]:
        rows = await self.session.execute(
            select(ProductRow, CartItemRow.qty)
            .join(CartItemRow, CartItemRow.product_id == ProductRow.id)
            .where(CartItemRow.cart_id == cart_id, CartItemRow.store_id == store_id)
            .order_by(CartItemRow.added_at, ProductRow.id)
        )
        return [(product_from_row(row), Decimal(qty)) for row, qty in rows.all()]

    async def line_ids(self, cart_id: str) -> set[str]:
        rows = await self.session.scalars(
            select(CartItemRow.product_id).where(CartItemRow.cart_id == cart_id)
        )
        return {str(product_id) for product_id in rows}

    async def touch(self, cart_id: str, now: datetime) -> None:
        await self.session.execute(
            update(CartRow).where(CartRow.id == cart_id).values(updated_at=now)
        )

    async def upsert(
        self, store_id: str, cart_id: str, product_id: str, qty: Decimal, now: datetime
    ) -> None:
        await self.touch(cart_id, now)
        statement = insert(CartItemRow).values(
            cart_id=cart_id,
            store_id=store_id,
            product_id=product_id,
            qty=qty,
            added_at=now,
            created_at=now,
            updated_at=now,
        )
        await self.session.execute(
            statement.on_conflict_do_update(
                index_elements=[CartItemRow.cart_id, CartItemRow.product_id],
                set_={"qty": statement.excluded.qty, "updated_at": now},
            )
        )

    async def remove(self, cart_id: str, product_id: str, now: datetime) -> None:
        await self.touch(cart_id, now)
        await self.session.execute(
            delete(CartItemRow).where(
                CartItemRow.cart_id == cart_id, CartItemRow.product_id == product_id
            )
        )

    async def clear(self, cart_id: str, now: datetime) -> None:
        await self.touch(cart_id, now)
        await self.session.execute(delete(CartItemRow).where(CartItemRow.cart_id == cart_id))

    async def lock(self, store_id: str, cart_id: str) -> None:
        await self.session.execute(
            select(CartRow.id)
            .where(CartRow.store_id == store_id, CartRow.id == cart_id)
            .with_for_update()
        )

    async def remove_lines(
        self, cart_id: str, lines: list[tuple[str, Decimal]], now: datetime
    ) -> None:
        await self.touch(cart_id, now)
        if not lines:
            return
        await self.session.execute(
            delete(CartItemRow).where(
                CartItemRow.cart_id == cart_id,
                or_(
                    *(
                        and_(CartItemRow.product_id == product_id, CartItemRow.qty == qty)
                        for product_id, qty in lines
                    )
                ),
            )
        )

    async def delete(self, cart_id: str) -> None:
        await self.session.execute(delete(CartRow).where(CartRow.id == cart_id))

    async def prune_guests(self, store_id: str, idle_before: datetime) -> int:
        result = await self.session.execute(
            delete(CartRow)
            .where(
                CartRow.store_id == store_id,
                CartRow.guest_token_hash.is_not(None),
                CartRow.updated_at < idle_before,
            )
            .returning(CartRow.id)
        )
        return len(result.all())
