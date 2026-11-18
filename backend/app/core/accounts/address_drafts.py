from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

from app.core.accounts.addresses import (
    Address,
    AddressActor,
    AddressInput,
    AddressService,
    coordinate,
    landmark_text,
)
from app.core.accounts.entities import User
from app.core.accounts.errors import (
    AddressAccountInactive,
    AddressContactNotOwn,
    AddressDraftMissing,
)
from app.core.accounts.phone import normalise_phone
from app.core.accounts.ports import UserRepo
from app.core.accounts.service import new_telegram_customer
from app.core.audit.service import AuditService
from app.core.clock import Clock

DRAFT_TTL = timedelta(minutes=30)
STEP_LANDMARK = "address_landmark"
STEP_PHONE = "address_phone"
STEPS = frozenset({STEP_LANDMARK, STEP_PHONE})


@dataclass(frozen=True)
class AddressDraft:
    step: str
    lat: Decimal
    lng: Decimal
    expires_at: datetime
    landmark: str | None = None

    def as_state(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "lat": str(self.lat),
            "lng": str(self.lng),
            "landmark": self.landmark,
            "expires_at": self.expires_at.isoformat(),
        }


def draft_from_state(state: dict[str, Any] | None) -> AddressDraft | None:
    if not state or state.get("step") not in STEPS:
        return None
    try:
        return AddressDraft(
            state["step"],
            Decimal(state["lat"]),
            Decimal(state["lng"]),
            datetime.fromisoformat(state["expires_at"]),
            state.get("landmark"),
        )
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return None


class ChatStateRepo(Protocol):
    async def get_state(self, store_id: str, telegram_id: int) -> dict[str, Any] | None: ...

    async def set_state(
        self, store_id: str, telegram_id: int, state: dict[str, Any] | None, now: datetime
    ) -> None: ...


@dataclass
class AddressDraftService:
    states: ChatStateRepo
    users: UserRepo
    addresses: AddressService
    audit: AuditService
    clock: Clock
    store_id: str

    async def lookup(self, telegram_id: int) -> tuple[AddressDraft | None, bool]:
        draft = draft_from_state(await self.states.get_state(self.store_id, telegram_id))
        if draft is not None and draft.expires_at <= self.clock.now():
            await self.cancel(telegram_id)
            return None, True
        return draft, False

    async def current(self, telegram_id: int) -> AddressDraft | None:
        draft, _ = await self.lookup(telegram_id)
        return draft

    async def create_from_location(self, telegram_id: int, lat: Any, lng: Any) -> AddressDraft:
        now = self.clock.now()
        draft = AddressDraft(
            STEP_LANDMARK, coordinate(lat, 90, "lat"), coordinate(lng, 180, "lng"), now + DRAFT_TTL
        )
        await self.states.set_state(self.store_id, telegram_id, draft.as_state(), now)
        return draft

    async def set_landmark(self, telegram_id: int, text: str) -> AddressDraft:
        draft = await self.current(telegram_id)
        if draft is None or draft.step != STEP_LANDMARK:
            raise AddressDraftMissing()
        now = self.clock.now()
        moved = AddressDraft(STEP_PHONE, draft.lat, draft.lng, now + DRAFT_TTL, landmark_text(text))
        await self.states.set_state(self.store_id, telegram_id, moved.as_state(), now)
        return moved

    async def finish(
        self,
        telegram_id: int,
        raw_phone: str,
        full_name: str | None = None,
        locale: str | None = None,
        contact: bool = False,
        contact_owner_id: int | None = None,
    ) -> Address:
        draft = await self.current(telegram_id)
        if draft is None or draft.step != STEP_PHONE or draft.landmark is None:
            raise AddressDraftMissing()
        if contact and contact_owner_id != telegram_id:
            raise AddressContactNotOwn(fields={"phone": "not_own"})
        phone = normalise_phone(raw_phone)
        user = await self.customer_for(telegram_id, full_name, locale)
        address = await self.addresses.create(
            AddressActor(user.id), AddressInput(draft.lat, draft.lng, draft.landmark, phone)
        )
        await self.states.set_state(self.store_id, telegram_id, None, self.clock.now())
        return address

    async def cancel(self, telegram_id: int) -> bool:
        had = await self.states.get_state(self.store_id, telegram_id)
        if had:
            await self.states.set_state(self.store_id, telegram_id, None, self.clock.now())
        return bool(had)

    async def saved(self, telegram_id: int) -> list[Address]:
        user = await self.users.get_customer_by_telegram_id(self.store_id, telegram_id)
        if user is None or not user.active:
            return []
        return await self.addresses.list(AddressActor(user.id))

    async def customer_for(
        self, telegram_id: int, full_name: str | None, locale: str | None
    ) -> User:
        user = await self.users.get_customer_by_telegram_id(self.store_id, telegram_id)
        if user is not None:
            if not user.active:
                raise AddressAccountInactive()
            return user
        now = self.clock.now()
        user = new_telegram_customer(
            self.store_id, telegram_id, full_name, locale if locale in ("uz", "ru") else "uz", now
        )
        await self.users.add(user)
        await self.audit.record(
            "account.telegram_bot_customer",
            "user",
            user.id,
            after={"telegram_id": telegram_id, "created": True},
            store_id=self.store_id,
            actor_id=user.id,
        )
        return user
