from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.core.audit.service import AuditService
from app.core.sales.entities import PaymentMethod, SaleLineDraft, SalePayment, SaleStatus
from app.core.sales.errors import (
    PosCashInvalid,
    PosShiftAlreadyOpen,
    PosShiftClosed,
    PosShiftNotFound,
    PosShiftRequired,
    SalePaymentInvalid,
    SalePaymentsMismatch,
    SaleTenderedInvalid,
)
from app.core.sales.fakes import InMemoryShiftRepo
from app.core.sales.quick_sell import check_tendered, clean_payments
from app.core.sales.shifts import ShiftService
from tests.unit.test_f112_quick_sell import STORE, World

CASH = PaymentMethod.CASH
CARD = PaymentMethod.CARD
NOW = datetime(2026, 12, 5, 7, 0, tzinfo=UTC)


class PosWorld(World):
    def __init__(self) -> None:
        super().__init__(NOW)
        self.shift_repo = InMemoryShiftRepo(self.repo)
        self.service.shifts = self.shift_repo
        self.shifts = ShiftService(
            self.shift_repo, AuditService(self.audit_repo, self.clock), self.clock
        )

    async def pos_sell(
        self, payments, tendered=None, client="0190a000-0000-7000-8000-0000000000a1"
    ):
        return await self.service.complete_pos(
            STORE, "u-ali", client, payments, tendered, [SaleLineDraft("p-bread", "2")]
        )


SPLIT_CASES = [
    ([SalePayment(CASH, 10000)], None),
    ([SalePayment(CARD, 10000)], None),
    ([SalePayment(CASH, 4000), SalePayment(CARD, 6000)], None),
    ([SalePayment(CASH, 4000), SalePayment(CARD, 5000)], SalePaymentsMismatch),
    ([SalePayment(CASH, 0), SalePayment(CARD, 10000)], SalePaymentsMismatch),
    ([SalePayment(CASH, -1), SalePayment(CARD, 10001)], SalePaymentsMismatch),
    ([SalePayment(CASH, 5000), SalePayment(CASH, 5000)], SalePaymentInvalid),
    ([SalePayment(PaymentMethod.SPLIT, 10000)], SalePaymentInvalid),
    ([], SalePaymentsMismatch),
]


@pytest.mark.parametrize(("payments", "error"), SPLIT_CASES)
def test_split_payments_must_be_distinct_positive_and_sum_to_total(payments, error):
    if error is None:
        assert sum(p.amount for p in clean_payments(payments, 10000)) == 10000
    else:
        with pytest.raises(error):
            clean_payments(payments, 10000)


def test_tendered_must_cover_the_cash_part_and_needs_a_cash_part():
    check_tendered([SalePayment(CASH, 4000), SalePayment(CARD, 6000)], 5000)
    check_tendered([SalePayment(CASH, 4000)], None)
    with pytest.raises(SaleTenderedInvalid):
        check_tendered([SalePayment(CASH, 4000)], 3999)
    with pytest.raises(SaleTenderedInvalid):
        check_tendered([SalePayment(CARD, 4000)], 5000)
    with pytest.raises(SaleTenderedInvalid):
        check_tendered([SalePayment(CASH, 4000)], True)


async def test_pos_sale_without_open_shift_is_refused_and_writes_nothing():
    world = PosWorld()
    with pytest.raises(PosShiftRequired):
        await world.pos_sell([SalePayment(CASH, 10000)])
    assert world.repo.sales == {}
    assert world.on_hand("p-bread") == Decimal("10.000")


async def test_split_sale_records_payments_change_shift_and_split_method():
    world = PosWorld()
    shift = await world.shifts.open(STORE, "u-ali", 50000)
    view, created = await world.pos_sell(
        [SalePayment(CARD, 6000), SalePayment(CASH, 4000)], tendered=5000
    )
    assert created
    assert view.sale.payment_method is PaymentMethod.SPLIT
    assert view.sale.shift_id == shift.id
    assert [(p.method, p.amount) for p in view.payments] == [(CASH, 4000), (CARD, 6000)]
    assert (view.sale.cash_tendered, view.change) == (5000, 1000)
    assert world.on_hand("p-bread") == Decimal("8.000")


async def test_quick_sell_writes_one_payment_for_the_whole_total():
    world = PosWorld()
    view, _ = await world.sell(("p-bread", "1"), method="card")
    assert [(p.method, p.amount) for p in view.payments] == [(CARD, 5000)]
    assert (view.sale.shift_id, view.change) == (None, None)
    with pytest.raises(SalePaymentInvalid):
        await world.sell(
            ("p-bread", "1"), client="0190a000-0000-7000-8000-0000000000b1", method="split"
        )


async def test_shift_close_expects_opening_plus_cash_of_completed_sales_only():
    world = PosWorld()
    shift = await world.shifts.open(STORE, "u-ali", 50000)
    with pytest.raises(PosShiftAlreadyOpen):
        await world.shifts.open(STORE, "u-ali", 0)
    await world.pos_sell([SalePayment(CASH, 4000), SalePayment(CARD, 6000)])
    voided, _ = await world.pos_sell(
        [SalePayment(CASH, 10000)], client="0190a000-0000-7000-8000-0000000000a2"
    )
    world.repo.sales[voided.sale.id].status = SaleStatus.VOIDED
    with pytest.raises(PosShiftNotFound):
        await world.shifts.close(STORE, "u-sam", shift.id, 0, None, any_cashier=False)
    closed = await world.shifts.close(
        STORE, "u-ali", shift.id, 53000, "  short  ", any_cashier=False
    )
    assert (closed.expected_cash, closed.closing_cash, closed.difference) == (54000, 53000, -1000)
    assert closed.note == "short"
    with pytest.raises(PosShiftClosed):
        await world.shifts.close(STORE, "u-ali", shift.id, 0, None, any_cashier=True)
    assert world.actions().count("pos.shift_close") == 1


@pytest.mark.parametrize("amount", [-1, True, 10**18, "5"])
async def test_shift_cash_amounts_are_bounded_whole_som(amount):
    world = PosWorld()
    with pytest.raises(PosCashInvalid):
        await world.shifts.open(STORE, "u-ali", amount)
