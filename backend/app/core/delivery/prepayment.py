from app.core.delivery.zones import DeliveryZone
from app.core.inventory.ports import SettingsReader

COD_ALLOWED = "delivery.yandex_cod_allowed"
ENABLED = "delivery.yandex_enabled"


async def requires_prepayment(settings: SettingsReader, store_id: str, zone: DeliveryZone) -> bool:
    if not zone.yandex_only:
        return False
    return not bool(await settings.get(COD_ALLOWED, store_id))
