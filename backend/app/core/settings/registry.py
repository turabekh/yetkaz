from app.core.settings.entities import SettingDef, SettingType

T = SettingType


def secret(key: str, group: str, env_var: str, label: str, description: str) -> SettingDef:
    return SettingDef(key, T.STR, group, label, description, secret=True, env_var=env_var)


def env_value(key: str, group: str, env_var: str, label: str, description: str) -> SettingDef:
    return SettingDef(key, T.STR, group, label, description, env_var=env_var)


ENTRIES = (
    SettingDef(
        "store.name",
        T.STR,
        "store",
        "Store name",
        "Name shown to customers in the bot, the Mini App and receipts.",
        default="Yetkaz",
    ),
    SettingDef(
        "store.phone",
        T.STR,
        "store",
        "Store phone",
        "Phone number customers can call about an order.",
        default="",
    ),
    SettingDef(
        "store.time_zone",
        T.ENUM,
        "store",
        "Time zone",
        "Time zone for day boundaries in reports and filters.",
        default="Asia/Tashkent",
        options=("Asia/Tashkent",),
    ),
    SettingDef(
        "order.min_total",
        T.INT,
        "orders",
        "Minimum order total (UZS)",
        "Orders below this total cannot be placed. 0 means no minimum.",
        default=0,
        min=0,
        max=100_000_000,
    ),
    SettingDef(
        "auth.access_ttl_minutes",
        T.INT,
        "auth",
        "Access token lifetime (minutes)",
        "How long a staff sign-in stays valid before it is silently renewed.",
        default=15,
        min=1,
        max=1440,
    ),
    SettingDef(
        "auth.refresh_ttl_days",
        T.INT,
        "auth",
        "Refresh token lifetime (days)",
        "How long staff stay signed in without entering the password again.",
        default=30,
        min=1,
        max=365,
    ),
    SettingDef(
        "auth.login_max_failures_per_username",
        T.INT,
        "auth",
        "Failed sign-ins per username",
        "Failed sign-ins allowed for one username inside the window before it is blocked.",
        default=5,
        min=1,
        max=100,
    ),
    SettingDef(
        "auth.login_max_failures_per_ip",
        T.INT,
        "auth",
        "Failed sign-ins per IP address",
        "Failed sign-ins allowed from one IP address inside the window before it is blocked.",
        default=20,
        min=1,
        max=1000,
    ),
    SettingDef(
        "auth.login_failure_window_minutes",
        T.INT,
        "auth",
        "Failed sign-in window (minutes)",
        "Period over which failed sign-ins are counted.",
        default=15,
        min=1,
        max=1440,
    ),
    SettingDef(
        "auth.impersonation_ttl_minutes",
        T.INT,
        "auth",
        "View-as session lifetime (minutes)",
        "How long an owner or admin can view the app as another user before it stops by itself.",
        default=60,
        min=5,
        max=720,
    ),
    secret(
        "system.secret_key",
        "system",
        "SECRET_KEY",
        "Signing key",
        "Key that signs staff sessions. Changing it signs everyone out.",
    ),
    secret(
        "telegram.bot_token",
        "telegram",
        "TELEGRAM_BOT_TOKEN",
        "Bot token",
        "Token from BotFather for the store's Telegram bot.",
    ),
    env_value(
        "telegram.bot_username",
        "telegram",
        "TELEGRAM_BOT_USERNAME",
        "Bot username",
        "Public username of the store's Telegram bot.",
    ),
    secret(
        "voice.elevenlabs_api_key",
        "voice",
        "ELEVENLABS_API_KEY",
        "ElevenLabs API key",
        "Key for the ElevenLabs speech-to-text service.",
    ),
    secret(
        "voice.aisha_api_key",
        "voice",
        "AISHA_API_KEY",
        "Aisha API key",
        "Key for the Aisha Uzbek speech-to-text service.",
    ),
    secret(
        "voice.anthropic_api_key",
        "voice",
        "ANTHROPIC_API_KEY",
        "Anthropic API key",
        "Key for the language model that turns speech into order lines.",
    ),
    secret(
        "delivery.yandex_token",
        "delivery",
        "YANDEX_DELIVERY_TOKEN",
        "Yandex Delivery token",
        "Token for booking Yandex couriers.",
    ),
    secret(
        "payments.click_secret_key",
        "payments",
        "CLICK_SECRET_KEY",
        "Click secret key",
        "Secret key that signs Click payment callbacks.",
    ),
    env_value(
        "payments.click_service_id",
        "payments",
        "CLICK_SERVICE_ID",
        "Click service ID",
        "Service ID issued by Click for this store.",
    ),
    env_value(
        "payments.click_merchant_id",
        "payments",
        "CLICK_MERCHANT_ID",
        "Click merchant ID",
        "Merchant ID issued by Click for this store.",
    ),
    secret(
        "payments.payme_secret_key",
        "payments",
        "PAYME_SECRET_KEY",
        "Payme secret key",
        "Secret key that authenticates Payme payment callbacks.",
    ),
    env_value(
        "payments.payme_merchant_id",
        "payments",
        "PAYME_MERCHANT_ID",
        "Payme merchant ID",
        "Merchant ID issued by Payme for this store.",
    ),
)

REGISTRY: dict[str, SettingDef] = {entry.key: entry for entry in ENTRIES}
