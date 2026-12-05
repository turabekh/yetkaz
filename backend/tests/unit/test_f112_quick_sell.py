from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.inventory.entities import MovementType, StockLevel
from app.core.inventory.errors import InventoryNegativeNotAllowed, InventoryProductNotFound
from app.core.inventory.fakes import FakeSettings, InMemoryInventoryRepo
from app.core.inventory.service import InventoryService
from app.core.sales.entities import SaleLineDraft, SaleProduct, SaleStatus
from app.core.sales.errors import (
    SaleEmpty,
    SaleNotCompleted,
    SalePaymentInvalid,
    SaleProductInactive,
    SaleQtyInvalid,
    SaleQtyStep,
    SaleReasonInvalid,
    SaleTooManyLines,
    SaleVoidTooLate,
)
from app.core.sales.fakes import InMemoryReturnRepo, InMemorySaleRepo, InMemoryShiftRepo
from app.core.sales.quick_sell import SaleService, line_amount

STORE = "store-1"
CLIENT = "0190a000-0000-7000-8000-000000000001"


def product(pid: str, **extra) -> SaleProduct:
    values = {
        "id": pid,
        "name_uz": f"{pid}-uz",
        "name_ru": f"{pid}-ru",
        "unit": "pcs",
        "step": Decimal("1.000"),
        "is_weighed": False,
        "price": 5000,
        "last_cost": 4000,
        "active": True,
    }
    values.update(extra)
    return SaleProduct(**values)


class World:
    def __init__(self, now: datetime, **settings) -> None:
        self.clock = FixedClock(now)
        self.stock = InMemoryInventoryRepo()
        self.repo = InMemorySaleRepo()
        self.repo.users["u-ali"] = "ali"
        for item in (
            product("p-bread"),
            product("p-rice", unit="kg", step=Decimal("0.001"), is_weighed=True, price=13999),
            product("p-old", active=False),
            product("p-meat", unit="kg", step=Decimal("0.500"), is_weighed=True, price=100000),
        ):
            self.repo.add_product(STORE, item)
            self.stock.add_product(STORE, item.id)
            self.stock.stock[(STORE, item.id)] = StockLevel(STORE, item.id, Decimal("10.000"))
        self.audit_repo = InMemoryAuditRepo()
        self.service = SaleService(
            self.repo,
            InventoryService(self.stock, FakeSettings(settings), self.clock),
            AuditService(self.audit_repo, self.clock),
            self.clock,
            InMemoryShiftRepo(self.repo),
            InMemoryReturnRepo(self.repo),
        )

    def on_hand(self, pid: str) -> Decimal:
        return self.stock.stock[(STORE, pid)].on_hand

    def actions(self) -> list[str]:
        return [e.action for e in self.audit_repo.rows]

    async def sell(self, *lines, client=CLIENT, method="cash"):
        drafts = [SaleLineDraft(p, q) for p, q in lines]
        return await self.service.complete(STORE, "u-ali", client, method, drafts)


NOON = datetime(2026, 11, 18, 7, 0, tzinfo=UTC)


@pytest.fixture
def world() -> World:
    return World(NOON)


async def test_completing_a_sale_posts_sale_instore_movements_and_lowers_on_hand(world):
    view, created = await world.sell(("p-bread", "2"), ("p-rice", "1.250"))
    assert created
    assert view.sale.number == 1
    assert view.sale.status is SaleStatus.COMPLETED
    assert view.cashier_username == "ali"
    assert [(m.type, m.qty, m.ref_type, m.ref_id, m.unit_cost) for m in world.stock.movements] == [
        (MovementType.SALE_INSTORE, Decimal("-2.000"), "sale", view.sale.id, 4000),
        (MovementType.SALE_INSTORE, Decimal("-1.250"), "sale", view.sale.id, 4000),
    ]
    assert world.on_hand("p-bread") == Decimal("8.000")
    assert world.on_hand("p-rice") == Decimal("8.750")
    assert view.sale.total == 10000 + 17499
    assert world.actions() == ["sale.complete"]
    after = world.audit_repo.rows[0].after
    assert (after["number"], after["total"], after["payment_method"]) == (1, 27499, "cash")
    assert len(after["lines"]) == 2


async def test_replaying_the_same_client_id_returns_the_existing_sale_without_a_second_movement(
    world,
):
    first, _ = await world.sell(("p-bread", "1"))
    again, created = await world.sell(("p-bread", "5"), method="card")
    assert not created
    assert again.sale.id == first.sale.id
    assert len(world.stock.movements) == 1
    assert world.on_hand("p-bread") == Decimal("9.000")
    assert world.actions() == ["sale.complete"]


async def test_duplicate_product_lines_are_merged_into_one_line_and_one_movement(world):
    view, _ = await world.sell(("p-bread", "1"), ("p-bread", "2"))
    assert [(x.product_id, x.qty, x.line_total) for x in view.lines] == [
        ("p-bread", Decimal("3.000"), 15000)
    ]
    assert len(world.stock.movements) == 1


@pytest.mark.parametrize(
    ("qty", "price", "expected"),
    [
        (Decimal("1.250"), 13999, 17499),
        (Decimal("0.500"), 1001, 501),
        (Decimal("0.500"), 1003, 502),
        (Decimal("0.333"), 1500, 500),
        (Decimal("2.000"), 7000, 14000),
    ],
)
def test_line_total_rounds_half_up_to_whole_som(qty, price, expected):
    assert line_amount(qty, price) == expected


async def test_unit_price_is_the_product_price_at_completion(world):
    view, _ = await world.sell(("p-rice", "0.500"))
    (line,) = view.lines
    assert (line.unit_price, line.line_total, line.unit_cost) == (13999, 7000, 4000)


async def test_non_weighed_quantity_must_be_a_multiple_of_its_step(world):
    with pytest.raises(SaleQtyStep):
        await world.sell(("p-bread", "1.5"))
    assert world.stock.movements == []


async def test_inactive_product_is_refused(world):
    with pytest.raises(SaleProductInactive):
        await world.sell(("p-old", "1"))
    assert world.repo.sales == {}


async def test_unknown_product_is_refused(world):
    with pytest.raises(InventoryProductNotFound):
        await world.sell(("p-nope", "1"))


@pytest.mark.parametrize("qty", ["0", "-1", "1.2345", "NaN", "Infinity", "abc"])
async def test_bad_quantities_are_refused(world, qty):
    with pytest.raises(SaleQtyInvalid):
        await world.sell(("p-rice", qty))


async def test_empty_and_oversized_carts_and_bad_payment_are_refused(world):
    with pytest.raises(SaleEmpty):
        await world.sell()
    with pytest.raises(SaleTooManyLines):
        await world.sell(*[("p-bread", "1")] * 201)
    with pytest.raises(SalePaymentInvalid):
        await world.sell(("p-bread", "1"), method="cheque")


async def test_negative_stock_refused_when_allow_negative_is_off():
    world = World(NOON, **{"inventory.allow_negative": False})
    with pytest.raises(InventoryNegativeNotAllowed):
        await world.sell(("p-bread", "11"))
    assert world.on_hand("p-bread") == Decimal("10.000")


async def test_voiding_posts_return_movements_and_restores_on_hand(world):
    view, _ = await world.sell(("p-bread", "2"), ("p-rice", "1.250"))
    voided = await world.service.void(STORE, "u-admin", view.sale.id, "  wrong   item ")
    assert voided.sale.status is SaleStatus.VOIDED
    assert (voided.sale.void_reason, voided.sale.voided_by) == ("wrong item", "u-admin")
    returns = [m for m in world.stock.movements if m.type is MovementType.RETURN]
    assert [(m.qty, m.ref_type, m.ref_id) for m in returns] == [
        (Decimal("2.000"), "sale_void", view.sale.id),
        (Decimal("1.250"), "sale_void", view.sale.id),
    ]
    assert world.on_hand("p-bread") == Decimal("10.000")
    assert world.on_hand("p-rice") == Decimal("10.000")
    assert world.actions() == ["sale.complete", "sale.void"]
    assert world.audit_repo.rows[1].after == {
        "number": 1,
        "reason": "wrong item",
        "total": view.sale.total,
    }


async def test_voiding_twice_is_refused_as_not_completed(world):
    view, _ = await world.sell(("p-bread", "1"))
    await world.service.void(STORE, "u-admin", view.sale.id, "mistake")
    with pytest.raises(SaleNotCompleted):
        await world.service.void(STORE, "u-admin", view.sale.id, "mistake")


@pytest.mark.parametrize("reason", ["", "  a ", "x" * 501])
async def test_void_reason_must_be_3_to_500_characters(world, reason):
    view, _ = await world.sell(("p-bread", "1"))
    with pytest.raises(SaleReasonInvalid):
        await world.service.void(STORE, "u-admin", view.sale.id, reason)


async def test_void_is_allowed_until_tashkent_midnight_and_refused_after():
    sold_at = datetime(2026, 11, 18, 18, 30, tzinfo=UTC)
    world = World(sold_at)
    view, _ = await world.sell(("p-bread", "1"))
    world.clock.at = sold_at + timedelta(minutes=29)
    await world.service.void(STORE, "u-admin", view.sale.id, "late but same day")
    second, _ = await world.sell(("p-bread", "1"), client="0190a000-0000-7000-8000-000000000002")
    world.clock.at = datetime(2026, 11, 18, 19, 0, tzinfo=UTC)
    with pytest.raises(SaleVoidTooLate):
        await world.service.void(STORE, "u-admin", second.sale.id, "next day now")


async def test_sale_made_after_utc_19_counts_for_the_next_tashkent_day_and_can_be_voided_then():
    world = World(datetime(2026, 11, 18, 19, 30, tzinfo=UTC))
    view, _ = await world.sell(("p-bread", "1"))
    world.clock.at = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)
    voided = await world.service.void(STORE, "u-admin", view.sale.id, "same tashkent day")
    assert voided.sale.status is SaleStatus.VOIDED


async def test_day_list_totals_count_completed_sales_by_payment_method(world):
    await world.sell(("p-bread", "1"), client="0190a000-0000-7000-8000-00000000000a")
    await world.sell(("p-bread", "2"), client="0190a000-0000-7000-8000-00000000000b", method="card")
    third, _ = await world.sell(("p-bread", "3"), client="0190a000-0000-7000-8000-00000000000c")
    await world.service.void(STORE, "u-admin", third.sale.id, "mistake")
    day = await world.service.list_day(STORE)
    assert [x.sale.number for x in day.items] == [3, 2, 1]
    assert (day.totals.cash, day.totals.card, day.totals.count) == (5000, 10000, 2)
    voided = await world.service.list_day(STORE, status=SaleStatus.VOIDED)
    assert [x.sale.number for x in voided.items] == [3]
    other_day = await world.service.list_day(STORE, NOON.date() + timedelta(days=1))
    assert other_day.items == []


async def test_merged_quantity_over_the_ledger_limit_is_refused_before_any_write(world):
    with pytest.raises(SaleQtyInvalid):
        await world.sell(("p-bread", "600000000"), ("p-bread", "600000000"))
    assert world.stock.movements == []


async def test_weighed_product_with_a_coarse_step_accepts_any_weight(world):
    view, _ = await world.sell(("p-meat", "1.237"))
    assert [(x.qty, x.line_total) for x in view.lines] == [(Decimal("1.237"), 123700)]
