from app.core.orders.board import card_for
from tests.unit.test_f220_board import NOW, row


def test_click_unpaid_flag_marks_click_orders_with_amount_due_and_not_cancelled():
    cases = [
        ("click", "confirmed", 0, True),
        ("click", "out_for_delivery", 4000, True),
        ("click", "confirmed", 10000, False),
        ("click", "cancelled", 0, False),
        ("transfer", "confirmed", 0, False),
        ("cash", "confirmed", 0, False),
    ]
    for method, status, paid, flagged in cases:
        card = card_for(row(method=method, status=status, paid=paid), NOW, 45, 20)
        assert ("click_unpaid" in card.flags) is flagged, (method, status, paid)
    assert "transfer_unpaid" not in card_for(row(method="click"), NOW, 45, 20).flags
