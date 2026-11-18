from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.inventory.entities import MovementType, ReceiptLine, ReceiptStatus
from app.core.inventory.errors import (
    InventoryNegativeNotAllowed,
    InventoryProductNotFound,
    ReceiptEmpty,
    ReceiptFieldInvalid,
    ReceiptInvalidCursor,
    ReceiptInvalidDateRange,
    ReceiptNotDraft,
    ReceiptNotFound,
    ReceiptNotReversible,
    ReceiptProductInactive,
    ReceiptQtyInvalid,
    ReceiptReasonInvalid,
    SupplierFieldInvalid,
    SupplierInactive,
    SupplierNameInvalid,
    SupplierNameTaken,
    SupplierNotFound,
)
from app.core.inventory.fakes import FakeSettings, InMemoryInventoryRepo, InMemoryReceivingRepo
from app.core.inventory.receiving import ReceivingService, line_total
from app.core.inventory.service import InventoryService

STORE = "store-1"
OTHER = "store-2"


class World:
    def __init__(self, **settings) -> None:
        self.clock = FixedClock(datetime(2026, 11, 18, 10, 0, tzinfo=UTC))
        self.stock = InMemoryInventoryRepo()
        for product_id in ("p-a", "p-b"):
            self.stock.add_product(STORE, product_id)
        self.repo = InMemoryReceivingRepo()
        self.audit_repo = InMemoryAuditRepo()
        self.service = ReceivingService(
            self.repo,
            InventoryService(self.stock, FakeSettings(settings), self.clock),
            AuditService(self.audit_repo, self.clock),
            self.clock,
        )

    def actions(self) -> list[str]:
        return [r.action for r in self.audit_repo.rows]

    async def posted(self, *lines: tuple[str, str, int]):
        draft = await self.service.create_receipt(STORE, "u1")
        for product_id, qty, cost in lines:
            await self.service.add_line(STORE, draft.receipt.id, product_id, qty, cost)
        return await self.service.post(STORE, draft.receipt.id, "u1")


@pytest.fixture
def world() -> World:
    return World()


async def test_supplier_create_list_filter_and_update_are_audited(world):
    ali = await world.service.create_supplier(STORE, "  Ali   Savdo ", "+998901112233")
    await world.service.create_supplier(STORE, "Zara Market")
    assert ali.name == "Ali Savdo"
    assert [s.name for s in await world.service.list_suppliers(STORE, "zara")] == ["Zara Market"]
    await world.service.update_supplier(STORE, ali.id, active=False)
    assert [s.name for s in await world.service.list_suppliers(STORE, active=True)] == [
        "Zara Market"
    ]
    assert world.actions() == ["supplier.create", "supplier.create", "supplier.update"]
    assert world.audit_repo.rows[-1].after["active"] is False


async def test_supplier_name_is_unique_per_store_case_insensitively(world):
    await world.service.create_supplier(STORE, "Ali Savdo")
    with pytest.raises(SupplierNameTaken):
        await world.service.create_supplier(STORE, "ali savdo")
    other = await world.service.create_supplier(OTHER, "Ali Savdo")
    assert other.store_id == OTHER


async def test_supplier_name_must_be_one_to_two_hundred_characters(world):
    for bad in ("   ", "x" * 201):
        with pytest.raises(SupplierNameInvalid):
            await world.service.create_supplier(STORE, bad)


async def test_draft_gets_sequential_numbers_and_supplier_of_other_store_is_refused(world):
    first = await world.service.create_receipt(STORE, "u1")
    second = await world.service.create_receipt(STORE, "u1")
    assert (first.receipt.number, second.receipt.number) == (1, 2)
    foreign = await world.service.create_supplier(OTHER, "Sam")
    with pytest.raises(SupplierNotFound):
        await world.service.create_receipt(STORE, "u1", foreign.id)
    assert world.actions().count("receipt.create") == 2


async def test_draft_lines_with_qty_cost_and_optional_expiry_and_totals(world):
    draft = await world.service.create_receipt(STORE, "u1")
    rid = draft.receipt.id
    view = await world.service.add_line(STORE, rid, "p-a", "1.255", 1999, date(2027, 1, 1))
    view = await world.service.add_line(STORE, rid, "p-b", "2", 500)
    assert [(x.product_id, x.qty, x.expiry_date) for x in view.lines] == [
        ("p-a", Decimal("1.255"), date(2027, 1, 1)),
        ("p-b", Decimal("2.000"), None),
    ]
    assert view.total == 2509 + 1000
    view = await world.service.update_line(STORE, rid, view.lines[1].id, qty="3", expiry_date=None)
    assert view.total == 2509 + 1500
    view = await world.service.remove_line(STORE, rid, view.lines[0].id)
    assert [x.product_id for x in view.lines] == ["p-b"]
    assert world.stock.movements == []


@pytest.mark.parametrize(
    ("qty", "cost", "total"),
    [("1.255", 1999, 2509), ("0.5", 1, 1), ("0.001", 499, 0), ("3", 0, 0)],
)
def test_line_total_rounds_half_up_to_whole_som(qty, cost, total):
    assert line_total(ReceiptLine("l", STORE, "r", "p", Decimal(qty), cost)) == total


@pytest.mark.parametrize("qty", ["0", "-1", "1.0001", "NaN"])
async def test_line_qty_must_be_positive_with_three_places(world, qty):
    draft = await world.service.create_receipt(STORE, "u1")
    with pytest.raises(ReceiptQtyInvalid):
        await world.service.add_line(STORE, draft.receipt.id, "p-a", qty, 100)


async def test_line_for_unknown_product_is_refused(world):
    draft = await world.service.create_receipt(STORE, "u1")
    with pytest.raises(InventoryProductNotFound):
        await world.service.add_line(STORE, draft.receipt.id, "p-zzz", "1", 100)


async def test_posting_creates_receipt_movements_and_updates_last_cost(world):
    view = await world.posted(("p-a", "2.5", 12000), ("p-b", "1", 700))
    assert view.receipt.status is ReceiptStatus.POSTED
    assert view.receipt.posted_by == "u1"
    assert [(m.type, m.qty, m.ref_type, m.ref_id, m.unit_cost) for m in world.stock.movements] == [
        (MovementType.RECEIPT, Decimal("2.500"), "receipt", view.receipt.id, 12000),
        (MovementType.RECEIPT, Decimal("1.000"), "receipt", view.receipt.id, 700),
    ]
    assert world.stock.stock[(STORE, "p-a")].on_hand == Decimal("2.500")
    assert world.stock.last_costs[(STORE, "p-a")] == 12000
    post_row = world.audit_repo.rows[-1]
    assert post_row.action == "receipt.post"
    assert post_row.after == {"number": 1, "lines": 2, "total": 30700}


async def test_posting_an_empty_draft_is_refused(world):
    draft = await world.service.create_receipt(STORE, "u1")
    with pytest.raises(ReceiptEmpty):
        await world.service.post(STORE, draft.receipt.id, "u1")


async def test_posted_receipt_is_read_only(world):
    view = await world.posted(("p-a", "1", 100))
    rid = view.receipt.id
    line_id = view.lines[0].id
    attempts = [
        world.service.update_receipt(STORE, rid, note="x"),
        world.service.add_line(STORE, rid, "p-a", "1", 1),
        world.service.update_line(STORE, rid, line_id, qty="2"),
        world.service.remove_line(STORE, rid, line_id),
        world.service.delete_receipt(STORE, rid),
        world.service.post(STORE, rid, "u1"),
    ]
    for attempt in attempts:
        with pytest.raises(ReceiptNotDraft):
            await attempt
    assert len(world.stock.movements) == 1


async def test_reverse_creates_counter_document_with_negative_adjust_movements(world):
    view = await world.posted(("p-a", "2", 100), ("p-b", "1.5", 200))
    counter = await world.service.reverse(STORE, view.receipt.id, " wrong  supplier ", "u2")
    original = await world.service.get_receipt(STORE, view.receipt.id)
    assert original.status is ReceiptStatus.REVERSED
    assert original.reversed_by_id == counter.receipt.id
    assert counter.receipt.reverses_id == original.id
    assert counter.receipt.status is ReceiptStatus.POSTED
    assert counter.receipt.number == 2
    assert counter.total == view.total
    reversal = [m for m in world.stock.movements if m.ref_type == "receipt_reversal"]
    assert [(m.type, m.qty, m.ref_id, m.note) for m in reversal] == [
        (MovementType.ADJUST, Decimal("-2.000"), counter.receipt.id, "wrong supplier"),
        (MovementType.ADJUST, Decimal("-1.500"), counter.receipt.id, "wrong supplier"),
    ]
    assert world.stock.stock[(STORE, "p-a")].on_hand == Decimal("0.000")
    assert world.stock.last_costs[(STORE, "p-a")] == 100
    assert world.audit_repo.rows[-1].action == "receipt.reverse"
    assert world.audit_repo.rows[-1].after["reason"] == "wrong supplier"


async def test_reversing_twice_a_draft_or_a_counter_document_is_refused(world):
    view = await world.posted(("p-a", "1", 100))
    counter = await world.service.reverse(STORE, view.receipt.id, "oops", "u1")
    draft = await world.service.create_receipt(STORE, "u1")
    for receipt_id in (view.receipt.id, counter.receipt.id, draft.receipt.id):
        with pytest.raises(ReceiptNotReversible):
            await world.service.reverse(STORE, receipt_id, "again", "u1")


async def test_reverse_needs_a_reason(world):
    view = await world.posted(("p-a", "1", 100))
    with pytest.raises(ReceiptReasonInvalid):
        await world.service.reverse(STORE, view.receipt.id, "   ", "u1")


async def test_reverse_respects_allow_negative_setting():
    world = World(**{"inventory.allow_negative": False})
    view = await world.posted(("p-a", "1", 100))
    world.stock.stock[(STORE, "p-a")].on_hand = Decimal("0.400")
    with pytest.raises(InventoryNegativeNotAllowed):
        await world.service.reverse(STORE, view.receipt.id, "oops", "u1")


async def test_receipt_of_other_store_is_not_found(world):
    view = await world.posted(("p-a", "1", 100))
    with pytest.raises(ReceiptNotFound):
        await world.service.view(OTHER, view.receipt.id)


async def test_list_filters_by_status_and_pages_by_number(world):
    await world.posted(("p-a", "1", 100))
    for _ in range(3):
        await world.service.create_receipt(STORE, "u1")
    page = await world.service.list_receipts(STORE, limit=2)
    assert [r.number for r, _ in page.items] == [4, 3]
    rest = await world.service.list_receipts(STORE, limit=2, cursor=page.next_cursor)
    assert [r.number for r, _ in rest.items] == [2, 1]
    assert rest.next_cursor is None
    posted = await world.service.list_receipts(STORE, status=ReceiptStatus.POSTED)
    assert [(r.number, t.total, t.line_count) for r, t in posted.items] == [(1, 100, 1)]


async def test_list_rejects_bad_cursor_and_reversed_date_range(world):
    with pytest.raises(ReceiptInvalidCursor):
        await world.service.list_receipts(STORE, cursor="abc")
    with pytest.raises(ReceiptInvalidDateRange):
        await world.service.list_receipts(
            STORE, date_from=date(2026, 11, 2), date_to=date(2026, 11, 1)
        )


async def test_list_date_filter_uses_tashkent_days(world):
    world.clock.at = datetime(2026, 11, 17, 20, 30, tzinfo=UTC)
    await world.service.create_receipt(STORE, "u1")
    on_18th = await world.service.list_receipts(
        STORE, date_from=date(2026, 11, 18), date_to=date(2026, 11, 18)
    )
    assert [r.number for r, _ in on_18th.items] == [1]


async def test_choosing_an_inactive_supplier_for_a_draft_is_refused(world):
    supplier = await world.service.create_supplier(STORE, "Ali Savdo")
    await world.service.update_supplier(STORE, supplier.id, active=False)
    with pytest.raises(SupplierInactive):
        await world.service.create_receipt(STORE, "u1", supplier.id)
    draft = await world.service.create_receipt(STORE, "u1")
    with pytest.raises(SupplierInactive):
        await world.service.update_receipt(STORE, draft.receipt.id, supplier_id=supplier.id)


async def test_a_draft_keeps_its_supplier_after_the_supplier_is_deactivated(world):
    supplier = await world.service.create_supplier(STORE, "Ali Savdo")
    draft = await world.service.create_receipt(STORE, "u1", supplier.id)
    await world.service.update_supplier(STORE, supplier.id, active=False)
    view = await world.service.update_receipt(
        STORE, draft.receipt.id, supplier_id=supplier.id, note="kech keldi"
    )
    assert (view.receipt.supplier_id, view.receipt.note) == (supplier.id, "kech keldi")


async def test_draft_header_change_is_audited_with_before_and_after(world):
    supplier = await world.service.create_supplier(STORE, "Ali Savdo")
    draft = await world.service.create_receipt(STORE, "u1")
    await world.service.update_receipt(STORE, draft.receipt.id, supplier_id=supplier.id, note="x")
    row = world.audit_repo.rows[-1]
    assert row.action == "receipt.update"
    assert row.before == {"supplier_id": None, "note": None}
    assert row.after == {"supplier_id": supplier.id, "note": "x"}


async def test_draft_header_no_op_write_records_no_audit(world):
    draft = await world.service.create_receipt(STORE, "u1", note="x")
    count = len(world.audit_repo.rows)
    await world.service.update_receipt(STORE, draft.receipt.id, supplier_id=None, note=" x ")
    assert len(world.audit_repo.rows) == count


async def test_too_long_supplier_phone_or_note_is_a_supplier_field_error(world):
    with pytest.raises(SupplierFieldInvalid) as phone:
        await world.service.create_supplier(STORE, "Ali Savdo", phone="9" * 33)
    assert (phone.value.code, phone.value.fields) == (
        "supplier.field_invalid",
        {"phone": "too_long"},
    )
    supplier = await world.service.create_supplier(STORE, "Zara Savdo")
    with pytest.raises(SupplierFieldInvalid) as note:
        await world.service.update_supplier(STORE, supplier.id, note="n" * 501)
    assert note.value.fields == {"note": "too_long"}


async def test_too_long_receipt_note_is_a_receipt_field_error(world):
    with pytest.raises(ReceiptFieldInvalid):
        await world.service.create_receipt(STORE, "u1", note="n" * 501)


async def test_adding_a_line_for_an_archived_product_is_refused(world):
    world.repo.inactive_products.add("p-a")
    draft = await world.service.create_receipt(STORE, "u1")
    with pytest.raises(ReceiptProductInactive) as error:
        await world.service.add_line(STORE, draft.receipt.id, "p-a", "1", 100)
    assert error.value.code == "receipt.product_inactive"
    assert (await world.service.view(STORE, draft.receipt.id)).lines == []
