from app.core.flags.entities import FlagDef

ENTRIES = (
    FlagDef(
        "admin.dev_page",
        "Developer page",
        "Shows the developer page in the admin area with build progress and system checks.",
    ),
    FlagDef(
        "auth.sms_otp",
        "SMS sign-in codes",
        "Lets customers sign in with a one-time code sent by SMS.",
    ),
    FlagDef(
        "pay.click",
        "Click payments",
        "Offers Click as a payment method at checkout.",
    ),
    FlagDef(
        "pay.payme",
        "Payme payments",
        "Offers Payme as a payment method at checkout.",
    ),
    FlagDef(
        "delivery.yandex_api",
        "Yandex Delivery booking",
        "Books Yandex couriers through the API instead of by hand.",
    ),
    FlagDef(
        "voice.auto_propose",
        "Voice order proposals",
        "Turns a voice message into a proposed order the customer confirms with one tap.",
    ),
    FlagDef(
        "voice.app_mic",
        "Microphone in the app",
        "Shows a record button in the Mini App and PWA for voice orders.",
    ),
    FlagDef(
        "voice.orders",
        "Voice ordering",
        "Lets customers order by voice in the app and the Telegram bot. "
        "When off, the microphone is hidden and voice messages are answered with a short note.",
    ),
    FlagDef(
        "orders.enabled",
        "Online ordering",
        "Lets customers place orders at checkout. Turn off to pause new orders; carts stay.",
        default=True,
    ),
    FlagDef(
        "pos.enabled",
        "Point of sale",
        "Turns on the in-store point of sale that writes to the same stock ledger.",
    ),
)

REGISTRY: dict[str, FlagDef] = {entry.key: entry for entry in ENTRIES}
