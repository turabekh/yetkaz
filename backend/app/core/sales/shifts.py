from dataclasses import dataclass
from datetime import date, timedelta

from app.core.audit.service import AuditService, store_day_start
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.sales.entities import PosShift, ShiftReport, ShiftStatus
from app.core.sales.errors import PosCashInvalid, PosShiftClosed, PosShiftNotFound
from app.core.sales.ports import ShiftRepo
from app.core.sales.quick_sell import clean_money, store_date

MAX_NOTE = 500


def shift_audit(shift: PosShift) -> dict[str, object]:
    return {
        "status": str(shift.status),
        "cashier_id": shift.cashier_id,
        "opening_cash": shift.opening_cash,
        "closing_cash": shift.closing_cash,
        "expected_cash": shift.expected_cash,
        "difference": shift.difference,
        "note": shift.note,
    }


def cash_amount(value: object, name: str) -> int:
    amount = clean_money(value)
    if amount is None:
        raise PosCashInvalid(fields={name: "invalid"})
    return amount


@dataclass
class ShiftService:
    repo: ShiftRepo
    audit: AuditService
    clock: Clock

    async def current(self, store_id: str, cashier_id: str) -> PosShift | None:
        return await self.repo.open_for(store_id, cashier_id)

    async def open(self, store_id: str, cashier_id: str, opening_cash: object) -> PosShift:
        shift = PosShift(
            id=new_id(),
            store_id=store_id,
            cashier_id=cashier_id,
            status=ShiftStatus.OPEN,
            opened_at=self.clock.now(),
            opening_cash=cash_amount(opening_cash, "opening_cash"),
        )
        await self.repo.add(shift)
        await self.audit.record(
            "pos.shift_open", "pos_shift", shift.id, None, shift_audit(shift), store_id=store_id
        )
        return shift

    async def close(
        self,
        store_id: str,
        actor_id: str,
        shift_id: str,
        closing_cash: object,
        note: str | None,
        any_cashier: bool,
    ) -> PosShift:
        counted = cash_amount(closing_cash, "closing_cash")
        clean_note = " ".join(note.split())[:MAX_NOTE] if isinstance(note, str) else ""
        shift = await self.repo.get(store_id, shift_id, lock=True)
        if shift is None or (not any_cashier and shift.cashier_id != actor_id):
            raise PosShiftNotFound()
        if shift.status is not ShiftStatus.OPEN:
            raise PosShiftClosed()
        before = shift_audit(shift)
        totals = await self.repo.totals(store_id, shift.id)
        expected = ShiftReport(shift, None, totals).expected_cash
        shift.status = ShiftStatus.CLOSED
        shift.closed_at = self.clock.now()
        shift.closed_by = actor_id
        shift.closing_cash = counted
        shift.expected_cash = expected
        shift.difference = counted - expected
        shift.note = clean_note or None
        await self.repo.save(shift)
        await self.audit.record(
            "pos.shift_close", "pos_shift", shift.id, before, shift_audit(shift), store_id=store_id
        )
        return shift

    async def report(
        self, store_id: str, actor_id: str, shift_id: str, any_cashier: bool
    ) -> ShiftReport:
        shift = await self.repo.get(store_id, shift_id)
        if shift is None or (not any_cashier and shift.cashier_id != actor_id):
            raise PosShiftNotFound()
        totals = await self.repo.totals(store_id, shift.id)
        names = await self.repo.usernames(store_id, [shift.cashier_id])
        return ShiftReport(shift, names.get(shift.cashier_id), totals)

    async def list_day(
        self,
        store_id: str,
        actor_id: str,
        any_cashier: bool,
        day: date | None = None,
        cashier_id: str | None = None,
    ) -> list[ShiftReport]:
        target = day or store_date(self.clock.now())
        who = cashier_id if any_cashier else actor_id
        shifts = await self.repo.list(
            store_id, store_day_start(target), store_day_start(target + timedelta(days=1)), who
        )
        names = await self.repo.usernames(store_id, {s.cashier_id for s in shifts})
        return [
            ShiftReport(s, names.get(s.cashier_id), await self.repo.totals(store_id, s.id))
            for s in shifts
        ]
