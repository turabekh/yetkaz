from datetime import timedelta

import pytest

from app.core.accounts.entities import AccessClaims, Role, User
from app.core.accounts.errors import (
    ImpersonationAlreadyActive,
    ImpersonationEnded,
    ImpersonationInactiveTarget,
    ImpersonationNotActive,
    ImpersonationNotAllowed,
    ImpersonationOwnerTarget,
    ImpersonationSelf,
    StaffNotFound,
)
from app.core.accounts.fakes import FakeImpersonationTokens, InMemoryUserRepo
from app.core.accounts.impersonation import ImpersonationService
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.settings.fakes import FakeEnvironment, InMemoryConfigRepo
from app.core.settings.service import SettingsService

STORE = new_id()


class World:
    def __init__(self) -> None:
        self.clock = FixedClock()
        self.users = InMemoryUserRepo()
        self.audit_repo = InMemoryAuditRepo()
        audit = AuditService(self.audit_repo, self.clock)
        settings = SettingsService(InMemoryConfigRepo(), FakeEnvironment(), self.clock, audit)
        self.service = ImpersonationService(
            self.users, FakeImpersonationTokens(), audit, settings, self.clock
        )

    async def user(self, name: str, *roles: Role, active: bool = True) -> User:
        user = User(new_id(), STORE, name, "x", tuple(roles), active=active)
        await self.users.add(user)
        return user

    def claims(self, user: User) -> AccessClaims:
        expires = self.clock.now() + timedelta(minutes=15)
        return AccessClaims(user.id, user.store_id, frozenset(user.roles), expires)


@pytest.fixture
def world() -> World:
    return World()


@pytest.mark.parametrize("actor_role", [Role.OWNER, Role.ADMIN])
async def test_owner_and_admin_can_start_viewing_as_a_picker_and_resolve_to_picker_claims(
    world, actor_role
):
    actor = await world.user("zara", actor_role)
    picker = await world.user("ali", Role.PICKER)
    grant = await world.service.start(world.claims(actor), picker.id, None)
    assert grant.target.id == picker.id
    assert grant.expires_at == world.clock.now() + timedelta(minutes=60)
    resolved = await world.service.resolve(world.claims(actor), grant.token)
    assert (resolved.user_id, resolved.roles, resolved.impersonator_id) == (
        picker.id,
        frozenset({Role.PICKER}),
        actor.id,
    )
    [entry] = world.audit_repo.rows
    assert (entry.action, entry.actor_id, entry.entity_id) == (
        "impersonation.start",
        actor.id,
        picker.id,
    )


async def test_start_rules_return_stable_errors(world):
    owner = await world.user("zara", Role.OWNER)
    other_owner = await world.user("sam", Role.OWNER)
    admin = await world.user("ali", Role.ADMIN)
    picker = await world.user("bob", Role.PICKER)
    gone = await world.user("old", Role.PICKER, active=False)
    cases = [
        (picker, owner.id, ImpersonationNotAllowed),
        (owner, owner.id, ImpersonationSelf),
        (admin, owner.id, ImpersonationOwnerTarget),
        (owner, gone.id, ImpersonationInactiveTarget),
        (owner, new_id(), StaffNotFound),
    ]
    for actor, target_id, error in cases:
        with pytest.raises(error):
            await world.service.start(world.claims(actor), target_id, None)
    grant = await world.service.start(world.claims(owner), other_owner.id, None)
    with pytest.raises(ImpersonationAlreadyActive):
        await world.service.start(world.claims(owner), picker.id, grant.token)


async def test_token_minted_for_another_actor_or_expired_ends_impersonation(world):
    owner = await world.user("zara", Role.OWNER)
    admin = await world.user("ali", Role.ADMIN)
    picker = await world.user("bob", Role.PICKER)
    grant = await world.service.start(world.claims(owner), picker.id, None)
    with pytest.raises(ImpersonationEnded):
        await world.service.resolve(world.claims(admin), grant.token)
    world.clock.advance(timedelta(minutes=61))
    with pytest.raises(ImpersonationEnded):
        await world.service.resolve(world.claims(owner), grant.token)


async def test_no_token_resolves_to_the_actor(world):
    owner = await world.user("zara", Role.OWNER)
    resolved = await world.service.resolve(world.claims(owner), None)
    assert (resolved.user_id, resolved.impersonator_id) == (owner.id, None)


async def test_lost_admin_role_deactivated_target_or_promoted_target_ends_impersonation(world):
    owner = await world.user("zara", Role.OWNER)
    admin = await world.user("ali", Role.ADMIN)
    picker = await world.user("bob", Role.PICKER)
    other = await world.user("sam", Role.PICKER)
    demoted = await world.service.start(world.claims(admin), picker.id, None)
    to_owner = await world.service.start(world.claims(admin), other.id, None)
    deactivated = await world.service.start(world.claims(owner), picker.id, None)
    picker.active = False
    other.roles = (Role.OWNER,)
    for actor, token in [(owner, deactivated.token), (admin, to_owner.token)]:
        with pytest.raises(ImpersonationEnded):
            await world.service.resolve(world.claims(actor), token)
    claims = world.claims(admin)
    admin.roles = (Role.PICKER,)
    picker.active = True
    with pytest.raises(ImpersonationEnded):
        await world.service.resolve(claims, demoted.token)


async def test_stop_audits_and_stop_without_active_impersonation_is_not_active(world):
    owner = await world.user("zara", Role.OWNER)
    picker = await world.user("bob", Role.PICKER)
    grant = await world.service.start(world.claims(owner), picker.id, None)
    stopped = await world.service.stop(world.claims(owner), grant.token)
    assert stopped.id == picker.id
    assert world.audit_repo.rows[-1].action == "impersonation.stop"
    assert world.audit_repo.rows[-1].actor_id == owner.id
    with pytest.raises(ImpersonationNotActive):
        await world.service.stop(world.claims(owner), None)
