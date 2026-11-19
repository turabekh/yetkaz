PAID = "paid"
UNPAID = "unpaid"


def amount_due(total: int, paid: int) -> int:
    return max(0, total - paid)


def overpaid(total: int, paid: int) -> int:
    return max(0, paid - total)


def payment_status_for(total: int, paid: int) -> str:
    return PAID if paid > 0 and amount_due(total, paid) == 0 else UNPAID
