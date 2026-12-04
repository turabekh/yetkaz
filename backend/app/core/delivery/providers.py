from dataclasses import dataclass, field
from typing import Protocol

from app.core.delivery.errors import DeliveryYandexApiUnavailable
from app.core.inventory.ports import SettingsReader

MODE = "delivery.yandex_mode"
MANUAL = "manual"
API = "api"


@dataclass(frozen=True)
class ProviderBooking:
    provider: str
    tracking_url: str | None
    external_id: str | None
    fee: int | None


class DeliveryProvider(Protocol):
    name: str

    async def book(
        self, order_id: str, tracking_url: str | None, external_id: str | None, fee: int | None
    ) -> ProviderBooking: ...


@dataclass
class YandexManualProvider:
    name: str = "yandex"

    async def book(
        self, order_id: str, tracking_url: str | None, external_id: str | None, fee: int | None
    ) -> ProviderBooking:
        return ProviderBooking(self.name, tracking_url, external_id, fee)


@dataclass
class FakeDeliveryProvider:
    name: str = "yandex"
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
        raise DeliveryYandexApiUnavailable()
    return YandexManualProvider()
