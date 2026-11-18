from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

from app.core.accounts.entities import Role, User
from app.core.accounts.errors import (
    AddressCustomersOnly,
    AddressFieldTooLong,
    AddressLabelInvalid,
    AddressLandmarkInvalid,
    AddressLimit,
    AddressNotFound,
    AddressPhoneRequired,
    AddressPinInvalid,
)
from app.core.accounts.phone import normalise_phone
from app.core.accounts.ports import UserRepo
from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.ids import new_id
from app.core.inventory.ports import SettingsReader

COORD_PLACES = Decimal("0.000001")
ADDRESS_LIMIT = 10
LANDMARK_MIN = 2
LANDMARK_MAX = 200
STREET_MAX = 200
HOUSE_MAX = 40
LABEL_MAX = 40
LABELS = frozenset({"home", "work", "other"})
ADDRESS_UPDATE_ACTION = "address.update"
EDITABLE = frozenset({"lat", "lng", "landmark", "street", "house", "label", "phone"})


@dataclass(frozen=True)
class Address:
    id: str
    store_id: str
    user_id: str
    lat: Decimal
    lng: Decimal
    landmark: str
    phone: str
    is_default: bool
    label: str | None = None
    street: str | None = None
    house: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class AddressInput:
    lat: Decimal
    lng: Decimal
    landmark: str
    phone: str | None = None
    label: str | None = None
    street: str | None = None
    house: str | None = None


@dataclass(frozen=True)
class AddressActor:
    user_id: str
    impersonator_id: str | None = None


class AddressRepo(Protocol):
    async def lock_owner(self, store_id: str, user_id: str) -> None: ...

    async def list(self, store_id: str, user_id: str) -> list[Address]: ...

    async def get(self, store_id: str, user_id: str, address_id: str) -> Address | None: ...

    async def add(self, address: Address) -> None: ...

    async def save(self, address: Address) -> None: ...

    async def delete(self, store_id: str, address_id: str) -> None: ...

    async def clear_default(self, store_id: str, user_id: str) -> None: ...


def coordinate(value: Any, limit: int, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise AddressPinInvalid(fields={field: "invalid"}) from error
    if not number.is_finite() or abs(number) > limit:
        raise AddressPinInvalid(fields={field: "range"})
    return number.quantize(COORD_PLACES)


def landmark_text(value: str) -> str:
    text = " ".join(value.split())
    if not LANDMARK_MIN <= len(text) <= LANDMARK_MAX:
        raise AddressLandmarkInvalid(fields={"landmark": "length"})
    return text


def optional_text(value: str | None, limit: int, field: str) -> str | None:
    if value is None:
        return None
    text = " ".join(value.split())
    if len(text) > limit:
        raise AddressFieldTooLong(fields={field: "too_long"})
    return text or None


def label_key(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in LABELS:
        raise AddressLabelInvalid(fields={"label": "invalid"})
    return value


def newest_first(addresses: list[Address]) -> list[Address]:
    return sorted(addresses, key=lambda a: (a.created_at or datetime.min, a.id), reverse=True)


@dataclass
class AddressService:
    addresses: AddressRepo
    users: UserRepo
    audit: AuditService
    clock: Clock

    async def customer(self, user_id: str) -> User:
        user = await self.users.get(user_id)
        if user is None or not user.active or Role.CUSTOMER not in user.roles:
            raise AddressCustomersOnly()
        return user

    async def list(self, actor: AddressActor) -> list[Address]:
        user = await self.customer(actor.user_id)
        return await self.addresses.list(user.store_id, user.id)

    async def owned(self, user: User, address_id: str) -> Address:
        address = await self.addresses.get(user.store_id, user.id, address_id)
        if address is None:
            raise AddressNotFound()
        return address

    async def create(self, actor: AddressActor, data: AddressInput) -> Address:
        user = await self.customer(actor.user_id)
        await self.addresses.lock_owner(user.store_id, user.id)
        existing = await self.addresses.list(user.store_id, user.id)
        if len(existing) >= ADDRESS_LIMIT:
            raise AddressLimit()
        phone = normalise_phone(data.phone) if data.phone else user.phone
        if not phone:
            raise AddressPhoneRequired(fields={"phone": "required"})
        now = self.clock.now()
        address = Address(
            id=new_id(),
            store_id=user.store_id,
            user_id=user.id,
            lat=coordinate(data.lat, 90, "lat"),
            lng=coordinate(data.lng, 180, "lng"),
            landmark=landmark_text(data.landmark),
            phone=phone,
            is_default=not existing,
            label=label_key(data.label),
            street=optional_text(data.street, STREET_MAX, "street"),
            house=optional_text(data.house, HOUSE_MAX, "house"),
            created_at=now,
            updated_at=now,
        )
        await self.addresses.add(address)
        await self.audit_support_write(actor, address, "create")
        return address

    async def update(
        self, actor: AddressActor, address_id: str, changes: Mapping[str, Any]
    ) -> Address:
        user = await self.customer(actor.user_id)
        await self.addresses.lock_owner(user.store_id, user.id)
        address = await self.owned(user, address_id)
        values: dict[str, Any] = {}
        for key, value in changes.items():
            if key not in EDITABLE:
                continue
            if key == "lat":
                values[key] = coordinate(value, 90, "lat")
            elif key == "lng":
                values[key] = coordinate(value, 180, "lng")
            elif key == "landmark":
                values[key] = landmark_text(value or "")
            elif key == "phone":
                if not value:
                    raise AddressPhoneRequired(fields={"phone": "required"})
                values[key] = normalise_phone(value)
            elif key == "label":
                values[key] = label_key(value)
            elif key == "street":
                values[key] = optional_text(value, STREET_MAX, "street")
            else:
                values[key] = optional_text(value, HOUSE_MAX, "house")
        updated = replace(address, **values, updated_at=self.clock.now())
        await self.addresses.save(updated)
        await self.audit_support_write(actor, updated, "update")
        return updated

    async def delete(self, actor: AddressActor, address_id: str) -> None:
        user = await self.customer(actor.user_id)
        await self.addresses.lock_owner(user.store_id, user.id)
        address = await self.owned(user, address_id)
        await self.addresses.delete(user.store_id, address.id)
        if address.is_default:
            remaining = newest_first(await self.addresses.list(user.store_id, user.id))
            if remaining:
                promoted = replace(remaining[0], is_default=True, updated_at=self.clock.now())
                await self.addresses.save(promoted)
        await self.audit_support_write(actor, address, "delete")

    async def set_default(self, actor: AddressActor, address_id: str) -> Address:
        user = await self.customer(actor.user_id)
        await self.addresses.lock_owner(user.store_id, user.id)
        address = await self.owned(user, address_id)
        await self.addresses.clear_default(user.store_id, user.id)
        chosen = replace(address, is_default=True, updated_at=self.clock.now())
        await self.addresses.save(chosen)
        await self.audit_support_write(actor, chosen, "set_default")
        return chosen

    async def audit_support_write(self, actor: AddressActor, address: Address, op: str) -> None:
        if actor.impersonator_id is None:
            return
        after = {"op": op, "address_id": address.id, "impersonator": actor.impersonator_id}
        await self.audit.record(
            ADDRESS_UPDATE_ACTION, "address", address.id, None, after, store_id=address.store_id
        )


@dataclass(frozen=True)
class MapsInfo:
    tile_url: str
    attribution: str
    center_lat: Decimal
    center_lng: Decimal


class StoreIdSource(Protocol):
    async def store_id(self) -> str: ...


@dataclass
class MapsService:
    stores: StoreIdSource
    settings: SettingsReader

    async def public(self) -> MapsInfo:
        store_id = await self.stores.store_id()
        lat = await self.settings.get("store.location_lat", store_id)
        lng = await self.settings.get("store.location_lng", store_id)
        return MapsInfo(
            str(await self.settings.get("maps.tile_url", store_id)),
            str(await self.settings.get("maps.attribution", store_id)),
            Decimal(str(lat)).quantize(COORD_PLACES),
            Decimal(str(lng)).quantize(COORD_PLACES),
        )
