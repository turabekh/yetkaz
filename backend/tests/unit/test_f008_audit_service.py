from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.core.accounts.entities import Role
from app.core.accounts.errors import InvalidCredentials
from app.core.audit.entities import AuditContext, AuditCursor, AuditFilters
from app.core.audit.errors import InvalidCursor, InvalidDateRange
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService, decode_cursor, encode_cursor
from app.core.audit.snapshot import snapshot
from app.core.clock import FixedClock
from tests.unit.test_f007_auth_service import PASSWORD, make_service


def make_audit(context: AuditContext | None = None) -> tuple[AuditService, InMemoryAuditRepo]:
    repo = InMemoryAuditRepo()
    return AuditService(repo, FixedClock(), context or AuditContext()), repo


async def test_record_stores_actor_impersonator_ip_action_entity_before_and_after():
    audit, repo = make_audit(AuditContext("s1", "u1", "u2", "10.0.0.1"))
    await audit.record("product.price_changed", "product", "p1", {"price": 100}, {"price": 120})
    (entry,) = repo.rows
    assert (entry.store_id, entry.actor_id, entry.impersonator_id, entry.ip) == (
        "s1",
        "u1",
        "u2",
        "10.0.0.1",
    )
    assert (entry.action, entry.entity, entry.entity_id) == (
        "product.price_changed",
        "product",
        "p1",
    )
    assert entry.before == {"price": 100}
    assert entry.after == {"price": 120}
    assert entry.created_at == FixedClock().now()


async def test_record_without_a_store_is_refused():
    audit, _ = make_audit()
    with pytest.raises(ValueError, match="store_id"):
        await audit.record("x.y", "thing", None)


def test_snapshot_is_json_safe_and_drops_secrets():
    value = {
        "qty": Decimal("1.250"),
        "role": Role.OWNER,
        "at": FixedClock().now(),
        "tags": {"b", "a"},
        "password_hash": "secret",
    }
    assert snapshot(value) == {
        "qty": "1.250",
        "role": "owner",
        "at": "2026-01-01T09:00:00+00:00",
        "tags": ["a", "b"],
    }
    assert snapshot(None) is None


async def test_entries_page_newest_first_with_a_cursor_that_continues_without_gaps():
    audit, _ = make_audit(AuditContext("s1", "u1"))
    clock = audit.clock
    for n in range(5):
        await audit.record(f"a.{n}", "thing", str(n))
        clock.advance(timedelta(minutes=1))
    first = await audit.entries("s1", AuditFilters(), limit=2)
    assert [e.entity_id for e in first.items] == ["4", "3"]
    second = await audit.entries("s1", AuditFilters(), limit=2, cursor=first.next_cursor)
    third = await audit.entries("s1", AuditFilters(), limit=2, cursor=second.next_cursor)
    assert [e.entity_id for e in second.items + third.items] == ["2", "1", "0"]
    assert third.next_cursor is None


@pytest.mark.parametrize("cursor", ["%%%", "bm90LWpzb24", "WyJ4IiwgImEiXQ"])
async def test_a_malformed_cursor_is_audit_invalid_cursor(cursor):
    audit, _ = make_audit()
    with pytest.raises(InvalidCursor):
        await audit.entries("s1", AuditFilters(), cursor=cursor)


async def test_date_filter_is_an_inclusive_store_day_range_and_rejects_reversed_ranges():
    audit, _ = make_audit(AuditContext("s1"))
    await audit.record("a.before", "thing", None)
    audit.clock.advance(timedelta(days=1))
    await audit.record("a.day", "thing", None)
    audit.clock.advance(timedelta(days=1))
    await audit.record("a.after", "thing", None)
    day = date(2026, 1, 2)
    page = await audit.entries("s1", AuditFilters(date_from=day, date_to=day))
    assert [e.action for e in page.items] == ["a.day"]
    with pytest.raises(InvalidDateRange):
        await audit.entries("s1", AuditFilters(date_from=day, date_to=date(2026, 1, 1)))


async def test_login_success_failure_and_logout_are_recorded_by_the_auth_service():
    auth = make_service()
    owner = await auth.ensure_store_and_owner("Ali", PASSWORD)
    with pytest.raises(InvalidCredentials):
        await auth.login("ali", "wrong-password", "10.0.0.9")
    with pytest.raises(InvalidCredentials):
        await auth.login("sam", "whatever")
    session = await auth.login("ali", PASSWORD)
    await auth.logout(session.refresh_token)
    await auth.logout(session.refresh_token)
    rows = auth.audit.repo.rows
    assert [(r.action, r.actor_id) for r in rows] == [
        ("auth.login_failed", owner.id),
        ("auth.login_failed", None),
        ("auth.login", owner.id),
        ("auth.logout", owner.id),
    ]
    assert rows[0].after == {"username": "ali", "reason": "wrong_password"}
    assert rows[1].after == {"username": "sam", "reason": "unknown_user"}
    assert all(r.store_id == owner.store_id for r in rows)
    assert "password_hash" not in str([r.after for r in rows])


def test_invalid_credentials_keeps_changes_so_the_failed_login_row_commits():
    assert InvalidCredentials.keep_changes is True


async def test_date_filter_uses_tashkent_calendar_days_not_utc():
    clock = FixedClock(datetime(2026, 3, 9, 21, 0, tzinfo=UTC))
    repo = InMemoryAuditRepo()
    audit = AuditService(repo, clock, AuditContext("s1"))
    await audit.record("a.late", "thing", None)
    day_n = date(2026, 3, 10)
    day_before = date(2026, 3, 9)
    found = await audit.entries("s1", AuditFilters(date_from=day_n, date_to=day_n))
    missed = await audit.entries("s1", AuditFilters(date_from=day_before, date_to=day_before))
    assert [e.action for e in found.items] == ["a.late"]
    assert missed.items == []


async def test_failed_login_for_an_unknown_user_has_no_actor_even_with_a_signed_in_context():
    auth = make_service()
    await auth.ensure_store_and_owner("Ali", PASSWORD)
    auth.audit = AuditService(InMemoryAuditRepo(), auth.clock, AuditContext("s1", "cookie-owner"))
    with pytest.raises(InvalidCredentials):
        await auth.login("sam", "whatever")
    (row,) = auth.audit.repo.rows
    assert (row.action, row.actor_id) == ("auth.login_failed", None)


async def test_record_without_an_explicit_actor_falls_back_to_the_context_actor():
    audit, repo = make_audit(AuditContext("s1", "u1"))
    await audit.record("a.b", "thing", None)
    await audit.record("a.c", "thing", None, actor_id=None)
    assert [r.actor_id for r in repo.rows] == ["u1", None]


def test_a_cursor_with_a_non_uuid_id_is_audit_invalid_cursor():
    bad = encode_cursor(AuditCursor(FixedClock().now(), "not-a-uuid"))
    with pytest.raises(InvalidCursor):
        decode_cursor(bad)


async def test_entries_sharing_one_instant_page_without_gaps_or_duplicates():
    audit, _ = make_audit(AuditContext("s1", "u1"))
    written = [(await audit.record(f"a.{n}", "thing", str(n))).id for n in range(5)]
    seen: list[str] = []
    cursor = None
    while True:
        page = await audit.entries("s1", AuditFilters(), limit=2, cursor=cursor)
        seen += [e.id for e in page.items]
        cursor = page.next_cursor
        if cursor is None:
            break
    assert seen == sorted(written, reverse=True)


@pytest.mark.parametrize(
    ("key", "kept"),
    [
        ("bot_token", False),
        ("secret_key", False),
        ("api_key", False),
        ("PAYME_KEY", False),
        ("password_hash", False),
        ("Client_Secret", False),
        ("key", True),
        ("keyboard", True),
        ("monkey", True),
        ("price", True),
    ],
)
def test_snapshot_strips_secret_looking_keys_by_pattern(key, kept):
    assert (key in (snapshot({key: "v"}) or {})) is kept
