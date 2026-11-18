from datetime import timedelta

import jwt
import pytest

from app.core.accounts.entities import Role, User
from app.core.accounts.errors import (
    InvalidCredentials,
    PasswordTooShort,
    RefreshTokenReplayed,
    SessionExpired,
    StoreNotConfigured,
    TooManyAttempts,
)
from app.core.accounts.fakes import (
    FakeAccessTokens,
    InMemoryRefreshTokenRepo,
    InMemoryStoreRepo,
    InMemoryUserRepo,
    PlainHasher,
)
from app.core.accounts.service import AuthService, hash_refresh_token
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.settings.fakes import FakeEnvironment, InMemoryConfigRepo
from app.core.settings.service import SettingsService
from app.infra.auth.passwords import Argon2Hasher
from app.infra.auth.throttle import InMemoryLoginThrottle
from app.infra.auth.tokens import JwtAccessTokens
from app.infra.db.engine import unit_of_work_factory
from app.main import resolve_secret_key
from app.settings import AppSettings

PASSWORD = "ali-strong-pass-1"


def make_service() -> AuthService:
    clock = FixedClock()
    audit = AuditService(InMemoryAuditRepo(), clock)
    return AuthService(
        stores=InMemoryStoreRepo(),
        users=InMemoryUserRepo(),
        refresh_tokens=InMemoryRefreshTokenRepo(),
        hasher=PlainHasher(),
        access_tokens=FakeAccessTokens(),
        clock=clock,
        throttle=InMemoryLoginThrottle(),
        audit=audit,
        settings=SettingsService(InMemoryConfigRepo(), FakeEnvironment(), clock, audit),
    )


@pytest.fixture
async def auth() -> AuthService:
    service = make_service()
    await service.ensure_store_and_owner("Ali", PASSWORD)
    return service


async def test_login_with_right_password_opens_a_session_with_owner_role(auth):
    session = await auth.login("ali", PASSWORD)
    assert session.user.username == "ali"
    assert session.roles == frozenset({Role.OWNER})
    assert session.access_expires_at - auth.clock.now() == timedelta(minutes=15)
    assert session.refresh_expires_at - auth.clock.now() == timedelta(days=30)


async def test_login_stores_only_the_hash_of_the_refresh_token(auth):
    session = await auth.login("ali", PASSWORD)
    stored = list(auth.refresh_tokens.rows.values())
    assert [t.token_hash for t in stored] == [hash_refresh_token(session.refresh_token)]


@pytest.mark.parametrize(
    ("username", "password"), [("ali", "wrong-password-x"), ("zara", PASSWORD)]
)
async def test_login_with_wrong_password_or_unknown_user_is_invalid_credentials(
    auth, username, password
):
    with pytest.raises(InvalidCredentials):
        await auth.login(username, password)


async def test_login_of_inactive_user_is_invalid_credentials(auth):
    user = next(iter(auth.users.rows.values()))
    user.active = False
    with pytest.raises(InvalidCredentials):
        await auth.login("ali", PASSWORD)


async def test_login_before_store_exists_is_store_not_configured():
    with pytest.raises(StoreNotConfigured):
        await make_service().login("ali", PASSWORD)


async def test_refresh_rotates_the_token_and_rejects_the_old_one(auth):
    first = await auth.login("ali", PASSWORD)
    second = await auth.refresh(first.refresh_token)
    assert second.refresh_token != first.refresh_token
    assert (await auth.refresh(second.refresh_token)).user.username == "ali"
    with pytest.raises(SessionExpired):
        await auth.refresh(first.refresh_token)


@pytest.mark.parametrize("token", [None, "", "not-a-real-token"])
async def test_refresh_without_a_known_token_is_session_expired(auth, token):
    with pytest.raises(SessionExpired):
        await auth.refresh(token)


async def test_refresh_after_thirty_days_is_session_expired(auth):
    session = await auth.login("ali", PASSWORD)
    auth.clock.advance(timedelta(days=30))
    with pytest.raises(SessionExpired):
        await auth.refresh(session.refresh_token)


async def test_logout_revokes_the_refresh_token(auth):
    session = await auth.login("ali", PASSWORD)
    await auth.logout(session.refresh_token)
    with pytest.raises(SessionExpired):
        await auth.refresh(session.refresh_token)


async def test_logout_without_a_token_does_nothing(auth):
    await auth.logout(None)
    await auth.logout("unknown")


async def test_seed_is_idempotent_and_keeps_one_owner(auth):
    again = await auth.ensure_store_and_owner("ali", "another-long-pass")
    assert len(auth.users.rows) == 1
    assert len(auth.stores.rows) == 1
    assert again.roles == (Role.OWNER,)
    assert (await auth.login("ali", PASSWORD)).user.id == again.id


async def test_seed_refuses_a_password_shorter_than_twelve_characters():
    service = make_service()
    with pytest.raises(PasswordTooShort) as caught:
        await service.ensure_store_and_owner("ali", "short-pass1")
    assert caught.value.code == "auth.password_too_short"
    assert caught.value.fields == {"password": "too_short"}
    assert service.users.rows == {}


async def test_argon2_hasher_uses_argon2id_and_verifies():
    hasher = Argon2Hasher()
    hashed = await hasher.hash(PASSWORD)
    assert hashed.startswith("$argon2id$")
    assert await hasher.verify(hashed, PASSWORD)
    assert not await hasher.verify(hashed, "wrong-password-x")
    assert not await hasher.verify("not-a-hash", PASSWORD)


def sam() -> User:
    return User(new_id(), new_id(), "sam", "x", (Role.PICKER, Role.COURIER))


def test_jwt_access_token_round_trips_user_store_and_roles():
    clock = FixedClock()
    tokens = JwtAccessTokens("test-secret-key-for-f007-access-tokens")
    user = sam()
    claims = tokens.decode(tokens.issue(user, clock.now() + timedelta(minutes=15)), clock.now())
    assert (claims.user_id, claims.store_id) == (user.id, user.store_id)
    assert claims.roles == frozenset({Role.PICKER, Role.COURIER})


def test_jwt_access_token_is_rejected_when_expired_or_signed_with_another_key():
    clock = FixedClock()
    tokens = JwtAccessTokens("test-secret-key-for-f007-access-tokens")
    token = tokens.issue(sam(), clock.now() + timedelta(minutes=15))
    clock.advance(timedelta(minutes=15))
    with pytest.raises(SessionExpired):
        tokens.decode(token, clock.now())
    with pytest.raises(SessionExpired):
        JwtAccessTokens("other-secret-key-for-f007-access-tokens").decode(token, FixedClock().now())


async def test_second_use_of_the_same_refresh_token_in_a_race_fails_and_opens_one_session(auth):
    first = await auth.login("ali", PASSWORD)
    stale = await auth.refresh_tokens.get_by_hash(hash_refresh_token(first.refresh_token))
    winner = await auth.refresh(first.refresh_token)

    async def stale_read(token_hash):
        return stale

    auth.refresh_tokens.get_by_hash = stale_read
    with pytest.raises(SessionExpired):
        await auth.refresh(first.refresh_token)
    live = [t for t in auth.refresh_tokens.rows.values() if t.revoked_at is None]
    assert [t.token_hash for t in live] == [hash_refresh_token(winner.refresh_token)]


async def test_replaying_a_rotated_refresh_token_revokes_the_newer_one(auth):
    first = await auth.login("ali", PASSWORD)
    second = await auth.refresh(first.refresh_token)
    with pytest.raises(RefreshTokenReplayed) as caught:
        await auth.refresh(first.refresh_token)
    assert caught.value.code == "auth.session_expired"
    assert caught.value.keep_changes
    with pytest.raises(SessionExpired):
        await auth.refresh(second.refresh_token)
    assert all(t.revoked_at is not None for t in auth.refresh_tokens.rows.values())


async def fail_login(auth, username="ali", ip="10.0.0.1"):
    with pytest.raises(InvalidCredentials):
        await auth.login(username, "wrong-password-x", ip)


async def test_five_failed_logins_for_a_username_block_it_with_too_many_attempts(auth):
    for _ in range(5):
        await fail_login(auth)
    with pytest.raises(TooManyAttempts) as caught:
        await auth.login("ali", PASSWORD, "10.0.0.2")
    assert caught.value.code == "auth.too_many_attempts"
    assert caught.value.status == 429
    assert caught.value.fields is None


async def test_username_block_ends_when_the_fifteen_minute_window_passes(auth):
    for _ in range(5):
        await fail_login(auth)
    auth.clock.advance(timedelta(minutes=15))
    assert (await auth.login("ali", PASSWORD)).user.username == "ali"


async def test_successful_login_resets_the_username_failure_counter(auth):
    for _ in range(4):
        await fail_login(auth)
    await auth.login("ALI", PASSWORD)
    for _ in range(4):
        await fail_login(auth)
    assert (await auth.login("ali", PASSWORD)).user.username == "ali"


async def test_twenty_failed_logins_from_one_ip_block_that_ip_for_every_username(auth):
    for index in range(20):
        await fail_login(auth, f"sam-{index}", "10.0.0.9")
    with pytest.raises(TooManyAttempts):
        await auth.login("ali", PASSWORD, "10.0.0.9")
    assert (await auth.login("ali", PASSWORD, "10.0.0.10")).user.username == "ali"


SECRET = "test-secret-key-for-f007-access-tokens"


def forged(claims: dict, key: str | None = SECRET, algorithm: str = "HS256") -> str:
    base = {
        "sub": new_id(),
        "store": new_id(),
        "roles": ["owner"],
        "typ": "access",
        "exp": int((FixedClock().now() + timedelta(minutes=15)).timestamp()),
    }
    base.update(claims)
    return jwt.encode({k: v for k, v in base.items() if v is not None}, key, algorithm=algorithm)


@pytest.mark.parametrize(
    ("case", "token"),
    [
        ("typ missing", forged({"typ": None})),
        ("typ refresh", forged({"typ": "refresh"})),
        ("alg none", forged({}, key=None, algorithm="none")),
        ("sub missing", forged({"sub": None})),
        ("store missing", forged({"store": None})),
        ("roles missing", forged({"roles": None})),
        ("unknown role", forged({"roles": ["owner", "superuser"]})),
        ("roles not a list", forged({"roles": "owner"})),
    ],
)
def test_jwt_access_token_with_bad_claims_or_algorithm_is_rejected(case, token):
    with pytest.raises(SessionExpired):
        JwtAccessTokens(SECRET).decode(token, FixedClock().now())


def test_forged_helper_builds_a_token_the_decoder_accepts():
    claims = JwtAccessTokens(SECRET).decode(forged({}), FixedClock().now())
    assert claims.roles == frozenset({Role.OWNER})


@pytest.mark.parametrize(
    ("app_env", "key"),
    [
        ("production", ""),
        ("production", "change-me-to-a-long-random-string"),
        ("production", "x" * 31),
        ("staging", "short"),
    ],
)
def test_secret_key_outside_dev_and_test_must_be_set_long_and_not_the_placeholder(app_env, key):
    with pytest.raises(RuntimeError):
        resolve_secret_key(AppSettings(app_env=app_env, secret_key=key), None)


def test_secret_key_of_32_bytes_is_accepted_in_production():
    key = "k" * 32
    assert resolve_secret_key(AppSettings(app_env="production", secret_key=key), None) == key


@pytest.mark.parametrize("app_env", ["dev", "test"])
def test_secret_key_in_dev_and_test_falls_back_to_a_random_key(app_env):
    assert len(resolve_secret_key(AppSettings(app_env=app_env, secret_key=""), None)) >= 32


class RecordingSession:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self) -> None:
        self.calls.append("commit")

    async def rollback(self) -> None:
        self.calls.append("rollback")


@pytest.mark.parametrize(
    ("error", "expected"),
    [(RefreshTokenReplayed(), ["commit"]), (SessionExpired(), ["rollback"])],
)
async def test_unit_of_work_commits_only_for_errors_that_keep_changes(error, expected):
    session = RecordingSession()
    unit_of_work = unit_of_work_factory(lambda: session)
    with pytest.raises(type(error)):
        async with unit_of_work():
            raise error
    assert session.calls == expected
