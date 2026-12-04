from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.core.delivery.dispatch import (
    NOTHING,
    Candidate,
    Decision,
    DispatchOrder,
    DispatchRules,
    Hold,
    decide,
)

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)
RULES = DispatchRules(
    enabled=True,
    own_max_active=1,
    yandex_fallback=True,
    yandex_after=timedelta(minutes=10),
    yandex_api=True,
    cod_allowed=False,
)
PAID_FRESH = DispatchOrder(packed_at=NOW, yandex_only=False, amount_due=0)
PAID_WAITED = replace(PAID_FRESH, packed_at=NOW - timedelta(minutes=10))
ALI = Candidate("ali", True, True, 0, NOW - timedelta(hours=1))
ZARA_BUSY = Candidate("zara", True, True, 1, None)
SAM_OFF = Candidate("sam", False, True, 0, None)
NO_TG = Candidate("notg", True, False, 0, None)

CASES = [
    ("free_courier_gets_own", PAID_FRESH, [ALI, ZARA_BUSY], RULES, Decision(courier_id="ali")),
    ("busy_courier_is_not_free", PAID_FRESH, [ZARA_BUSY], RULES, Decision(hold=Hold.NO_COURIER)),
    (
        "busy_courier_free_when_max_raised",
        PAID_FRESH,
        [ZARA_BUSY],
        replace(RULES, own_max_active=2),
        Decision(courier_id="zara"),
    ),
    ("off_shift_courier_never_chosen", PAID_WAITED, [SAM_OFF], RULES, Decision(yandex=True)),
    (
        "courier_without_telegram_skipped",
        PAID_FRESH,
        [NO_TG],
        RULES,
        Decision(hold=Hold.NO_COURIER),
    ),
    ("none_free_paid_waited_goes_yandex", PAID_WAITED, [], RULES, Decision(yandex=True)),
    (
        "none_free_before_wait_holds",
        replace(PAID_FRESH, packed_at=NOW - timedelta(minutes=9)),
        [],
        RULES,
        Decision(hold=Hold.NO_COURIER),
    ),
    (
        "yandex_only_zone_goes_yandex_at_once_even_with_free_courier",
        replace(PAID_FRESH, yandex_only=True),
        [ALI],
        RULES,
        Decision(yandex=True),
    ),
    (
        "manual_mode_holds_yandex_manual",
        PAID_WAITED,
        [],
        replace(RULES, yandex_api=False),
        Decision(hold=Hold.YANDEX_MANUAL),
    ),
    (
        "unpaid_without_cod_holds_prepayment",
        replace(PAID_WAITED, amount_due=50_000),
        [],
        RULES,
        Decision(hold=Hold.PREPAYMENT),
    ),
    (
        "unpaid_with_cod_goes_yandex",
        replace(PAID_WAITED, amount_due=50_000),
        [],
        replace(RULES, cod_allowed=True),
        Decision(yandex=True),
    ),
    (
        "fallback_off_holds_no_courier",
        PAID_WAITED,
        [],
        replace(RULES, yandex_fallback=False),
        Decision(hold=Hold.NO_COURIER),
    ),
    ("disabled_does_nothing", PAID_FRESH, [ALI], replace(RULES, enabled=False), NOTHING),
]


@pytest.mark.parametrize(("name", "order", "couriers", "rules", "expected"), CASES)
def test_decide_follows_dispatch_rules(
    name: str,
    order: DispatchOrder,
    couriers: list[Candidate],
    rules: DispatchRules,
    expected: Decision,
) -> None:
    assert decide(order, couriers, rules, NOW) == expected, name


def test_ties_prefer_fewest_active_then_longest_idle() -> None:
    rules = replace(RULES, own_max_active=3)
    busy = Candidate("busy", True, True, 1, None)
    recent = Candidate("recent", True, True, 0, NOW - timedelta(minutes=1))
    idle = Candidate("idle", True, True, 0, NOW - timedelta(hours=2))
    never = Candidate("never", True, True, 0, None)
    assert decide(PAID_FRESH, [busy, recent, idle], rules, NOW).courier_id == "idle"
    assert decide(PAID_FRESH, [busy, recent, idle, never], rules, NOW).courier_id == "never"
