import uuid
from dataclasses import dataclass
from decimal import Decimal

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.entities import (
    MovementDraft,
    MovementType,
    StockDocument,
    StockDocumentFilters,
    StockDocumentKind,
    StockLevel,
    WriteoffReason,
)
from app.core.inventory.errors import (
    InventoryProductNotFound,
    InventoryQuantityInvalid,
    StockInvalidCursor,
    StockNoteRequired,
    StockNoteTooLong,
    StockQtyInvalid,
    StockReasonInvalid,
)
from app.core.inventory.ports import StockDocumentRepo
from app.core.inventory.service import InventoryService, quantise

MAX_NOTE = 500
REF_TYPES = {StockDocumentKind.WRITEOFF: "writeoff", StockDocumentKind.ADJUSTMENT: "adjustment"}
MOVEMENT_TYPES = {
    StockDocumentKind.WRITEOFF: MovementType.WRITEOFF,
    StockDocumentKind.ADJUSTMENT: MovementType.ADJUST,
}
AUDIT_ACTIONS = {
    StockDocumentKind.WRITEOFF: "stock.writeoff",
    StockDocumentKind.ADJUSTMENT: "stock.adjust",
}


def clean_qty(value: Decimal | int | str) -> Decimal:
    try:
        qty = quantise(value)
    except InventoryQuantityInvalid as exc:
        raise StockQtyInvalid(fields={"qty": "invalid"}) from exc
    if qty == 0:
        raise StockQtyInvalid(fields={"qty": "must_not_be_zero"})
    return qty


def clean_note(value: str | None, required: bool) -> str | None:
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if len(text) > MAX_NOTE:
        raise StockNoteTooLong(fields={"note": "too_long"})
    if required and not text:
        raise StockNoteRequired(fields={"note": "required"})
    return text or None


def clean_reason(value: str) -> WriteoffReason:
    try:
        return WriteoffReason(value)
    except ValueError as exc:
        raise StockReasonInvalid(fields={"reason": "invalid"}) from exc


def parse_cursor(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise StockInvalidCursor() from exc


@dataclass(frozen=True)
class StockDocumentResult:
    document: StockDocument
    level: StockLevel


@dataclass(frozen=True)
class StockDocumentPage:
    items: list[StockDocument]
    next_cursor: str | None


@dataclass
class StockAdjustmentService:
    repo: StockDocumentRepo
    inventory: InventoryService
    audit: AuditService
    clock: Clock

    async def write_off(
        self,
        store_id: str,
        actor_id: str | None,
        product_id: str,
        qty: Decimal | int | str,
        reason: str,
        note: str | None = None,
    ) -> StockDocumentResult:
        amount = clean_qty(qty)
        if amount < 0:
            raise StockQtyInvalid(fields={"qty": "must_be_positive"})
        why = clean_reason(reason)
        text = clean_note(note, required=why is WriteoffReason.OTHER)
        return await self.record(
            store_id, actor_id, StockDocumentKind.WRITEOFF, product_id, -amount, why, text
        )

    async def adjust(
        self,
        store_id: str,
        actor_id: str | None,
        product_id: str,
        qty: Decimal | int | str,
        note: str | None,
    ) -> StockDocumentResult:
        delta = clean_qty(qty)
        text = clean_note(note, required=True)
        return await self.record(
            store_id, actor_id, StockDocumentKind.ADJUSTMENT, product_id, delta, None, text
        )

    async def record(
        self,
        store_id: str,
        actor_id: str | None,
        kind: StockDocumentKind,
        product_id: str,
        qty: Decimal,
        reason: WriteoffReason | None,
        note: str | None,
    ) -> StockDocumentResult:
        label = await self.repo.product_label(store_id, product_id)
        if label is None:
            raise InventoryProductNotFound(fields={"product_id": "not_found"})
        document = StockDocument(
            id=new_id(),
            store_id=store_id,
            kind=kind,
            product_id=product_id,
            qty=qty,
            reason=reason,
            note=note,
            created_by=actor_id,
            created_at=self.clock.now(),
            product=label,
        )
        result = await self.inventory.post(
            store_id,
            [
                MovementDraft(
                    product_id=product_id,
                    qty=qty,
                    type=MOVEMENT_TYPES[kind],
                    ref_type=REF_TYPES[kind],
                    ref_id=document.id,
                    note=note,
                )
            ],
            actor_id,
        )
        await self.repo.add_document(document)
        level = result.levels[product_id]
        await self.audit.record(
            AUDIT_ACTIONS[kind],
            "product",
            product_id,
            {"on_hand": str(level.on_hand - qty)},
            {
                "document_id": document.id,
                "product_id": product_id,
                "name_uz": label.name_uz,
                "qty": str(qty),
                "reason": str(reason) if reason else None,
                "note": note,
                "on_hand_before": str(level.on_hand - qty),
                "on_hand_after": str(level.on_hand),
            },
            store_id=store_id,
        )
        return StockDocumentResult(document, level)

    async def list_documents(
        self,
        store_id: str,
        product_id: str | None = None,
        kind: StockDocumentKind | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> StockDocumentPage:
        filters = StockDocumentFilters(product_id=product_id, kind=kind)
        rows = await self.repo.list_documents(store_id, filters, parse_cursor(cursor), limit + 1)
        page = rows[:limit]
        return StockDocumentPage(page, page[-1].id if len(rows) > limit else None)

    async def level(self, store_id: str, product_id: str) -> StockLevel:
        await self.inventory.require_products(store_id, [product_id])
        return (await self.inventory.levels_for(store_id, [product_id]))[product_id]
