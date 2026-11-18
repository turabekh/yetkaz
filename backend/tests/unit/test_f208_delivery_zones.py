import math
from decimal import Decimal

import pytest

from app.core.audit.entities import AuditContext
from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.clock import FixedClock
from app.core.delivery.errors import DeliveryOutside, DeliveryZoneInvalid, DeliveryZoneNameTaken
from app.core.delivery.zones import (
    EARTH_RADIUS_KM,
    DeliveryZone,
    DeliveryZoneService,
    ZoneInput,
    haversine_km,
    pick_zone,
    quote_for,
)
from app.core.settings.registry import REGISTRY

STORE = "store-1"
CENTRE = (Decimal("40.782100"), Decimal("72.344200"))


def zone(name="Markaz", lat="40.782100", lng="72.344200", radius="3", fee=8000, **extra):
    return DeliveryZone(
        id=extra.pop("id", name),
        store_id=STORE,
        name=name,
        centre_lat=Decimal(lat),
        centre_lng=Decimal(lng),
        radius_km=Decimal(radius),
        fee=fee,
        free_from=extra.pop("free_from", None),
        active=extra.pop("active", True),
    )


def north_of(lat: Decimal, km: float) -> Decimal:
    return Decimal(str(float(lat) + math.degrees(km / EARTH_RADIUS_KM)))


@pytest.mark.parametrize(
    ("a", "b", "km"),
    [
        ((51.5074, -0.1278), (48.8566, 2.3522), 343.5),
        ((40.7128, -74.0060), (34.0522, -118.2437), 3935.7),
        ((-33.8688, 151.2093), (-37.8136, 144.9631), 713.4),
        ((55.7558, 37.6173), (59.9343, 30.3351), 633.0),
    ],
)
def test_haversine_matches_known_city_distances_within_half_a_percent(a, b, km):
    assert haversine_km(*a, *b) == pytest.approx(km, rel=0.005)


def test_haversine_of_the_same_point_is_zero_and_symmetric():
    assert haversine_km(40.78, 72.34, 40.78, 72.34) == 0
    assert haversine_km(40.78, 72.34, 41.3, 69.24) == haversine_km(41.3, 69.24, 40.78, 72.34)


def test_point_exactly_on_the_radius_is_inside():
    lat = north_of(CENTRE[0], 3.0)
    picked = pick_zone([zone(radius="3")], lat, CENTRE[1])
    assert picked is not None
    assert picked[1] == pytest.approx(3.0, abs=1e-6)


def test_point_just_beyond_the_radius_is_outside():
    lat = north_of(CENTRE[0], 3.01)
    assert pick_zone([zone(radius="3")], lat, CENTRE[1]) is None
    with pytest.raises(DeliveryOutside) as caught:
        quote_for([zone(radius="3")], lat, CENTRE[1], 10000, 0)
    assert caught.value.code == "delivery.outside_zones"


def test_among_overlapping_zones_the_nearest_centre_wins_even_if_dearer():
    near = zone("Yaqin", lat=str(north_of(CENTRE[0], 1)), radius="5", fee=15000)
    far = zone("Uzoq", lat=str(north_of(CENTRE[0], -3)), radius="10", fee=5000)
    quote = quote_for([far, near], north_of(CENTRE[0], 1.5), CENTRE[1], 0, 0)
    assert quote.zone.name == "Yaqin"
    assert quote.fee == 15000
    assert quote.distance_km == Decimal("0.50")


def test_equal_distance_tie_goes_to_lower_fee_then_name():
    b = zone("B", fee=5000)
    a = zone("A", fee=5000)
    dear = zone("0", fee=9000)
    assert pick_zone([dear, b, a], *CENTRE)[0].name == "A"


def test_inactive_zones_are_ignored():
    off = zone("Off", fee=1000, active=False)
    on = zone("On", radius="10", fee=9000, lat=str(north_of(CENTRE[0], 2)))
    assert quote_for([off, on], *CENTRE, 0, 0).zone.name == "On"
    with pytest.raises(DeliveryOutside):
        quote_for([off], *CENTRE, 0, 0)


@pytest.mark.parametrize(
    ("zone_free", "global_free", "subtotal", "fee", "free", "free_from"),
    [
        (None, 0, 1_000_000, 8000, False, None),
        (None, 100_000, 99_999, 8000, False, 100_000),
        (None, 100_000, 100_000, 0, True, 100_000),
        (50_000, 100_000, 60_000, 0, True, 50_000),
        (200_000, 100_000, 150_000, 8000, False, 200_000),
        (0, 0, 0, 0, True, 0),
    ],
)
def test_free_delivery_rules_zone_overrides_global_setting(
    zone_free, global_free, subtotal, fee, free, free_from
):
    quote = quote_for([zone(free_from=zone_free)], *CENTRE, subtotal, global_free)
    assert (quote.fee, quote.free, quote.free_from) == (fee, free, free_from)


def test_free_from_setting_is_registered_with_label_and_zero_default():
    definition = REGISTRY["delivery.free_from"]
    assert definition.default == 0
    assert definition.label
    assert definition.description


class InMemoryZones:
    def __init__(self):
        self.rows: dict[str, DeliveryZone] = {}

    async def list(self, store_id):
        return [z for z in self.rows.values() if z.store_id == store_id]

    async def get(self, store_id, zone_id):
        found = self.rows.get(zone_id)
        return found if found and found.store_id == store_id else None

    async def add(self, zone):
        self.rows[zone.id] = zone

    async def save(self, zone):
        self.rows[zone.id] = zone

    async def delete(self, store_id, zone_id):
        self.rows.pop(zone_id, None)


class Settings:
    def __init__(self, values=None):
        self.values = values or {}

    async def get(self, key, store_id=None):
        return self.values.get(key, REGISTRY[key].default)


@pytest.fixture
def world():
    audit_repo = InMemoryAuditRepo()
    clock = FixedClock()
    service = DeliveryZoneService(
        InMemoryZones(), AuditService(audit_repo, clock, AuditContext()), Settings(), clock
    )
    return service, audit_repo


def data(**extra):
    values = {
        "name": " Markaz  zona ",
        "centre_lat": "40.7821",
        "centre_lng": "72.3442",
        "radius_km": "3.456",
        "fee": 8000,
    }
    return ZoneInput(**{**values, **extra})


async def test_create_cleans_name_rounds_radius_and_audits(world):
    service, audit_repo = world
    created = await service.create(STORE, data())
    assert created.name == "Markaz zona"
    assert created.radius_km == Decimal("3.46")
    assert created.centre_lat == Decimal("40.782100")
    entry = audit_repo.rows[-1]
    assert (entry.action, entry.entity, entry.entity_id) == (
        "delivery_zone.create",
        "delivery_zone",
        created.id,
    )
    assert entry.after["fee"] == 8000


async def test_duplicate_name_is_refused_case_insensitively(world):
    service, _ = world
    await service.create(STORE, data())
    with pytest.raises(DeliveryZoneNameTaken):
        await service.create(STORE, data(name="MARKAZ ZONA"))


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        ({"name": "  "}, "name"),
        ({"name": "x" * 81}, "name"),
        ({"radius_km": "0"}, "radius_km"),
        ({"radius_km": "50.01"}, "radius_km"),
        ({"radius_km": "NaN"}, "radius_km"),
        ({"centre_lat": "91"}, "centre_lat"),
        ({"fee": -1}, "fee"),
        ({"fee": 1.5}, "fee"),
        ({"fee": True}, "fee"),
        ({"free_from": 10**12}, "free_from"),
    ],
)
async def test_invalid_zone_fields_are_refused(world, extra, field):
    service, _ = world
    with pytest.raises(DeliveryZoneInvalid) as caught:
        await service.create(STORE, data(**extra))
    assert field in caught.value.fields


async def test_update_records_before_and_after_and_delete_records_before(world):
    service, audit_repo = world
    created = await service.create(STORE, data())
    updated = await service.update(STORE, created.id, {"fee": 9000, "free_from": None})
    assert updated.fee == 9000
    entry = audit_repo.rows[-1]
    assert (entry.action, entry.before["fee"], entry.after["fee"]) == (
        "delivery_zone.update",
        8000,
        9000,
    )
    await service.delete(STORE, created.id)
    assert audit_repo.rows[-1].action == "delivery_zone.delete"
    assert audit_repo.rows[-1].before["name"] == "Markaz zona"
    assert await service.all_zones(STORE) == []


async def test_update_without_change_writes_no_audit(world):
    service, audit_repo = world
    created = await service.create(STORE, data())
    count = len(audit_repo.rows)
    same = await service.update(STORE, created.id, {"fee": 8000})
    assert same == created
    assert len(audit_repo.rows) == count


async def test_quote_uses_global_setting_when_zone_has_none(world):
    service, _ = world
    service.settings = Settings({"delivery.free_from": 50_000})
    await service.create(STORE, data())
    quote = await service.quote(STORE, *CENTRE, 60_000)
    assert (quote.fee, quote.free, quote.free_from) == (0, True, 50_000)
