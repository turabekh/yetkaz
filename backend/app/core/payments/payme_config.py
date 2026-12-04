import base64
from dataclasses import dataclass

from app.core.flags.service import FlagsService
from app.core.inventory.ports import SettingsReader

LOGIN_KEY = "payments.payme_login"
SECRET_KEY = "payments.payme_secret_key"
MERCHANT_KEY = "payments.payme_merchant_id"
CHECKOUT_KEY = "payments.payme_checkout_url"
CHECKOUT_HOSTS = ("https://checkout.paycom.uz", "https://test.paycom.uz")
LINK_LOCALES = ("uz", "ru")
TIYIN = 100


@dataclass(frozen=True)
class PaymeConfig:
    login: str
    secret_key: str
    merchant_id: str
    checkout_url: str


async def payme_config(settings: SettingsReader, store_id: str) -> PaymeConfig | None:
    values = [await settings.get(key, store_id) for key in (LOGIN_KEY, SECRET_KEY, MERCHANT_KEY)]
    texts = [v.strip() if isinstance(v, str) else "" for v in values]
    if not all(texts):
        return None
    host = str(await settings.get(CHECKOUT_KEY, store_id) or "")
    return PaymeConfig(*texts, host if host in CHECKOUT_HOSTS else CHECKOUT_HOSTS[0])


async def payme_available(flags: FlagsService, settings: SettingsReader, store_id: str) -> bool:
    if not await flags.is_on("pay.payme", store_id):
        return False
    return await payme_config(settings, store_id) is not None


def payme_link(
    config: PaymeConfig, order_id: str, amount: int, locale: str, return_url: str | None
) -> str:
    parts = [
        f"m={config.merchant_id}",
        f"ac.order_id={order_id}",
        f"a={amount * TIYIN}",
        f"l={locale if locale in LINK_LOCALES else LINK_LOCALES[0]}",
    ]
    if return_url:
        parts.append(f"c={return_url}")
    encoded = base64.b64encode(";".join(parts).encode()).decode()
    return f"{config.checkout_url}/{encoded}"
