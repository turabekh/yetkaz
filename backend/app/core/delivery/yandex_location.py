import math

from app.core.delivery.errors import DeliveryYandexLocationMissing
from app.core.inventory.ports import SettingsReader
from app.core.orders.placement import Order


def coordinate(value: object, limit: float) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value))
    except ValueError:
        return None
    if not math.isfinite(number) or number == 0 or abs(number) > limit:
        return None
    return number


def lat_lng(lat: object, lng: object) -> tuple[float, float] | None:
    a, b = coordinate(lat, 90), coordinate(lng, 180)
    return None if a is None or b is None else (a, b)


async def store_location(settings: SettingsReader, store_id: str) -> tuple[float, float] | None:
    return lat_lng(
        await settings.get("store.location_lat", store_id),
        await settings.get("store.location_lng", store_id),
    )


def address_location(order: Order) -> tuple[float, float] | None:
    return lat_lng(order.address.get("lat"), order.address.get("lng"))


async def require_locations(settings: SettingsReader, store_id: str, order: Order) -> None:
    fields: dict[str, str] = {}
    if await store_location(settings, store_id) is None:
        fields["store"] = "missing"
    if address_location(order) is None:
        fields["address"] = "missing"
    if fields:
        raise DeliveryYandexLocationMissing(fields=fields)
