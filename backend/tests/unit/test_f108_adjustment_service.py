from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.inventory.adjustments import StockAdjustmentService
from app.core.inventory.entities import (
    MovementType,
    ProductLabel,
    StockDocumentKind,
    StockLevel,
)
from app.core.inventory.errors import (
    InventoryNegativeNotAllowed,
    InventoryProductNotFound,
    StockInvalidCursor,
    StockNoteRequired,
    StockNoteTooLong,
    StockQtyInvalid,
    StockReasonInvalid,
)
from app.core.inventory.fakes import FakeSettings, InMemoryInventoryRepo, InMemoryStockDocumentRepo
from app.core.inventory.service import InventoryService

STORE = "store-1"
OTHER = "store-2"


class World:
    def __init__(self, **settings) -> None:
        self.clock = FixedClock(datetime(2026, 11, 18, 10, 0, tzinfo=UTC))
        self.stock = InMemoryInventoryRepo()
        self.stock.add_product(STORE, "p-a")
        self.stock.stock[(STORE, "p-a")] = StockLevel(STORE, "p-a", Decimal("10.000"))
        self.stock.add_product(OTHER, "p-x")
        self.repo = InMemoryStockDocumentRepo()
        self.repo.labels[(STORE, "p-a")] = ProductLabel("Guruch", "Рис", "kg")
        self.audit_repo = InMemoryAuditRepo()
        self.service = StockAdjustmentService(
            self.repo,
            InventoryService(self.stock, FakeSettings(settings), self.clock),
            AuditService(self.audit_repo, self.clock),
            self.clock,
        )

    def on_hand(self) -> Decimal:
        return self.stock.stock[(STORE, "p-a")].on_hand


@pytest.fixture
def world() -> World:
    return World()


@pytest.mark.parametrize("reason", ["damaged", "expired", "lost"])
async def test_write_off_posts_one_negative_writeoff_movement_linked_to_its_document(world, reason):
    result = await world.service.write_off(STORE, "u1", "p-a", "2.5", reason)
    (movement,) = world.stock.movements
    assert (movement.type, movement.qty) == (MovementType.WRITEOFF, Decimal("-2.500"))
    assert (movement.ref_type, movement.ref_id) == ("writeoff", result.document.id)
    assert movement.user_id == "u1"
    assert result.document.kind is StockDocumentKind.WRITEOFF
    assert str(result.document.reason) == reason
    assert result.level.on_hand == Decimal("7.500") == world.on_hand()


async def test_write_off_reason_other_requires_a_note(world):
    with pytest.raises(StockNoteRequired):
        await world.service.write_off(STORE, "u1", "p-a", "1", "other", "   ")
    result = await world.service.write_off(STORE, "u1", "p-a", "1", "other", " sold  as sample ")
    assert result.document.note == "sold as sample"
    assert world.stock.movements[0].note == "sold as sample"


async def test_write_off_note_is_optional_for_known_reasons(world):
    result = await world.service.write_off(STORE, "u1", "p-a", "1", "damaged")
    assert result.document.note is None


async def test_write_off_rejects_unknown_reason(world):
    with pytest.raises(StockReasonInvalid):
        await world.service.write_off(STORE, "u1", "p-a", "1", "stolen")
    assert world.stock.movements == []


@pytest.mark.parametrize("qty", ["0", "-1", "1.2345", "NaN", "Infinity", "abc", "1000000000"])
async def test_write_off_rejects_bad_quantities(world, qty):
    with pytest.raises(StockQtyInvalid):
        await world.service.write_off(STORE, "u1", "p-a", qty, "lost")
    assert world.repo.documents == []


async def test_note_longer_than_500_is_refused(world):
    with pytest.raises(StockNoteTooLong):
        await world.service.write_off(STORE, "u1", "p-a", "1", "lost", "x" * 501)
    with pytest.raises(StockNoteTooLong):
        await world.service.adjust(STORE, "u1", "p-a", "1", "x" * 501)


@pytest.mark.parametrize(("delta", "after"), [("3", "13.000"), ("-4.25", "5.750")])
async def test_adjust_up_or_down_posts_one_signed_adjust_movement(world, delta, after):
    result = await world.service.adjust(STORE, "u1", "p-a", delta, "recount")
    (movement,) = world.stock.movements
    assert (movement.type, movement.qty) == (
        MovementType.ADJUST,
        Decimal(delta).quantize(Decimal("0.001")),
    )
    assert (movement.ref_type, movement.ref_id) == ("adjustment", result.document.id)
    assert result.document.reason is None
    assert world.on_hand() == Decimal(after)


async def test_adjust_requires_a_note_and_a_nonzero_delta(world):
    with pytest.raises(StockNoteRequired):
        await world.service.adjust(STORE, "u1", "p-a", "1", None)
    with pytest.raises(StockQtyInvalid):
        await world.service.adjust(STORE, "u1", "p-a", "0", "recount")
    assert world.stock.movements == []


async def test_write_off_and_adjust_are_audited_with_on_hand_before_and_after(world):
    await world.service.write_off(STORE, "u1", "p-a", "2", "expired", "old batch")
    await world.service.adjust(STORE, "u1", "p-a", "-1", "recount")
    first, second = world.audit_repo.rows
    assert (first.action, second.action) == ("stock.writeoff", "stock.adjust")
    assert first.after == {
        "document_id": world.repo.documents[0].id,
        "product_id": "p-a",
        "name_uz": "Guruch",
        "qty": "-2.000",
        "reason": "expired",
        "note": "old batch",
        "on_hand_before": "10.000",
        "on_hand_after": "8.000",
    }
    assert (second.after["on_hand_before"], second.after["on_hand_after"]) == ("8.000", "7.000")
    assert second.after["reason"] is None


async def test_allow_negative_off_refuses_a_write_off_below_zero():
    world = World(**{"inventory.allow_negative": False})
    with pytest.raises(InventoryNegativeNotAllowed):
        await world.service.write_off(STORE, "u1", "p-a", "11", "lost")
    with pytest.raises(InventoryNegativeNotAllowed):
        await world.service.adjust(STORE, "u1", "p-a", "-11", "recount")
    assert world.on_hand() == Decimal("10.000")
    assert world.audit_repo.rows == []


async def test_allow_negative_on_lets_stock_go_below_zero(world):
    result = await world.service.write_off(STORE, "u1", "p-a", "12", "lost")
    assert result.level.on_hand == Decimal("-2.000")


async def test_product_of_another_store_is_not_found(world):
    with pytest.raises(InventoryProductNotFound):
        await world.service.write_off(STORE, "u1", "p-x", "1", "lost")
    with pytest.raises(InventoryProductNotFound):
        await world.service.adjust(STORE, "u1", "p-x", "1", "recount")
    assert world.repo.documents == []


async def test_documents_list_newest_first_with_filters_and_cursor(world):
    a = await world.service.write_off(STORE, "u1", "p-a", "1", "lost")
    world.clock.advance(timedelta(seconds=1))
    b = await world.service.adjust(STORE, "u1", "p-a", "2", "recount")
    world.clock.advance(timedelta(seconds=1))
    c = await world.service.write_off(STORE, "u1", "p-a", "1", "damaged")
    page = await world.service.list_documents(STORE, limit=2)
    assert [d.id for d in page.items] == [c.document.id, b.document.id]
    rest = await world.service.list_documents(STORE, limit=2, cursor=page.next_cursor)
    assert ([d.id for d in rest.items], rest.next_cursor) == ([a.document.id], None)
    writeoffs = await world.service.list_documents(STORE, kind=StockDocumentKind.WRITEOFF)
    assert [d.id for d in writeoffs.items] == [c.document.id, a.document.id]
    assert (await world.service.list_documents(OTHER)).items == []
    with pytest.raises(StockInvalidCursor):
        await world.service.list_documents(STORE, cursor="nope")


async def test_level_returns_the_current_level_or_zero_and_refuses_unknown_products(world):
    assert (await world.service.level(STORE, "p-a")).on_hand == Decimal("10.000")
    world.stock.add_product(STORE, "p-new")
    fresh = await world.service.level(STORE, "p-new")
    assert (fresh.on_hand, fresh.reserved, fresh.available) == (Decimal(0), Decimal(0), Decimal(0))
    with pytest.raises(InventoryProductNotFound):
        await world.service.level(STORE, "p-x")


async def test_documents_carry_the_product_label_when_recorded_and_listed(world):
    result = await world.service.write_off(STORE, "u1", "p-a", "1", "lost")
    label = ProductLabel("Guruch", "Рис", "kg")
    assert result.document.product == label
    (listed,) = (await world.service.list_documents(STORE)).items
    assert listed.product == label
