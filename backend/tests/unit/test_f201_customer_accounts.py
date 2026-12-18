from datetime import timedelta

import pytest

from app.core.accounts.entities import ROLE_ORDER, STAFF_ROLES, AccessClaims, Role
from app.core.accounts.errors import (
    InvalidCredentials,
    PasswordWeak,
    PhoneInvalid,
    PhoneTaken,
    StaffNotFound,
    TooManyAttempts,
)
from app.core.accounts.fakes import FakeImpersonationTokens, PlainHasher
from app.core.accounts.impersonation import ImpersonationService
from app.core.accounts.phone import mask_phone, normalise_phone
from app.core.accounts.service import AuthService
from app.core.accounts.staff import StaffService
from app.core.errors import ValidationFailed
from tests.unit.test_f007_auth_service import PASSWORD, make_service

CUSTOMER_PASSWORD = "sam-pass1"

PHONE_CASES = [
    ("+998 90 123 45 67", "+998901234567"),
    ("998901234567", "+998901234567"),
    ("90 123-45-67", "+998901234567"),
    ("(90) 123 45 67", "+998901234567"),
    ("+998-33-555-00-11", "+998335550011"),
    (" 901234567 ", "+998901234567"),
    ("0901234567", "+998901234567"),
    ("00998 90 123 45 67", "+998901234567"),
]
BAD_PHONES = [
    "",
    "12345",
    "+7 901 234 56 78",
    "00901234567",
    "0012345678",
    "+99890123456",
    "9012345678x",
    "٩٠١٢٣٤٥٦٧",
]


@pytest.fixture
async def auth() -> AuthService:
    service = make_service()
    await service.ensure_store_and_owner("Ali", PASSWORD)
    return service


@pytest.mark.parametrize(("raw", "canonical"), PHONE_CASES)
def test_phone_normalisation_accepts_common_uzbek_forms(raw, canonical):
    assert normalise_phone(raw) == canonical


@pytest.mark.parametrize("raw", BAD_PHONES)
def test_phone_normalisation_rejects_non_uzbek_or_malformed_numbers(raw):
    with pytest.raises(PhoneInvalid):
        normalise_phone(raw)


def test_masked_phone_hides_the_middle_digits():
    assert mask_phone("+998901234567") == "+99890*****67"


def test_staff_roles_are_the_six_staff_roles_and_exclude_customer():
    assert Role.CUSTOMER not in STAFF_ROLES
    assert len(STAFF_ROLES) == 6
    assert Role.CUSTOMER not in ROLE_ORDER


async def test_register_creates_a_customer_and_opens_a_session_without_a_code(auth):
    session = await auth.register_customer("90 123 45 67", CUSTOMER_PASSWORD, " Sam  Lee ", "ru")
    user = session.user
    assert user.roles == (Role.CUSTOMER,)
    assert user.phone == "+998901234567"
    assert user.full_name == "Sam Lee"
    assert user.locale == "ru"
    assert user.username is None
    assert session.access_token
    assert session.refresh_token
    entry = auth.audit.repo.rows[-1]
    assert entry.action == "account.register"
    assert entry.after["phone"] == "+99890*****67"
    assert "password" not in str(entry.after)


async def test_register_with_a_taken_phone_is_phone_taken(auth):
    await auth.register_customer("+998901234567", CUSTOMER_PASSWORD, "Sam")
    with pytest.raises(PhoneTaken):
        await auth.register_customer("90 123 45 67", CUSTOMER_PASSWORD, "Zara")


@pytest.mark.parametrize("password", ["five5", "x" * 129])
async def test_register_with_a_password_outside_6_to_128_is_password_weak(auth, password):
    with pytest.raises(PasswordWeak):
        await auth.register_customer("901234567", password, "Sam")


async def test_register_accepts_a_six_character_password(auth):
    session = await auth.register_customer("901234567", "sam123", "Sam")
    assert session.user.phone == "+998901234567"


@pytest.mark.parametrize(
    ("name", "locale"), [("", "uz"), ("   ", "uz"), ("x" * 101, "uz"), ("Sam", "en")]
)
async def test_register_with_bad_name_or_locale_is_rejected(auth, name, locale):
    with pytest.raises(ValidationFailed):
        await auth.register_customer("901234567", CUSTOMER_PASSWORD, name, locale)


async def test_customer_signs_in_with_phone_and_password_in_any_form(auth):
    await auth.register_customer("901234567", CUSTOMER_PASSWORD, "Sam")
    session = await auth.login_customer("+998 90 123 45 67", CUSTOMER_PASSWORD, "10.0.0.1")
    assert session.roles == frozenset({Role.CUSTOMER})


@pytest.mark.parametrize("phone", ["901234567", "907654321", "not-a-phone"])
async def test_customer_login_wrong_password_unknown_or_bad_phone_is_invalid_credentials(
    auth, phone
):
    await auth.register_customer("901234567", CUSTOMER_PASSWORD, "Sam")
    with pytest.raises(InvalidCredentials):
        await auth.login_customer(phone, "wrong-password", "10.0.0.1")


async def test_five_failed_customer_logins_block_that_phone(auth):
    await auth.register_customer("901234567", CUSTOMER_PASSWORD, "Sam")
    for _ in range(5):
        with pytest.raises(InvalidCredentials):
            await auth.login_customer("901234567", "wrong-password", None)
    with pytest.raises(TooManyAttempts):
        await auth.login_customer("+998901234567", CUSTOMER_PASSWORD, None)


async def test_staff_login_refuses_customer_and_customer_login_refuses_staff(auth):
    await auth.register_customer("901234567", CUSTOMER_PASSWORD, "Sam")
    owner = await auth.users.get_by_username((await auth.stores.get_by_slug("main")).id, "ali")
    owner.phone = "+998907654321"
    with pytest.raises(InvalidCredentials):
        await auth.login_customer("907654321", PASSWORD, None)
    customer = await auth.users.get_by_phone(owner.store_id, "+998901234567")
    customer.username = "sam"
    with pytest.raises(InvalidCredentials):
        await auth.login("sam", CUSTOMER_PASSWORD, None)


async def test_profile_update_changes_name_and_locale_and_is_audited(auth):
    session = await auth.register_customer("901234567", CUSTOMER_PASSWORD, "Sam")
    user = await auth.update_profile(session.user.id, full_name="Sam Lee", locale="ru")
    assert (user.full_name, user.locale) == ("Sam Lee", "ru")
    assert auth.audit.repo.rows[-1].action == "account.profile"


async def test_staff_may_set_locale_but_not_a_customer_name(auth):
    owner = await auth.users.get_by_username((await auth.stores.get_by_slug("main")).id, "ali")
    assert (await auth.update_profile(owner.id, locale="ru")).locale == "ru"
    with pytest.raises(ValidationFailed):
        await auth.update_profile(owner.id, full_name="Ali")


def staff_service(auth: AuthService) -> StaffService:
    return StaffService(auth.users, auth.refresh_tokens, auth.hasher, auth.audit, auth.clock)


async def test_staff_management_lists_and_manages_only_staff(auth):
    session = await auth.register_customer("901234567", CUSTOMER_PASSWORD, "Sam")
    owner = await auth.users.get_by_username(session.user.store_id, "ali")
    staff = staff_service(auth)
    listed = await staff.list(owner.store_id, owner.id)
    assert [u.id for u in listed] == [owner.id]
    with pytest.raises(StaffNotFound):
        await staff.deactivate(owner.store_id, owner.id, session.user.id)
    with pytest.raises(ValidationFailed):
        await staff.create(owner.store_id, owner.id, "zara", PASSWORD, [Role.CUSTOMER])


class CountingHasher(PlainHasher):
    def __init__(self) -> None:
        self.hashes = 0

    async def hash(self, password: str) -> str:
        self.hashes += 1
        return await super().hash(password)


async def test_register_is_refused_with_too_many_attempts_after_the_per_ip_limit(auth):
    for n in range(10):
        await auth.register_customer(f"90123{n:04d}", CUSTOMER_PASSWORD, "Sam", ip="1.2.3.4")
    with pytest.raises(TooManyAttempts):
        await auth.register_customer("901239999", CUSTOMER_PASSWORD, "Sam", ip="1.2.3.4")
    await auth.register_customer("901239999", CUSTOMER_PASSWORD, "Sam", ip="5.6.7.8")


async def test_failed_register_attempts_count_towards_the_limit_and_no_hash_runs_when_blocked(
    auth,
):
    hasher = CountingHasher()
    auth.hasher = hasher
    for _ in range(10):
        with pytest.raises(PasswordWeak):
            await auth.register_customer("901234567", "short", "Sam", ip="1.2.3.4")
    with pytest.raises(TooManyAttempts):
        await auth.register_customer("901234567", CUSTOMER_PASSWORD, "Sam", ip="1.2.3.4")
    assert hasher.hashes == 0


async def test_register_attempts_reopen_after_the_register_window(auth):
    for n in range(10):
        with pytest.raises(PasswordWeak):
            await auth.register_customer(f"90123{n:04d}", "short", "Sam", ip="1.2.3.4")
    auth.clock.advance(timedelta(minutes=61))
    await auth.register_customer("901234567", CUSTOMER_PASSWORD, "Sam", ip="1.2.3.4")


async def test_customer_login_failures_do_not_lock_staff_login_from_the_same_ip(auth):
    for n in range(20):
        with pytest.raises(InvalidCredentials):
            await auth.login_customer(f"90123{n:04d}", "wrong-one", "1.2.3.4")
    session = await auth.login("ali", PASSWORD, "1.2.3.4")
    assert session.user.username == "ali"


async def test_malformed_phone_login_checks_block_before_recording_or_hashing(auth):
    for _ in range(5):
        with pytest.raises(InvalidCredentials):
            await auth.login_customer("12345", "wrong-one", "1.2.3.4")
    hasher = CountingHasher()
    auth.hasher = hasher
    failures = len(auth.throttle.by_ip["customer-ip:1.2.3.4"])
    with pytest.raises(TooManyAttempts):
        await auth.login_customer("12345", "wrong-one", "1.2.3.4")
    assert hasher.hashes == 0
    assert len(auth.throttle.by_ip["customer-ip:1.2.3.4"]) == failures


async def test_viewing_as_a_customer_records_the_masked_phone_in_the_audit(auth):
    session = await auth.register_customer("901234567", CUSTOMER_PASSWORD, "Sam")
    owner = await auth.users.get_by_username(session.user.store_id, "ali")
    impersonation = ImpersonationService(
        auth.users, FakeImpersonationTokens(), auth.audit, auth.settings, auth.clock
    )
    claims = AccessClaims(
        owner.id, owner.store_id, frozenset(owner.roles), auth.clock.now() + timedelta(minutes=5)
    )
    grant = await impersonation.start(claims, session.user.id, None)
    await impersonation.stop(claims, grant.token)
    start, stop = auth.audit.repo.rows[-2:]
    assert (start.action, start.after["phone"]) == ("impersonation.start", "+99890*****67")
    assert (stop.action, stop.after) == ("impersonation.stop", {"phone": "+99890*****67"})


async def test_staff_login_with_a_throttle_prefixed_username_records_nothing(auth):
    for name in ("register:1.2.3.4", "phone:+998901234567"):
        with pytest.raises(InvalidCredentials):
            await auth.login(name, PASSWORD, "1.2.3.4")
    assert dict(auth.throttle.by_username) == {}
