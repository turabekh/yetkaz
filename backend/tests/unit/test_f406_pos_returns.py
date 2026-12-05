from datetime import timedelta
from decimal import Decimal

import pytest

from app.core.inventory.fakes import FakeSettings
from app.core.sales.entities import PaymentMethod, ReturnLineDraft, SaleLineDraft, SalePayment
from app.core.sales.errors import (
    PosShiftRequired,
    SaleHasReturns,
    SaleReturnExceeds,
    SaleReturnLineInvalid,
    SaleReturnTooLate,
    SaleReturnVoided,
)
from app.core.sales.fakes import InMemoryReturnRepo
from app.core.sales.returns import PosService, refund_amount
from tests.unit.test_f112_quick_sell import STORE
from tests.unit.test_f406_pos import PosWorld

CASH = PaymentMethod.CASH
CARD = PaymentMethod.CARD


class ReturnWorld(PosWorld):
    def __init__(self) -> None:
        super().__init__()
        self.returns = InMemoryReturnRepo(self.repo)
        self.service.returns = self.returns
        self.settings = FakeSettings(
            {
                "pos.return_days": 14,
                "pos.receipt_header": "Ali do'koni",
                "pos.receipt_footer": "Rahmat",
                "store.name": "Yetkaz",
            }
        )
        self.pos = PosService(
            self.service,
            self.repo,
            self.returns,
            self.shift_repo,
            self.service.inventory,
            self.service.audit,
            self.clock,
            self.settings,
        )

    async def rice_sale(
        self, qty="1", payments=None, client="0190a000-0000-7000-8000-0000000000c1"
    ):
        return await self.service.complete_pos(
            STORE,
            "u-ali",
            client,
            payments or [SalePayment(CASH, line_total(qty))],
            None,
            [SaleLineDraft("p-rice", qty)],
        )

    async def give_back(self, sale, qty, client, method="cash", line=None):
        return await self.pos.return_sale(
            STORE,
            "u-ali",
            client,
            sale.sale.id,
            method,
            "broken bag",
            [ReturnLineDraft(line or sale.lines[0].id, qty)],
        )


def line_total(qty: str) -> int:
    return int((Decimal(qty) * 13999).quantize(Decimal(1)))


def c(n: int) -> str:
    return f"0190a000-0000-7000-8000-{n:012d}"


REFUND_CASES = [
    (Decimal("0"), Decimal("0.5"), 13999, 7000),
    (Decimal("0.5"), Decimal("0.5"), 13999, 6999),
    (Decimal("0"), Decimal("1"), 13999, 13999),
    (Decimal("0.333"), Decimal("0.333"), 1000, 333),
]


@pytest.mark.parametrize(("already", "qty", "price", "expected"), REFUND_CASES)
def test_refund_rounding_is_cumulative_half_up_so_parts_add_up_to_the_line(
    already, qty, price, expected
):
    assert refund_amount(already, qty, price) == expected


async def test_two_partial_returns_refund_exactly_the_line_and_a_third_is_refused():
    world = ReturnWorld()
    await world.shifts.open(STORE, "u-ali", 0)
    sale, _ = await world.rice_sale()
    first, _ = await world.give_back(sale, "0.5", c(1))
    second, _ = await world.give_back(sale, "0.5", c(2), method="card")
    assert (first.ret.total, second.ret.total) == (7000, 6999)
    assert first.ret.total + second.ret.total == sale.sale.total
    with pytest.raises(SaleReturnExceeds):
        await world.give_back(sale, "0.001", c(3))
    assert world.on_hand("p-rice") == Decimal("10.000")
    moves = [m for m in world.stock.movements if m.ref_type == "sale_return"]
    assert sorted(m.qty for m in moves) == [Decimal("0.500"), Decimal("0.500")]
    assert {str(m.type) for m in moves} == {"return"}
    assert world.actions().count("pos.return") == 2
    found = await world.pos.lookup(STORE, sale.sale.number)
    assert found.returned == {sale.lines[0].id: Decimal("1.000")}


async def test_return_replayed_with_the_same_client_id_is_written_once():
    world = ReturnWorld()
    await world.shifts.open(STORE, "u-ali", 0)
    sale, _ = await world.rice_sale()
    first, created = await world.give_back(sale, "0.2", c(1))
    again, created_again = await world.give_back(sale, "0.2", c(1))
    assert (created, created_again, again.ret.id) == (True, False, first.ret.id)
    assert world.on_hand("p-rice") == Decimal("9.200")


async def test_return_needs_an_open_shift_and_a_line_of_that_sale():
    world = ReturnWorld()
    shift = await world.shifts.open(STORE, "u-ali", 0)
    sale, _ = await world.rice_sale()
    with pytest.raises(SaleReturnLineInvalid):
        await world.give_back(sale, "0.1", c(1), line="nope")
    await world.shifts.close(STORE, "u-ali", shift.id, 13999, None, any_cashier=False)
    with pytest.raises(PosShiftRequired):
        await world.give_back(sale, "0.1", c(2))
    assert world.returns.sales.returns == {}


@pytest.mark.parametrize(("days", "allowed"), [(14, True), (15, False)])
async def test_return_window_counts_store_days_from_the_sale(days, allowed):
    world = ReturnWorld()
    await world.shifts.open(STORE, "u-ali", 0)
    sale, _ = await world.rice_sale()
    world.clock.advance(timedelta(days=days))
    if allowed:
        view, _ = await world.give_back(sale, "1", c(1))
        assert view.ret.total == 13999
    else:
        with pytest.raises(SaleReturnTooLate):
            await world.give_back(sale, "1", c(1))


async def test_voided_sale_cannot_be_returned_and_returned_sale_cannot_be_voided():
    world = ReturnWorld()
    await world.shifts.open(STORE, "u-ali", 0)
    voided, _ = await world.rice_sale(client=c(10))
    await world.service.void(STORE, "u-ali", voided.sale.id, "mistake")
    with pytest.raises(SaleReturnVoided):
        await world.give_back(voided, "0.1", c(1))
    kept, _ = await world.rice_sale(client=c(11))
    await world.give_back(kept, "0.1", c(2))
    with pytest.raises(SaleHasReturns):
        await world.service.void(STORE, "u-ali", kept.sale.id, "mistake")


async def test_report_and_close_subtract_cash_refunds_and_skip_voided_sales():
    world = ReturnWorld()
    shift = await world.shifts.open(STORE, "u-ali", 50000)
    cash, _ = await world.rice_sale(client=c(1))
    await world.rice_sale(payments=[SalePayment(CARD, 13999)], client=c(2))
    await world.rice_sale(payments=[SalePayment(CASH, 4000), SalePayment(CARD, 9999)], client=c(3))
    voided, _ = await world.rice_sale(client=c(4))
    await world.service.void(STORE, "u-ali", voided.sale.id, "mistake")
    await world.give_back(cash, "0.5", c(5))
    report = await world.shifts.report(STORE, "u-ali", shift.id, any_cashier=False)
    t = report.totals
    assert (t.cash_sales, t.card_sales, t.cash_refunds, t.card_refunds) == (
        17999,
        23998,
        7000,
        0,
    )
    assert (t.sales_count, t.returns_count, t.voided_count) == (3, 1, 1)
    assert (report.expected_cash, report.cashier_username) == (60999, "ali")
    closed = await world.shifts.close(STORE, "u-ali", shift.id, 61000, None, any_cashier=False)
    assert (closed.expected_cash, closed.difference) == (60999, 1)
    listed = await world.shifts.list_day(STORE, "u-sam", any_cashier=False)
    assert listed == []
    mine = await world.shifts.list_day(STORE, "u-sam", any_cashier=True, cashier_id="u-ali")
    assert [r.shift.id for r in mine] == [shift.id]


async def test_receipts_carry_header_footer_lines_payments_and_change_without_reason():
    world = ReturnWorld()
    await world.shifts.open(STORE, "u-ali", 0)
    sale, _ = await world.service.complete_pos(
        STORE,
        "u-ali",
        c(1),
        [SalePayment(CASH, 13999)],
        20000,
        [SaleLineDraft("p-rice", "1")],
    )
    receipt = await world.pos.sale_receipt(STORE, sale.sale.id)
    assert (receipt.header, receipt.footer, receipt.store_name) == (
        "Ali do'koni",
        "Rahmat",
        "Yetkaz",
    )
    assert (receipt.total, receipt.cash_tendered, receipt.change, receipt.cashier) == (
        13999,
        20000,
        6001,
        "ali",
    )
    assert [(x.name_uz, x.unit, x.qty) for x in receipt.lines] == [
        (sale.lines[0].name_uz, "kg", Decimal("1.000"))
    ]
    ret, _ = await world.give_back(sale, "0.5", c(2), method="card")
    back = await world.pos.return_receipt(STORE, ret.ret.id)
    assert (back.kind, back.sale_number, back.total) == ("return", sale.sale.number, 7000)
    assert [(p.method, p.amount) for p in back.payments] == [(CARD, 7000)]
    assert "broken bag" not in repr(back)
