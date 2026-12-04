from app.core.orders.board import card_for
from tests.unit.test_f220_board import NOW, row


def test_payme_unpaid_flag_marks_payme_orders_with_amount_due_and_not_cancelled():
    cases = [
        ("payme", "confirmed", 0, True),
        ("payme", "out_for_delivery", 4000, True),
        ("payme", "confirmed", 10000, False),
        ("payme", "cancelled", 0, False),
        ("click", "confirmed", 0, False),
        ("cash", "confirmed", 0, False),
    ]
    for method, status, paid, flagged in cases:
        card = card_for(row(method=method, status=status, paid=paid), NOW, 45, 20)
        assert ("payme_unpaid" in card.flags) is flagged, (method, status, paid)
    assert "click_unpaid" not in card_for(row(method="payme"), NOW, 45, 20).flags
