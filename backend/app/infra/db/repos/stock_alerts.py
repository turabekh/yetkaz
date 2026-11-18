from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, any_, delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role
from app.core.inventory.alerts import (
    AlertRun,
    ExpiringItem,
    ExpiryCandidate,
    LowItem,
    Owner,
    ReceiptBatch,
)
from app.core.inventory.entities import MovementType
from app.core.inventory.overview import StockRow, StockStatus
from app.infra.db.models import (
    ProductRow,
    ReceiptRow,
    StockAlertRunRow,
    StockLevelRow,
    StockMovementRow,
    UserRow,
)
from app.infra.db.repos.stock_overview import level_join, stock_columns

ALERT_STATUSES = (StockStatus.LOW.value, StockStatus.OUT.value, StockStatus.NEGATIVE.value)


def low_json(item: LowItem) -> dict[str, Any]:
    return {
        "product_id": item.product_id,
        "name_uz": item.name_uz,
        "name_ru": item.name_ru,
        "unit": item.unit,
        "on_hand": str(item.on_hand),
        "available": str(item.available),
        "threshold": str(item.threshold),
        "status": item.status.value,
    }


def low_item(data: dict[str, Any]) -> LowItem:
    return LowItem(
        data["product_id"],
        data["name_uz"],
        data["name_ru"],
        data["unit"],
        Decimal(data["on_hand"]),
        Decimal(data["available"]),
        Decimal(data["threshold"]),
        StockStatus(data["status"]),
    )


def expiring_json(item: ExpiringItem) -> dict[str, Any]:
    return {
        "product_id": item.product_id,
        "name_uz": item.name_uz,
        "name_ru": item.name_ru,
        "unit": item.unit,
        "expiry_date": item.expiry_date.isoformat(),
        "qty": str(item.qty),
        "days_left": item.days_left,
    }


def expiring_item(data: dict[str, Any]) -> ExpiringItem:
    return ExpiringItem(
        data["product_id"],
        data["name_uz"],
        data["name_ru"],
        data["unit"],
        date.fromisoformat(data["expiry_date"]),
        Decimal(data["qty"]),
        int(data["days_left"]),
    )


class SqlAlertRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def low_rows(self, store_id: str, low_default: Decimal) -> list[StockRow]:
        on_hand, reserved, status = stock_columns(low_default)
        result = await self.session.execute(
            select(
                ProductRow.id,
                ProductRow.name_uz,
                ProductRow.name_ru,
                ProductRow.unit,
                ProductRow.shelf_location,
                on_hand,
                reserved,
                ProductRow.low_stock_threshold,
                ProductRow.last_cost,
            )
            .select_from(ProductRow)
            .outerjoin(StockLevelRow, level_join(store_id))
            .where(
                ProductRow.store_id == store_id,
                ProductRow.active.is_(True),
                status.in_(ALERT_STATUSES),
            )
            .order_by(ProductRow.name_uz, ProductRow.id)
        )
        return [StockRow(*row) for row in result.all()]

    async def expiry_candidates(self, store_id: str) -> list[ExpiryCandidate]:
        products = (
            await self.session.execute(
                select(
                    ProductRow.id,
                    ProductRow.name_uz,
                    ProductRow.name_ru,
                    ProductRow.unit,
                    StockLevelRow.on_hand,
                )
                .join(StockLevelRow, level_join(store_id))
                .where(
                    ProductRow.store_id == store_id,
                    ProductRow.active.is_(True),
                    ProductRow.track_expiry.is_(True),
                    StockLevelRow.on_hand > 0,
                )
                .order_by(ProductRow.name_uz, ProductRow.id)
            )
        ).all()
        if not products:
            return []
        receipts = (
            await self.session.execute(
                select(
                    StockMovementRow.product_id, StockMovementRow.qty, StockMovementRow.expiry_date
                )
                .where(
                    StockMovementRow.store_id == store_id,
                    StockMovementRow.product_id.in_([p[0] for p in products]),
                    StockMovementRow.type == MovementType.RECEIPT.value,
                    ~exists().where(
                        and_(
                            ReceiptRow.id == StockMovementRow.ref_id,
                            ReceiptRow.reversed_by_id.is_not(None),
                        )
                    ),
                )
                .order_by(StockMovementRow.product_id, StockMovementRow.seq.desc())
            )
        ).all()
        batches: dict[str, list[ReceiptBatch]] = {}
        for product_id, qty, expiry_date in receipts:
            batches.setdefault(product_id, []).append(ReceiptBatch(qty, expiry_date))
        return [
            ExpiryCandidate(pid, uz, ru, unit, on_hand, tuple(batches.get(pid, ())))
            for pid, uz, ru, unit, on_hand in products
        ]

    async def owners(self, store_id: str) -> list[Owner]:
        rows = await self.session.execute(
            select(UserRow.id, UserRow.telegram_id, UserRow.locale)
            .where(
                UserRow.store_id == store_id,
                UserRow.active.is_(True),
                Role.OWNER.value == any_(UserRow.roles),
            )
            .order_by(UserRow.id)
        )
        return [Owner(uid, telegram_id, locale) for uid, telegram_id, locale in rows.all()]

    async def save_run(self, run: AlertRun) -> None:
        self.session.add(
            StockAlertRunRow(
                id=run.id,
                store_id=run.store_id,
                generated_at=run.generated_at,
                low_count=run.low_count,
                expiring_count=run.expiring_count,
                summary_sent=run.summary_sent,
                summary_skipped=run.summary_skipped,
                summary_failed=run.summary_failed,
                low=[low_json(i) for i in run.low],
                expiring=[expiring_json(i) for i in run.expiring],
            )
        )
        await self.session.flush()

    async def prune_runs(self, store_id: str, keep: int) -> None:
        kept = (
            select(StockAlertRunRow.id)
            .where(StockAlertRunRow.store_id == store_id)
            .order_by(StockAlertRunRow.generated_at.desc(), StockAlertRunRow.id.desc())
            .limit(keep)
        )
        await self.session.execute(
            delete(StockAlertRunRow).where(
                StockAlertRunRow.store_id == store_id, StockAlertRunRow.id.not_in(kept)
            )
        )

    async def latest_run(self, store_id: str) -> AlertRun | None:
        row = await self.session.scalar(
            select(StockAlertRunRow)
            .where(StockAlertRunRow.store_id == store_id)
            .order_by(StockAlertRunRow.generated_at.desc(), StockAlertRunRow.id.desc())
            .limit(1)
        )
        if row is None:
            return None
        return AlertRun(
            row.id,
            row.store_id,
            row.generated_at,
            row.low_count,
            row.expiring_count,
            row.summary_sent,
            row.summary_skipped,
            row.summary_failed,
            [low_item(d) for d in row.low],
            [expiring_item(d) for d in row.expiring],
        )
