import hashlib
import hmac
import json
from dataclasses import replace
from datetime import timedelta
from urllib.parse import quote, urlencode

import pytest

from app.core.accounts.entities import Role, User
from app.core.accounts.errors import (
    TelegramInitDataInvalid,
    TelegramLinkExpired,
    TelegramLinkInvalid,
    TelegramNotConfigured,
    TooManyAttempts,
)
from app.core.accounts.fakes import InMemoryTelegramLinkCodeRepo
from app.core.accounts.telegram_auth import sign_init_data, verify_init_data
from app.core.accounts.telegram_link import TelegramLinkService, normalise_link_code
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.settings.fakes import FakeEnvironment, InMemoryConfigRepo
from app.core.settings.service import SettingsService
from app.core.telegram.entities import TelegramChat
from app.core.telegram.fakes import InMemoryTelegramChatRepo
from app.infra.auth.throttle import InMemoryLoginThrottle
from tests.unit.test_f007_auth_service import PASSWORD, make_service

TOKEN = "123456:TEST-fake-token-for-f203"
NOW = FixedClock().now()
MAX_AGE = timedelta(days=1)


def init_data(token: str = TOKEN, **overrides) -> str:
    fields = {
        "auth_date": str(int(NOW.timestamp())),
        "query_id": "AAH",
        "user": json.dumps({"id": 4242, "first_name": "Sam", "language_code": "ru"}),
    }
    fields.update(overrides)
    return urlencode({**fields, "hash": sign_init_data(fields, token)})


def test_valid_init_data_returns_the_telegram_identity():
    identity = verify_init_data(init_data(), TOKEN, NOW, MAX_AGE)
    assert (identity.telegram_id, identity.first_name, identity.language_code) == (
        4242,
        "Sam",
        "ru",
    )


FIXED_SIGNATURE = "c2lnbmF0dXJlLWZyb20tdGVsZWdyYW0tZWQyNTUxOQ"
FIXED_USER = '{"id":4242,"first_name":"Ғулом Ўзбек","language_code":"uz"}'


def independently_signed_init_data() -> str:
    auth_date = str(int(NOW.timestamp()))
    check = "\n".join(
        [
            f"auth_date={auth_date}",
            "query_id=AAHfixed",
            f"signature={FIXED_SIGNATURE}",
            f"user={FIXED_USER}",
        ]
    )
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return (
        f"query_id=AAHfixed&user={quote(FIXED_USER, safe='')}&auth_date={auth_date}"
        f"&signature={FIXED_SIGNATURE}&hash={digest}"
    )


def test_independently_signed_init_data_with_signature_and_non_ascii_name_is_accepted():
    raw = independently_signed_init_data()
    assert "%D2%92" in raw
    identity = verify_init_data(raw, TOKEN, NOW, MAX_AGE)
    assert (identity.telegram_id, identity.first_name) == (4242, "Ғулом Ўзбек")


def test_removing_or_altering_the_signature_field_breaks_the_hash():
    raw = independently_signed_init_data()
    removed = raw.replace(f"&signature={FIXED_SIGNATURE}", "")
    altered = raw.replace(f"signature={FIXED_SIGNATURE}", f"signature={FIXED_SIGNATURE}x")
    for bad in (removed, altered):
        with pytest.raises(TelegramInitDataInvalid):
            verify_init_data(bad, TOKEN, NOW, MAX_AGE)


TAMPERED = [
    init_data().replace("Sam", "Ali"),
    init_data(token="999:other-token"),
    init_data().split("&hash=")[0],
    init_data() + "&hash=" + "0" * 64,
    init_data() + "&query_id=BBB",
    init_data(auth_date=str(int((NOW - timedelta(days=2)).timestamp()))),
    init_data(auth_date=str(int((NOW + timedelta(minutes=10)).timestamp()))),
    init_data(auth_date="soon"),
    init_data(user="not json"),
    init_data(user=json.dumps({"first_name": "Sam"})),
    "",
    "%%%",
]


@pytest.mark.parametrize("raw", TAMPERED)
def test_tampered_expired_or_malformed_init_data_is_refused(raw):
    with pytest.raises(TelegramInitDataInvalid):
        verify_init_data(raw, TOKEN, NOW, MAX_AGE)


def test_init_data_without_a_bot_token_reports_not_configured():
    with pytest.raises(TelegramNotConfigured):
        verify_init_data(init_data(), "", NOW, MAX_AGE)


@pytest.fixture
async def auth():
    service = make_service()
    await service.ensure_store_and_owner("Ali", PASSWORD)
    return replace(service, bot_token=lambda: TOKEN, telegram_chats=InMemoryTelegramChatRepo())


async def test_telegram_signin_creates_a_customer_then_finds_the_same_one(auth):
    first = await auth.signin_telegram(init_data(), "1.1.1.1")
    second = await auth.signin_telegram(init_data(), "1.1.1.1")
    assert first.user.id == second.user.id
    assert first.user.roles == (Role.CUSTOMER,)
    assert first.user.telegram_id == 4242
    assert first.user.phone is None
    assert first.user.full_name == "Sam"
    assert first.user.locale == "ru"
    actions = [(e.action, e.after) for e in auth.audit.repo.rows]
    assert ("account.telegram_signin", {"telegram_id": 4242, "created": True}) in actions
    assert ("account.telegram_signin", {"telegram_id": 4242, "created": False}) in actions


async def test_telegram_signin_locale_prefers_the_bot_chat_then_language_code(auth):
    store = await auth.stores.get_by_slug("main")
    await auth.telegram_chats.save(TelegramChat(store.id, 4242, "uz", NOW, NOW))
    assert (await auth.signin_telegram(init_data())).user.locale == "uz"
    user = json.dumps({"id": 77, "first_name": "Zara", "language_code": "en"})
    assert (await auth.signin_telegram(init_data(user=user))).user.locale == "uz"


async def test_telegram_signin_never_signs_in_a_staff_user_with_that_telegram_id(auth):
    store = await auth.stores.get_by_slug("main")
    staff = User(new_id(), store.id, "ali2", "x", (Role.OPERATOR,), telegram_id=4242)
    await auth.users.add(staff)
    session = await auth.signin_telegram(init_data())
    assert session.user.id != staff.id
    assert session.user.roles == (Role.CUSTOMER,)


async def test_more_than_ten_valid_signins_from_one_ip_all_succeed(auth):
    for index in range(15):
        user = json.dumps({"id": 5000 + index, "first_name": "Ali"})
        session = await auth.signin_telegram(init_data(user=user), "9.9.9.9")
        assert session.user.telegram_id == 5000 + index


async def test_repeated_refused_signins_from_one_ip_get_too_many_attempts(auth):
    for _ in range(30):
        with pytest.raises(TelegramInitDataInvalid):
            await auth.signin_telegram("bad", "9.9.9.9")
    with pytest.raises(TooManyAttempts):
        await auth.signin_telegram("bad", "9.9.9.9")


async def test_valid_signin_while_ip_is_blocked_is_refused_before_verification(auth):
    for _ in range(30):
        with pytest.raises(TelegramInitDataInvalid):
            await auth.signin_telegram("bad", "9.9.9.9")
    calls = []

    def token() -> str:
        calls.append(1)
        return TOKEN

    blocked = replace(auth, bot_token=token)
    with pytest.raises(TooManyAttempts):
        await blocked.signin_telegram(init_data(), "9.9.9.9")
    assert calls == []
    assert (await blocked.signin_telegram(init_data(), "8.8.8.8")).user.telegram_id == 4242


async def test_signin_failures_do_not_share_the_sign_up_limit(auth):
    store = await auth.stores.get_by_slug("main")
    for _ in range(10):
        await auth.count_register_attempt(store.id, "9.9.9.9")
    assert (await auth.signin_telegram(init_data(), "9.9.9.9")).user.telegram_id == 4242


async def test_telegram_signin_without_token_is_not_configured(auth):
    with pytest.raises(TelegramNotConfigured):
        await replace(auth, bot_token=lambda: "").signin_telegram(init_data())


@pytest.fixture
async def links(auth):
    store = await auth.stores.get_by_slug("main")
    staff = User(new_id(), store.id, "zara", "x", (Role.PICKER,))
    await auth.users.add(staff)
    service = TelegramLinkService(
        users=auth.users,
        codes=InMemoryTelegramLinkCodeRepo(),
        chats=auth.telegram_chats,
        throttle=InMemoryLoginThrottle(),
        audit=AuditService(InMemoryAuditRepo(), auth.clock),
        clock=auth.clock,
        settings=SettingsService(
            InMemoryConfigRepo(),
            FakeEnvironment({"TELEGRAM_BOT_USERNAME": "@yetkaz_bot"}),
            auth.clock,
            AuditService(InMemoryAuditRepo(), auth.clock),
        ),
    )
    return service, staff


async def test_link_code_is_single_use_and_links_the_staff_user(links):
    service, staff = links
    issued = await service.issue_code(staff.id)
    assert len(issued.code) == 8
    assert normalise_link_code(issued.code) == issued.code
    assert issued.deep_link == f"https://t.me/yetkaz_bot?start=link_{issued.code}"
    assert issued.expires_at == NOW + timedelta(minutes=10)
    linked = await service.link_by_code(555, issued.code.lower())
    assert linked.telegram_id == 555
    assert (await service.users.get(staff.id)).telegram_id == 555
    chat = await service.chats.get(staff.store_id, 555)
    assert chat.user_id == staff.id
    assert service.audit.repo.rows[-1].action == "staff.telegram_linked"
    with pytest.raises(TelegramLinkInvalid):
        await service.link_by_code(555, issued.code)


async def test_link_code_expires_after_ten_minutes(links):
    service, staff = links
    issued = await service.issue_code(staff.id)
    with pytest.raises(TelegramLinkExpired):
        await service.link_by_code(555, issued.code, NOW + timedelta(minutes=10))


async def test_a_new_link_code_replaces_older_unused_ones(links):
    service, staff = links
    old = await service.issue_code(staff.id)
    new = await service.issue_code(staff.id)
    with pytest.raises(TelegramLinkInvalid):
        await service.link_by_code(555, old.code)
    assert (await service.link_by_code(555, new.code)).telegram_id == 555


async def test_link_attempts_are_throttled_per_telegram_id(links):
    service, staff = links
    issued = await service.issue_code(staff.id)
    for _ in range(5):
        with pytest.raises(TelegramLinkInvalid):
            await service.link_by_code(555, "WRONGCDE")
    with pytest.raises(TooManyAttempts):
        await service.link_by_code(555, issued.code)
    assert (await service.link_by_code(556, issued.code)).telegram_id == 556


async def test_linking_moves_the_telegram_id_away_from_another_staff_user(links):
    service, staff = links
    other = User(new_id(), staff.store_id, "sam", "x", (Role.COURIER,), telegram_id=555)
    await service.users.add(other)
    await service.link_by_code(555, (await service.issue_code(staff.id)).code)
    assert (await service.users.get(other.id)).telegram_id is None


async def test_unlink_clears_the_telegram_id(links):
    service, staff = links
    await service.link_by_code(555, (await service.issue_code(staff.id)).code)
    assert (await service.unlink(staff.id)).telegram_id is None
    assert (await service.users.get(staff.id)).telegram_id is None
    assert (await service.chats.get(staff.store_id, 555)).user_id is None


async def test_no_deep_link_without_bot_username(links):
    service, staff = links
    service.settings.environment.values.clear()
    assert (await service.issue_code(staff.id)).deep_link is None
