from dataclasses import dataclass, field
from typing import Protocol

from app.core.delivery.errors import DeliveryYandexApiUnavailable
from app.core.inventory.ports import SettingsReader

MODE = "delivery.yandex_mode"
TOKEN = "delivery.yandex_token"
MANUAL = "manual"
API = "api"


@dataclass(frozen=True)
class ProviderBooking:
    provider: str
    tracking_url: str | None
    external_id: str | None
    fee: int | None
    booking: str = MANUAL


class DeliveryProvider(Protocol):
    name: str
    booking: str

    async def book(
        self, order_id: str, tracking_url: str | None, external_id: str | None, fee: int | None
    ) -> ProviderBooking: ...


@dataclass
class YandexManualProvider:
    name: str = "yandex"
    booking: str = MANUAL

    async def book(
        self, order_id: str, tracking_url: str | None, external_id: str | None, fee: int | None
    ) -> ProviderBooking:
        return ProviderBooking(self.name, tracking_url, external_id, fee)


@dataclass
class YandexApiProvider:
    name: str = "yandex"
    booking: str = API

    async def book(
        self, order_id: str, tracking_url: str | None, external_id: str | None, fee: int | None
    ) -> ProviderBooking:
        return ProviderBooking(self.name, None, None, None, API)


@dataclass
class FakeDeliveryProvider:
    name: str = "yandex"
    booking: str = MANUAL
    booked: list[str] = field(default_factory=list)
    next_url: str = "https://go.yandex/fake"

    async def book(
        self, order_id: str, tracking_url: str | None, external_id: str | None, fee: int | None
    ) -> ProviderBooking:
        self.booked.append(order_id)
        return ProviderBooking(self.name, tracking_url or self.next_url, external_id, fee)


async def yandex_provider(settings: SettingsReader | None, store_id: str) -> DeliveryProvider:
    mode = await settings.get(MODE, store_id) if settings else MANUAL
    if mode == API:
        token = await settings.get(TOKEN, store_id) if settings else None
        if not isinstance(token, str) or not token.strip():
            raise DeliveryYandexApiUnavailable()
        return YandexApiProvider()
    return YandexManualProvider()
