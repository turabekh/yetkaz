from datetime import UTC, datetime, timedelta

from app.core.clock import FixedClock
from app.core.inventory.fakes import FakeSettings
from app.core.orders.board import (
    BOARD_STATUSES,
    BoardRow,
    BoardService,
    BoardSummary,
    card_for,
    tashkent_day_bounds,
)

NOW = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)


def row(
    number: int = 1,
    status: str = "confirmed",
    age: int = 0,
    in_status: int = 0,
    method: str = "cash",
    paid: int = 0,
    total: int = 10000,
) -> BoardRow:
    return BoardRow(
        id=f"o{number}",
        number=number,
        status=status,
        placed_at=NOW - timedelta(minutes=age),
        status_since=NOW - timedelta(minutes=in_status),
        customer_name="Ali",
        customer_phone="+998901234567",
        landmark="Bozor",
        total=total,
        amount_paid=paid,
        payment_method=method,
        payment_status="unpaid",
        picker=None,
        courier=None,
        pending_requests=0,
    )


class FakeBoardRepo:
    def __init__(self, rows: list[BoardRow]) -> None:
        self.data = rows

    async def counts(self, store_id, statuses):
        counts: dict[str, int] = {}
        for r in self.data:
            counts[r.status] = counts.get(r.status, 0) + 1
        return counts

    async def rows(self, store_id, statuses, per_status):
        return list(self.data)

    async def finished_between(self, store_id, low, high):
        return BoardSummary(2, 1)

    async def version(self, store_id, statuses):
        return "v1"


def test_late_flag_appears_only_after_the_late_threshold():
    cases = [(45, False), (46, True)]
    for age, late in cases:
        card = card_for(row(age=age, in_status=0), NOW, 45, 20)
        assert ("late" in card.flags) is late, age
        assert card.age_minutes == age


def test_stuck_flag_only_for_confirmed_and_packed_past_threshold():
    cases = [
        ("confirmed", 20, False),
        ("confirmed", 21, True),
        ("packed", 21, True),
        ("picking", 60, False),
        ("out_for_delivery", 60, False),
    ]
    for status, minutes, stuck in cases:
        card = card_for(row(status=status, in_status=minutes), NOW, 45, 20)
        assert ("stuck" in card.flags) is stuck, (status, minutes)
        assert card.status_minutes == minutes


def test_transfer_unpaid_follows_amount_due_and_status_flags_follow_status():
    unpaid = card_for(row(method="transfer", paid=4000), NOW, 45, 20)
    assert unpaid.amount_due == 6000
    assert "transfer_unpaid" in unpaid.flags
    paid = card_for(row(method="transfer", paid=10000), NOW, 45, 20)
    assert (paid.amount_due, "transfer_unpaid" in paid.flags) == (0, False)
    cash = card_for(row(method="cash"), NOW, 45, 20)
    assert "transfer_unpaid" not in cash.flags
    assert card_for(row(status="awaiting_customer"), NOW, 45, 20).flags == ["awaiting_customer"]
    assert card_for(row(status="delivery_failed"), NOW, 45, 20).flags == ["delivery_failed"]


async def test_board_groups_by_active_status_oldest_first_with_counts():
    rows = [
        row(1, "packed", age=5),
        row(2, "confirmed", age=3),
        row(3, "confirmed", age=30),
        row(4, "out_for_delivery", age=1),
    ]
    service = BoardService(
        FakeBoardRepo(rows),
        FakeSettings({"ops.late_minutes": 45, "ops.stuck_minutes": 20}),
        FixedClock(NOW),
    )
    board = await service.board("s")
    assert [c.status for c in board.columns] == list(BOARD_STATUSES)
    assert "delivered" not in BOARD_STATUSES
    assert "cancelled" not in BOARD_STATUSES
    confirmed = board.columns[0]
    assert (confirmed.count, [c.row.number for c in confirmed.cards]) == (2, [3, 2])
    assert [c.count for c in board.columns] == [2, 0, 0, 1, 1, 0]
    assert (board.version, board.generated_at) == ("v1", NOW)
    assert (board.summary.delivered_today, board.summary.cancelled_today) == (2, 1)


async def test_board_reads_thresholds_from_settings():
    service = BoardService(
        FakeBoardRepo([row(1, "confirmed", age=11, in_status=6)]),
        FakeSettings({"ops.late_minutes": 10, "ops.stuck_minutes": 5}),
        FixedClock(NOW),
    )
    board = await service.board("s")
    assert board.columns[0].cards[0].flags == ["late", "stuck"]
    assert (board.thresholds.late_minutes, board.thresholds.stuck_minutes) == (10, 5)


def test_tashkent_day_bounds_start_at_local_midnight():
    low, high = tashkent_day_bounds(datetime(2026, 3, 1).date())
    assert low.astimezone(UTC) == datetime(2026, 2, 28, 19, 0, tzinfo=UTC)
    assert high - low == timedelta(days=1)
