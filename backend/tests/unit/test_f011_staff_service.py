from datetime import timedelta

import pytest

from app.core.accounts.entities import RefreshToken, Role, User
from app.core.accounts.errors import (
    ForbiddenRole,
    ForbiddenTarget,
    InvalidUsername,
    LastOwner,
    NoRoles,
    PasswordTooShort,
    SelfChange,
    SessionExpired,
    StaffNotFound,
    UsernameTaken,
)
from app.core.accounts.fakes import InMemoryRefreshTokenRepo, InMemoryUserRepo, PlainHasher
from app.core.accounts.staff import StaffService
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.ids import new_id

STORE = new_id()
PASSWORD = "sam-strong-pass-1"


class World:
    def __init__(self) -> None:
        self.clock = FixedClock()
        self.users = InMemoryUserRepo()
        self.tokens = InMemoryRefreshTokenRepo()
        self.audit_repo = InMemoryAuditRepo()
        self.service = StaffService(
            users=self.users,
            refresh_tokens=self.tokens,
            hasher=PlainHasher(),
            audit=AuditService(self.audit_repo, self.clock),
            clock=self.clock,
        )

    async def user(self, name: str, *roles: Role, active: bool = True) -> User:
        user = User(new_id(), STORE, name, f"plain:{PASSWORD}", tuple(roles), active=active)
        await self.users.add(user)
        return user

    async def token(self, user: User) -> RefreshToken:
        token = RefreshToken(
            new_id(), STORE, user.id, new_id(), self.clock.now() + timedelta(days=1)
        )
        await self.tokens.add(token)
        return token

    def actions(self) -> list[str]:
        return [entry.action for entry in self.audit_repo.rows]


@pytest.fixture
async def world() -> World:
    return World()


async def test_owner_creates_user_with_normalised_username_and_audit_row(world):
    owner = await world.user("zara", Role.OWNER)
    created = await world.service.create(
        STORE, owner.id, "  Ali.K ", PASSWORD, [Role.PICKER, Role.OPERATOR, Role.PICKER], "ru"
    )
    assert (created.username, created.roles, created.locale) == (
        "ali.k",
        (Role.OPERATOR, Role.PICKER),
        "ru",
    )
    assert created.password_hash == f"plain:{PASSWORD}"
    assert created.created_at == world.clock.now()
    entry = world.audit_repo.rows[-1]
    assert (entry.action, entry.entity, entry.entity_id) == ("staff.create", "user", created.id)
    assert entry.after == {
        "username": "ali.k",
        "roles": ["operator", "picker"],
        "active": True,
        "locale": "ru",
    }


async def test_create_rejects_taken_username_case_insensitively(world):
    owner = await world.user("zara", Role.OWNER)
    await world.user("ali", Role.PICKER)
    with pytest.raises(UsernameTaken):
        await world.service.create(STORE, owner.id, "ALI", PASSWORD, [Role.PICKER])


@pytest.mark.parametrize(
    ("username", "password", "roles", "error"),
    [
        ("ab", PASSWORD, [Role.PICKER], InvalidUsername),
        ("ali kh", PASSWORD, [Role.PICKER], InvalidUsername),
        ("ali", "short", [Role.PICKER], PasswordTooShort),
        ("ali", PASSWORD, [], NoRoles),
    ],
)
async def test_create_rejects_bad_input(world, username, password, roles, error):
    owner = await world.user("zara", Role.OWNER)
    with pytest.raises(error):
        await world.service.create(STORE, owner.id, username, password, roles)
    assert world.actions() == []


async def test_admin_cannot_grant_owner_on_create_or_role_change(world):
    admin = await world.user("sam", Role.ADMIN)
    picker = await world.user("ali", Role.PICKER)
    with pytest.raises(ForbiddenTarget):
        await world.service.create(STORE, admin.id, "zara2", PASSWORD, [Role.OWNER])
    with pytest.raises(ForbiddenTarget):
        await world.service.set_roles(STORE, admin.id, picker.id, [Role.OWNER])


async def test_admin_cannot_manage_an_owner(world):
    await world.user("zara", Role.OWNER)
    other_owner = await world.user("zed", Role.OWNER)
    admin = await world.user("sam", Role.ADMIN)
    for call in (
        world.service.set_roles(STORE, admin.id, other_owner.id, [Role.OWNER, Role.PICKER]),
        world.service.reset_password(STORE, admin.id, other_owner.id, PASSWORD),
        world.service.deactivate(STORE, admin.id, other_owner.id),
        world.service.activate(STORE, admin.id, other_owner.id),
    ):
        with pytest.raises(ForbiddenTarget):
            await call


async def test_admin_manages_non_owner_roles_with_audit_before_and_after(world):
    admin = await world.user("sam", Role.ADMIN)
    picker = await world.user("ali", Role.PICKER)
    changed = await world.service.set_roles(STORE, admin.id, picker.id, [Role.COURIER, Role.PICKER])
    assert changed.roles == (Role.PICKER, Role.COURIER)
    entry = world.audit_repo.rows[-1]
    assert entry.action == "staff.roles"
    assert entry.before == {"username": "ali", "roles": ["picker"], "active": True}
    assert entry.after == {"username": "ali", "roles": ["picker", "courier"], "active": True}


async def test_set_roles_rejects_empty_roles(world):
    owner = await world.user("zara", Role.OWNER)
    picker = await world.user("ali", Role.PICKER)
    with pytest.raises(NoRoles):
        await world.service.set_roles(STORE, owner.id, picker.id, [])


async def test_nobody_may_remove_their_own_admin_role(world):
    await world.user("zara", Role.OWNER)
    admin = await world.user("sam", Role.ADMIN)
    with pytest.raises(SelfChange):
        await world.service.set_roles(STORE, admin.id, admin.id, [Role.PICKER])


async def test_owner_may_not_drop_own_owner_role_even_with_another_owner(world):
    owner = await world.user("zara", Role.OWNER)
    await world.user("zed", Role.OWNER)
    with pytest.raises(SelfChange):
        await world.service.set_roles(STORE, owner.id, owner.id, [Role.ADMIN])


async def test_nobody_may_deactivate_themselves(world):
    await world.user("zara", Role.OWNER)
    admin = await world.user("sam", Role.ADMIN)
    with pytest.raises(SelfChange):
        await world.service.deactivate(STORE, admin.id, admin.id)


async def test_last_active_owner_cannot_lose_owner_or_be_deactivated(world):
    owner = await world.user("zara", Role.OWNER)
    await world.user("zed", Role.OWNER, active=False)
    with pytest.raises(LastOwner):
        await world.service.set_roles(STORE, owner.id, owner.id, [Role.ADMIN])
    with pytest.raises(LastOwner):
        await world.service.deactivate(STORE, owner.id, owner.id)


async def test_owner_may_remove_another_owner_when_one_remains(world):
    owner = await world.user("zara", Role.OWNER)
    other = await world.user("zed", Role.OWNER)
    changed = await world.service.set_roles(STORE, owner.id, other.id, [Role.ADMIN])
    assert changed.roles == (Role.ADMIN,)
    gone = await world.service.deactivate(STORE, owner.id, other.id)
    assert gone.active is False


async def test_reset_password_changes_hash_revokes_tokens_and_audits_without_secret(world):
    owner = await world.user("zara", Role.OWNER)
    picker = await world.user("ali", Role.PICKER)
    await world.token(picker)
    await world.token(picker)
    kept = await world.token(owner)
    await world.service.reset_password(STORE, owner.id, picker.id, "new-strong-pass-2")
    assert (await world.users.get(picker.id)).password_hash == "plain:new-strong-pass-2"
    picker_tokens = [t for t in world.tokens.rows.values() if t.user_id == picker.id]
    assert all(t.revoked_at is not None for t in picker_tokens)
    assert world.tokens.rows[kept.id].revoked_at is None
    entry = world.audit_repo.rows[-1]
    assert entry.action == "staff.password_reset"
    assert "new-strong-pass-2" not in repr((entry.before, entry.after))
    assert "plain:" not in repr((entry.before, entry.after))


async def test_staff_passwords_need_eight_characters(world):
    owner = await world.user("zara", Role.OWNER)
    created = await world.service.create(STORE, owner.id, "ali", "eight-ch", [Role.PICKER])
    assert created.username == "ali"
    with pytest.raises(PasswordTooShort):
        await world.service.create(STORE, owner.id, "vali", "seven-c", [Role.PICKER])
    with pytest.raises(PasswordTooShort):
        await world.service.reset_password(STORE, owner.id, created.id, "seven-c")
    await world.service.reset_password(STORE, owner.id, created.id, "new-8-ch")


async def test_reset_password_rejects_short_password(world):
    owner = await world.user("zara", Role.OWNER)
    picker = await world.user("ali", Role.PICKER)
    with pytest.raises(PasswordTooShort):
        await world.service.reset_password(STORE, owner.id, picker.id, "short")


async def test_deactivate_revokes_tokens_and_activate_restores(world):
    owner = await world.user("zara", Role.OWNER)
    picker = await world.user("ali", Role.PICKER)
    token = await world.token(picker)
    off = await world.service.deactivate(STORE, owner.id, picker.id)
    assert off.active is False
    assert world.tokens.rows[token.id].revoked_at is not None
    on = await world.service.activate(STORE, owner.id, picker.id)
    assert on.active is True
    assert world.actions() == ["staff.deactivate", "staff.activate"]
    assert world.audit_repo.rows[0].after == {
        "username": "ali",
        "roles": ["picker"],
        "active": False,
    }


async def test_repeating_activate_or_unchanged_roles_writes_no_audit(world):
    owner = await world.user("zara", Role.OWNER)
    picker = await world.user("ali", Role.PICKER)
    await world.service.activate(STORE, owner.id, picker.id)
    await world.service.set_roles(STORE, owner.id, picker.id, [Role.PICKER])
    assert world.actions() == []


async def test_unknown_or_other_store_target_is_not_found(world):
    owner = await world.user("zara", Role.OWNER)
    foreign = User(new_id(), new_id(), "ali", "x", (Role.PICKER,))
    await world.users.add(foreign)
    for target in (new_id(), foreign.id):
        with pytest.raises(StaffNotFound):
            await world.service.deactivate(STORE, owner.id, target)


async def test_actor_must_be_an_active_owner_or_admin_in_the_database(world):
    picker = await world.user("ali", Role.PICKER)
    gone = await world.user("sam", Role.ADMIN, active=False)
    with pytest.raises(ForbiddenRole):
        await world.service.list(STORE, picker.id)
    with pytest.raises(SessionExpired):
        await world.service.list(STORE, gone.id)
