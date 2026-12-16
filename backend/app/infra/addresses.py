from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from app.core.accounts.address_drafts import AddressDraftService
from app.core.accounts.addresses import AddressService, MapsService
from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.infra.accounts import audit_service_factory, settings_service_factory
from app.infra.catalog import storefront_service_factory
from app.infra.db.repos.accounts import SqlUserRepo
from app.infra.db.repos.addresses import SqlAddressRepo, SqlChatStateRepo


def address_service_factory(clock: Clock) -> Callable[..., AddressService]:
    audit = audit_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> AddressService:
        return AddressService(
            SqlAddressRepo(session), SqlUserRepo(session), audit(session, context), clock
        )

    return build


def maps_service_factory(clock: Clock) -> Callable[..., MapsService]:
    storefront = storefront_service_factory(clock)
    settings = settings_service_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> MapsService:
        return MapsService(storefront(session, context), settings(session, context))

    return build


def address_draft_scope(unit_of_work: Any, clock: Clock, store_id: str) -> Any:
    addresses = address_service_factory(clock)
    audit = audit_service_factory(clock)

    @asynccontextmanager
    async def scope() -> AsyncIterator[AddressDraftService]:
        async with unit_of_work() as session:
            yield AddressDraftService(
                SqlChatStateRepo(session),
                SqlUserRepo(session),
                addresses(session),
                audit(session),
                clock,
                store_id,
            )

    return scope
