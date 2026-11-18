from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.inventory.entities import Movement, Reservation, StockLevel
from app.core.inventory.errors import (
    InventoryProductNotFound,
    InventoryQuantityInvalid,
    InventoryWrongSign,
)
from app.infra.db.models import ProductRow, StockLevelRow, StockMovementRow, StockReservationRow

INVENTORY_CONSTRAINT_ERRORS = {
    "ck_stock_movements_qty_sign": lambda: InventoryWrongSign(fields={"qty": "sign"}),
    "ck_stock_reservations_qty_positive": lambda: InventoryWrongSign(fields={"qty": "sign"}),
    "ck_stock_levels_reserved_not_negative": lambda: InventoryQuantityInvalid(
        fields={"reserved": "negative"}
    ),
    "fk_stock_movements_product_id_products": lambda: InventoryProductNotFound(
        fields={"product_id": "not_found"}
    ),
}


@contextmanager
def inventory_constraints() -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        for constraint, error in INVENTORY_CONSTRAINT_ERRORS.items():
            if constraint in str(exc.orig):
                raise error() from exc
        raise


def to_level(row: StockLevelRow) -> StockLevel:
    return StockLevel(row.store_id, row.product_id, row.on_hand, row.reserved, row.updated_at)


def to_reservation(row: StockReservationRow) -> Reservation:
    return Reservation(
        row.id,
        row.store_id,
        row.product_id,
        row.qty,
        row.ref_type,
        row.ref_id,
        row.created_at,
        row.released_at,
    )


class SqlInventoryRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def thresholds(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, Decimal | None]:
        if not product_ids:
            return {}
        rows = await self.session.execute(
            select(ProductRow.id, ProductRow.low_stock_threshold).where(
                ProductRow.store_id == store_id, ProductRow.id.in_(list(product_ids))
            )
        )
        return {row.id: row.low_stock_threshold for row in rows}

    async def lock_levels(self, store_id: str, product_ids: Sequence[str]) -> dict[str, StockLevel]:
        ordered = sorted(product_ids)
        if not ordered:
            return {}
        # AI-CONTEXT: create and lock in product-id order or concurrent posts deadlock.
        await self.session.execute(
            insert(StockLevelRow)
            .values([{"store_id": store_id, "product_id": p} for p in ordered])
            .on_conflict_do_nothing(index_elements=["store_id", "product_id"])
        )
        rows = await self.session.execute(
            select(StockLevelRow)
            .where(StockLevelRow.store_id == store_id, StockLevelRow.product_id.in_(ordered))
            .order_by(StockLevelRow.product_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return {row.product_id: to_level(row) for row in rows.scalars()}

    async def add_movements(self, movements: Sequence[Movement]) -> None:
        if not movements:
            return
        with inventory_constraints():
            await self.session.execute(
                insert(StockMovementRow).values(
                    [
                        {
                            "id": m.id,
                            "store_id": m.store_id,
                            "product_id": m.product_id,
                            "qty": m.qty,
                            "type": str(m.type),
                            "ref_type": m.ref_type,
                            "ref_id": m.ref_id,
                            "unit_cost": m.unit_cost,
                            "expiry_date": m.expiry_date,
                            "user_id": m.user_id,
                            "note": m.note,
                            "created_at": m.created_at,
                        }
                        for m in movements
                    ]
                )
            )

    async def save_levels(self, levels: Sequence[StockLevel]) -> None:
        with inventory_constraints():
            for level in sorted(levels, key=lambda item: item.product_id):
                await self.session.execute(
                    update(StockLevelRow)
                    .where(
                        StockLevelRow.store_id == level.store_id,
                        StockLevelRow.product_id == level.product_id,
                    )
                    .values(
                        on_hand=level.on_hand,
                        reserved=level.reserved,
                        updated_at=level.updated_at,
                    )
                    .execution_options(synchronize_session=False)
                )

    async def set_last_cost(self, store_id: str, product_id: str, unit_cost: int) -> None:
        await self.session.execute(
            update(ProductRow)
            .where(ProductRow.store_id == store_id, ProductRow.id == product_id)
            .values(last_cost=unit_cost)
            .execution_options(synchronize_session=False)
        )

    async def levels(self, store_id: str, product_ids: Collection[str]) -> dict[str, StockLevel]:
        if not product_ids:
            return {}
        rows = await self.session.execute(
            select(StockLevelRow)
            .where(
                StockLevelRow.store_id == store_id, StockLevelRow.product_id.in_(list(product_ids))
            )
            .execution_options(populate_existing=True)
        )
        return {row.product_id: to_level(row) for row in rows.scalars()}

    async def add_reservations(self, reservations: Sequence[Reservation]) -> None:
        if not reservations:
            return
        with inventory_constraints():
            await self.session.execute(
                insert(StockReservationRow).values(
                    [
                        {
                            "id": r.id,
                            "store_id": r.store_id,
                            "product_id": r.product_id,
                            "qty": r.qty,
                            "ref_type": r.ref_type,
                            "ref_id": r.ref_id,
                            "created_at": r.created_at,
                        }
                        for r in reservations
                    ]
                )
            )

    async def open_reservations(
        self, store_id: str, ref_type: str, ref_id: str, product_id: str | None = None
    ) -> list[Reservation]:
        query = select(StockReservationRow).where(
            StockReservationRow.store_id == store_id,
            StockReservationRow.ref_type == ref_type,
            StockReservationRow.ref_id == ref_id,
            StockReservationRow.released_at.is_(None),
        )
        if product_id is not None:
            query = query.where(StockReservationRow.product_id == product_id)
        rows = await self.session.execute(
            query.order_by(StockReservationRow.product_id).execution_options(populate_existing=True)
        )
        return [to_reservation(row) for row in rows.scalars()]

    async def mark_released(
        self, store_id: str, reservation_ids: Collection[str], at: datetime
    ) -> None:
        if not reservation_ids:
            return
        await self.session.execute(
            update(StockReservationRow)
            .where(
                StockReservationRow.store_id == store_id,
                StockReservationRow.id.in_(list(reservation_ids)),
                StockReservationRow.released_at.is_(None),
            )
            .values(released_at=at)
            .execution_options(synchronize_session=False)
        )
