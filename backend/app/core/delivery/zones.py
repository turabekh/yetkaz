import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

from app.core.audit.service import AuditService
from app.core.clock import Clock
from app.core.delivery.errors import (
    DeliveryOutside,
    DeliveryZoneInvalid,
    DeliveryZoneNameTaken,
    DeliveryZoneNotFound,
)
from app.core.ids import new_id
from app.core.inventory.ports import SettingsReader

EARTH_RADIUS_KM = 6371.0088
EDGE_TOLERANCE_KM = 1e-6
COORD_PLACES = Decimal("0.000001")
RADIUS_PLACES = Decimal("0.01")
DISTANCE_PLACES = Decimal("0.01")
NAME_MAX = 80
RADIUS_MAX = Decimal("50")
MONEY_MAX = 1_000_000_000
FREE_FROM_SETTING = "delivery.free_from"
EDITABLE = frozenset(
    {"name", "centre_lat", "centre_lng", "radius_km", "fee", "free_from", "active", "yandex_only"}
)


@dataclass(frozen=True)
class DeliveryZone:
    id: str
    store_id: str
    name: str
    centre_lat: Decimal
    centre_lng: Decimal
    radius_km: Decimal
    fee: int
    free_from: int | None
    active: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None
    yandex_only: bool = False


@dataclass(frozen=True)
class ZoneInput:
    name: str
    centre_lat: Any
    centre_lng: Any
    radius_km: Any
    fee: Any
    free_from: Any = None
    active: bool = True
    yandex_only: bool = False


@dataclass(frozen=True)
class DeliveryQuote:
    zone: DeliveryZone
    fee: int
    free_from: int | None
    free: bool
    distance_km: Decimal


class DeliveryZoneRepo(Protocol):
    async def list(self, store_id: str) -> list[DeliveryZone]: ...

    async def get(self, store_id: str, zone_id: str) -> DeliveryZone | None: ...

    async def add(self, zone: DeliveryZone) -> None: ...

    async def save(self, zone: DeliveryZone) -> None: ...

    async def delete(self, store_id: str, zone_id: str) -> None: ...


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def zone_distance_km(zone: DeliveryZone, lat: Decimal, lng: Decimal) -> float:
    return haversine_km(float(zone.centre_lat), float(zone.centre_lng), float(lat), float(lng))


def contains(zone: DeliveryZone, distance_km: float) -> bool:
    return distance_km <= float(zone.radius_km) + EDGE_TOLERANCE_KM


def pick_zone(
    zones: Sequence[DeliveryZone], lat: Decimal, lng: Decimal
) -> tuple[DeliveryZone, float] | None:
    matches = []
    for zone in zones:
        if not zone.active:
            continue
        distance = zone_distance_km(zone, lat, lng)
        if contains(zone, distance):
            matches.append((distance, zone.fee, zone.name.casefold(), zone.id, zone))
    if not matches:
        return None
    best = min(matches, key=lambda m: m[:4])
    return best[4], best[0]


def effective_free_from(zone: DeliveryZone, global_free_from: int) -> int | None:
    if zone.free_from is not None:
        return zone.free_from
    return global_free_from if global_free_from > 0 else None


def quote_for(
    zones: Sequence[DeliveryZone],
    lat: Decimal,
    lng: Decimal,
    subtotal: int,
    global_free_from: int,
) -> DeliveryQuote:
    picked = pick_zone(zones, lat, lng)
    if picked is None:
        raise DeliveryOutside()
    zone, distance = picked
    free_from = effective_free_from(zone, global_free_from)
    free = free_from is not None and subtotal >= free_from
    return DeliveryQuote(
        zone=zone,
        fee=0 if free else zone.fee,
        free_from=free_from,
        free=free,
        distance_km=Decimal(str(distance)).quantize(DISTANCE_PLACES),
    )


def zone_name(value: Any) -> str:
    text = " ".join(str(value or "").split())
    if not 1 <= len(text) <= NAME_MAX:
        raise DeliveryZoneInvalid(fields={"name": "length"})
    return text


def decimal_field(value: Any, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise DeliveryZoneInvalid(fields={field: "invalid"}) from error
    if not number.is_finite():
        raise DeliveryZoneInvalid(fields={field: "invalid"})
    return number


def coordinate(value: Any, limit: int, field: str) -> Decimal:
    number = decimal_field(value, field)
    if abs(number) > limit:
        raise DeliveryZoneInvalid(fields={field: "range"})
    return number.quantize(COORD_PLACES)


def radius(value: Any) -> Decimal:
    number = decimal_field(value, "radius_km").quantize(RADIUS_PLACES)
    if not Decimal(0) < number <= RADIUS_MAX:
        raise DeliveryZoneInvalid(fields={"radius_km": "range"})
    return number


def money(value: Any, field: str, nullable: bool = False) -> int | None:
    if value is None and nullable:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MONEY_MAX:
        raise DeliveryZoneInvalid(fields={field: "range"})
    return value


def zone_snapshot(zone: DeliveryZone) -> dict:
    return {
        "name": zone.name,
        "centre_lat": str(zone.centre_lat),
        "centre_lng": str(zone.centre_lng),
        "radius_km": str(zone.radius_km),
        "fee": zone.fee,
        "free_from": zone.free_from,
        "active": zone.active,
        "yandex_only": zone.yandex_only,
    }


def by_name(zones: Sequence[DeliveryZone]) -> list[DeliveryZone]:
    return sorted(zones, key=lambda z: (z.name.casefold(), z.id))


@dataclass
class DeliveryZoneService:
    zones: DeliveryZoneRepo
    audit: AuditService
    settings: SettingsReader
    clock: Clock

    async def all_zones(self, store_id: str) -> list[DeliveryZone]:
        return by_name(await self.zones.list(store_id))

    async def active(self, store_id: str) -> list[DeliveryZone]:
        return [z for z in await self.all_zones(store_id) if z.active]

    async def global_free_from(self, store_id: str) -> int:
        return int(await self.settings.get(FREE_FROM_SETTING, store_id) or 0)

    async def get(self, store_id: str, zone_id: str) -> DeliveryZone:
        zone = await self.zones.get(store_id, zone_id)
        if zone is None:
            raise DeliveryZoneNotFound()
        return zone

    async def check_name(self, store_id: str, name: str, except_id: str | None) -> None:
        wanted = name.casefold()
        for zone in await self.zones.list(store_id):
            if zone.name.casefold() == wanted and zone.id != except_id:
                raise DeliveryZoneNameTaken(fields={"name": "taken"})

    async def create(self, store_id: str, data: ZoneInput) -> DeliveryZone:
        now = self.clock.now()
        zone = DeliveryZone(
            id=new_id(),
            store_id=store_id,
            name=zone_name(data.name),
            centre_lat=coordinate(data.centre_lat, 90, "centre_lat"),
            centre_lng=coordinate(data.centre_lng, 180, "centre_lng"),
            radius_km=radius(data.radius_km),
            fee=money(data.fee, "fee") or 0,
            free_from=money(data.free_from, "free_from", nullable=True),
            active=bool(data.active),
            yandex_only=bool(data.yandex_only),
            created_at=now,
            updated_at=now,
        )
        await self.check_name(store_id, zone.name, None)
        await self.zones.add(zone)
        await self.audit.record(
            "delivery_zone.create",
            "delivery_zone",
            zone.id,
            after=zone_snapshot(zone),
            store_id=store_id,
        )
        return zone

    async def update(self, store_id: str, zone_id: str, changes: Mapping[str, Any]) -> DeliveryZone:
        current = await self.get(store_id, zone_id)
        values: dict[str, Any] = {}
        for key, value in changes.items():
            if key not in EDITABLE:
                continue
            if key == "name":
                values[key] = zone_name(value)
            elif key == "centre_lat":
                values[key] = coordinate(value, 90, key)
            elif key == "centre_lng":
                values[key] = coordinate(value, 180, key)
            elif key == "radius_km":
                values[key] = radius(value)
            elif key == "fee":
                values[key] = money(value, key)
            elif key == "free_from":
                values[key] = money(value, key, nullable=True)
            else:
                if not isinstance(value, bool):
                    raise DeliveryZoneInvalid(fields={key: "invalid"})
                values[key] = value
        updated = replace(current, **values)
        if updated == current:
            return current
        if updated.name != current.name:
            await self.check_name(store_id, updated.name, current.id)
        updated = replace(updated, updated_at=self.clock.now())
        await self.zones.save(updated)
        await self.audit.record(
            "delivery_zone.update",
            "delivery_zone",
            current.id,
            before=zone_snapshot(current),
            after=zone_snapshot(updated),
            store_id=store_id,
        )
        return updated

    async def delete(self, store_id: str, zone_id: str) -> None:
        current = await self.get(store_id, zone_id)
        await self.zones.delete(store_id, current.id)
        await self.audit.record(
            "delivery_zone.delete",
            "delivery_zone",
            current.id,
            before=zone_snapshot(current),
            store_id=store_id,
        )

    async def quote(
        self, store_id: str, lat: Decimal, lng: Decimal, subtotal: int
    ) -> DeliveryQuote:
        return quote_for(
            await self.zones.list(store_id),
            lat,
            lng,
            subtotal,
            await self.global_free_from(store_id),
        )
