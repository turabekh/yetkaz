from dataclasses import dataclass
from datetime import timedelta

from app.core.accounts.entities import (
    ADMIN_ROLES,
    AccessClaims,
    ImpersonationClaims,
    ImpersonationGrant,
    Role,
    User,
)
from app.core.accounts.errors import (
    ImpersonationAlreadyActive,
    ImpersonationEnded,
    ImpersonationInactiveTarget,
    ImpersonationNotActive,
    ImpersonationNotAllowed,
    ImpersonationOwnerTarget,
    ImpersonationSelf,
    SessionExpired,
    StaffNotFound,
)
from app.core.accounts.phone import mask_phone
from app.core.accounts.ports import ImpersonationTokens, UserRepo
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.errors import DomainError
from app.core.settings.service import SettingsService


def audit_subject(user: User) -> dict[str, str | None]:
    if user.username is None and user.phone is not None:
        return {"phone": mask_phone(user.phone)}
    return {"username": user.username}


@dataclass
class ImpersonationService:
    users: UserRepo
    tokens: ImpersonationTokens
    audit: AuditService
    settings: SettingsService
    clock: Clock

    async def start(
        self, actor_claims: AccessClaims, target_id: str, current_token: str | None
    ) -> ImpersonationGrant:
        actor = await self.load_actor(actor_claims)
        if await self.active_for(actor, current_token) is not None:
            raise ImpersonationAlreadyActive()
        target = await self.users.get(target_id)
        if target is None or target.store_id != actor.store_id:
            raise StaffNotFound()
        if target.id == actor.id:
            raise ImpersonationSelf()
        if Role.OWNER in target.roles and Role.OWNER not in actor.roles:
            raise ImpersonationOwnerTarget()
        if not target.active:
            raise ImpersonationInactiveTarget()
        minutes = await self.settings.get("auth.impersonation_ttl_minutes", actor.store_id)
        expires_at = self.clock.now() + timedelta(minutes=minutes)
        token = self.tokens.issue(actor.id, target.id, actor.store_id, expires_at)
        await self.audit.record(
            "impersonation.start",
            "user",
            target.id,
            after={**audit_subject(target), "roles": target.roles},
            store_id=actor.store_id,
            actor_id=actor.id,
        )
        return ImpersonationGrant(token=token, expires_at=expires_at, target=target)

    async def stop(self, actor_claims: AccessClaims, current_token: str | None) -> User:
        actor = await self.users.get(actor_claims.user_id)
        if actor is None or actor.store_id != actor_claims.store_id or not actor.active:
            raise SessionExpired()
        target = await self.active_for(actor, current_token)
        if target is None:
            raise ImpersonationNotActive()
        await self.audit.record(
            "impersonation.stop",
            "user",
            target.id,
            after=audit_subject(target),
            store_id=actor.store_id,
            actor_id=actor.id,
        )
        return target

    async def resolve(self, actor_claims: AccessClaims, token: str | None) -> AccessClaims:
        if not token:
            return actor_claims
        if not actor_claims.has_any(ADMIN_ROLES):
            raise ImpersonationEnded()
        actor = await self.users.get(actor_claims.user_id)
        if actor is None or actor.store_id != actor_claims.store_id or not actor.active:
            raise ImpersonationEnded()
        if not ADMIN_ROLES & set(actor.roles):
            raise ImpersonationEnded()
        target = await self.active_for(actor, token)
        if target is None:
            raise ImpersonationEnded()
        return AccessClaims(
            user_id=target.id,
            store_id=target.store_id,
            roles=frozenset(target.roles),
            expires_at=actor_claims.expires_at,
            impersonator_id=actor.id,
        )

    async def record_request(self, method: str, path: str, status: int) -> None:
        await self.audit.record(
            "impersonation.request",
            "request",
            None,
            after={"method": method, "path": path, "status": status},
        )

    async def load_actor(self, actor_claims: AccessClaims) -> User:
        actor = await self.users.get(actor_claims.user_id)
        if actor is None or actor.store_id != actor_claims.store_id or not actor.active:
            raise SessionExpired()
        if not ADMIN_ROLES & set(actor.roles):
            raise ImpersonationNotAllowed()
        return actor

    async def active_for(self, actor: User, token: str | None) -> User | None:
        claims = self.decode(token)
        if claims is None or claims.actor_id != actor.id or claims.store_id != actor.store_id:
            return None
        if claims.target_id == actor.id:
            return None
        target = await self.users.get(claims.target_id)
        if target is None or target.store_id != actor.store_id or not target.active:
            return None
        if Role.OWNER in target.roles and Role.OWNER not in actor.roles:
            return None
        return target

    def decode(self, token: str | None) -> ImpersonationClaims | None:
        if not token:
            return None
        try:
            return self.tokens.decode(token, self.clock.now())
        except DomainError:
            return None
