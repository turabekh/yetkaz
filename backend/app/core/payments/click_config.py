from dataclasses import dataclass
from urllib.parse import urlencode

from app.core.flags.service import FlagsService
from app.core.inventory.ports import SettingsReader

SECRET_KEY = "payments.click_secret_key"
SERVICE_ID = "payments.click_service_id"
MERCHANT_ID = "payments.click_merchant_id"
MERCHANT_USER_ID = "payments.click_merchant_user_id"
PAY_URL = "https://my.click.uz/services/pay"


@dataclass(frozen=True)
class ClickConfig:
    secret_key: str
    service_id: str
    merchant_id: str
    merchant_user_id: str


async def click_config(settings: SettingsReader, store_id: str) -> ClickConfig | None:
    values = [
        await settings.get(key, store_id)
        for key in (SECRET_KEY, SERVICE_ID, MERCHANT_ID, MERCHANT_USER_ID)
    ]
    texts = [v.strip() if isinstance(v, str) else "" for v in values]
    if not all(texts[:3]):
        return None
    return ClickConfig(*texts)


async def click_available(flags: FlagsService, settings: SettingsReader, store_id: str) -> bool:
    if not await flags.is_on("pay.click", store_id):
        return False
    return await click_config(settings, store_id) is not None


def click_link(config: ClickConfig, order_id: str, amount: int, return_url: str | None) -> str:
    params = {
        "service_id": config.service_id,
        "merchant_id": config.merchant_id,
        "amount": str(amount),
        "transaction_param": order_id,
    }
    if config.merchant_user_id:
        params["merchant_user_id"] = config.merchant_user_id
    if return_url:
        params["return_url"] = return_url
    return f"{PAY_URL}?{urlencode(params)}"
