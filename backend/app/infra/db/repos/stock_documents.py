from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.inventory.entities import (
    ProductLabel,
    StockDocument,
    StockDocumentFilters,
    StockDocumentKind,
    WriteoffReason,
)
from app.infra.db.models import ProductRow, StockDocumentRow


def to_document(row: StockDocumentRow, product: ProductLabel | None = None) -> StockDocument:
    return StockDocument(
        id=row.id,
        store_id=row.store_id,
        kind=StockDocumentKind(row.kind),
        product_id=row.product_id,
        qty=row.qty,
        reason=WriteoffReason(row.reason) if row.reason else None,
        note=row.note,
        created_by=row.created_by,
        created_at=row.created_at,
        product=product,
    )


class SqlStockDocumentRepo:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def product_label(self, store_id: str, product_id: str) -> ProductLabel | None:
        row = (
            await self.session.execute(
                select(ProductRow.name_uz, ProductRow.name_ru, ProductRow.unit).where(
                    ProductRow.store_id == store_id, ProductRow.id == product_id
                )
            )
        ).first()
        return ProductLabel(row.name_uz, row.name_ru, row.unit) if row else None

    async def add_document(self, document: StockDocument) -> None:
        self.session.add(
            StockDocumentRow(
                id=document.id,
                store_id=document.store_id,
                kind=str(document.kind),
                product_id=document.product_id,
                qty=document.qty,
                reason=str(document.reason) if document.reason else None,
                note=document.note,
                created_by=document.created_by,
                created_at=document.created_at,
                updated_at=document.created_at,
            )
        )
        await self.session.flush()

    async def list_documents(
        self, store_id: str, filters: StockDocumentFilters, before_id: str | None, limit: int
    ) -> list[StockDocument]:
        query = (
            select(StockDocumentRow, ProductRow.name_uz, ProductRow.name_ru, ProductRow.unit)
            .join(
                ProductRow,
                and_(
                    ProductRow.id == StockDocumentRow.product_id,
                    ProductRow.store_id == StockDocumentRow.store_id,
                ),
            )
            .where(StockDocumentRow.store_id == store_id)
        )
        if filters.product_id is not None:
            query = query.where(StockDocumentRow.product_id == filters.product_id)
        if filters.kind is not None:
            query = query.where(StockDocumentRow.kind == str(filters.kind))
        if before_id is not None:
            anchor = await self.session.scalar(
                select(StockDocumentRow.created_at).where(
                    StockDocumentRow.store_id == store_id, StockDocumentRow.id == before_id
                )
            )
            if anchor is None:
                return []
            query = query.where(
                or_(
                    StockDocumentRow.created_at < anchor,
                    and_(StockDocumentRow.created_at == anchor, StockDocumentRow.id < before_id),
                )
            )
        rows = await self.session.execute(
            query.order_by(StockDocumentRow.created_at.desc(), StockDocumentRow.id.desc()).limit(
                limit
            )
        )
        return [to_document(r[0], ProductLabel(r[1], r[2], r[3])) for r in rows]
