from decimal import Decimal

from app.core.settings.entities import (
    BRAND_COLOR,
    COURIER_TEMPLATE,
    EMAIL,
    HOST_LIST,
    HTTPS_URL,
    ORDER_TEMPLATE,
    OUTCOME_TEMPLATE,
    PLAIN_TEXT,
    PROPOSAL_TEMPLATE,
    SHOP,
    SUBSTITUTE_TEMPLATE,
    TELEGRAM_TOKEN,
    TILE_URL,
    YANDEX_API_URL,
    SettingDef,
    SettingType,
    template_fields,
)

T = SettingType


def secret(key: str, group: str, env_var: str, label: str, description: str) -> SettingDef:
    return SettingDef(key, T.STR, group, label, description, secret=True, env_var=env_var)


def env_value(key: str, group: str, env_var: str, label: str, description: str) -> SettingDef:
    return SettingDef(key, T.STR, group, label, description, env_var=env_var)


def shop_secret(key: str, group: str, env_var: str, label: str, description: str) -> SettingDef:
    shape = TELEGRAM_TOKEN if key == "telegram.bot_token" else None
    return SettingDef(
        key,
        T.STR,
        group,
        label,
        description,
        secret=True,
        env_var=env_var,
        format=shape,
        scope=SHOP,
    )


def shop_env_value(key: str, group: str, env_var: str, label: str, description: str) -> SettingDef:
    return SettingDef(key, T.STR, group, label, description, env_var=env_var, scope=SHOP)


NOTIFY_TEMPLATES = {
    "confirmed": (
        "Buyurtmangiz №{number} qabul qilindi. Jami: {total} so\u2018m.",
        "Ваш заказ №{number} принят. Итого: {total} сум.",
    ),
    "picking": (
        "Buyurtmangiz №{number} yig\u2018ilmoqda.",
        "Ваш заказ №{number} собирается.",
    ),
    "packed": (
        "Buyurtmangiz №{number} tayyor.",
        "Ваш заказ №{number} собран.",
    ),
    "out_for_delivery": (
        "Buyurtmangiz №{number} yo\u2018lda.",
        "Ваш заказ №{number} в пути.",
    ),
    "delivered": (
        "Buyurtmangiz №{number} yetkazildi. Rahmat!",
        "Ваш заказ №{number} доставлен. Спасибо!",
    ),
    "delivery_failed": (
        "Buyurtmangiz №{number} yetkazib berilmadi. Tez orada siz bilan bog\u2018lanamiz.",
        "Заказ №{number} не удалось доставить. Мы скоро свяжемся \u0441 вами.",
    ),
    "cancelled": (
        "Buyurtmangiz №{number} bekor qilindi. {reason}",
        "Ваш заказ №{number} отменён. {reason}",
    ),
}

SUBSTITUTION_TEMPLATES = {
    "substitute": (
        "\u201c{product}\u201d tugagan. O\u2018rniga \u201c{substitute}\u201d, {qty}, "
        "{price} so\u2018m. Rozimisiz? {minutes} daqiqa ichida javob bering.",
        "\u00ab{product}\u00bb закончился. Вместо него \u00ab{substitute}\u00bb, {qty}, "
        "{price} сум. Согласны? Ответьте в течение {minutes} мин.",
    ),
    "overweight": (
        "\u201c{product}\u201d tortilganda {qty} chiqdi, {price} so\u2018m. "
        "Rozimisiz? {minutes} daqiqa ichida javob bering.",
        "\u00ab{product}\u00bb при взвешивании вышло {qty}, {price} сум. "
        "Согласны? Ответьте в течение {minutes} мин.",
    ),
}
SUBSTITUTION_BUTTONS = {
    "approve": ("Roziman", "Согласен", "approve"),
    "reject": ("Kerak emas", "\u041d\u0435 нужно", "reject"),
}
SUBSTITUTION_OUTCOMES = {
    "approved": (
        "\u201c{product}\u201d: siz rozilik berdingiz.",
        "\u00ab{product}\u00bb: вы согласились.",
        "the customer approved",
    ),
    "rejected": (
        "\u201c{product}\u201d: siz rad etdingiz, mahsulot buyurtmadan olib tashlandi.",
        "\u00ab{product}\u00bb: вы отказались, товар убран из заказа.",
        "the customer rejected",
    ),
    "expired": (
        "\u201c{product}\u201d: javob vaqti tugadi, mahsulot buyurtmadan olib tashlandi.",
        "\u00ab{product}\u00bb: время ответа истекло, товар убран из заказа.",
        "the answer time ran out",
    ),
    "closed": (
        "\u201c{product}\u201d: do\u2018kon buyurtmani o\u2018zgartirdi, savol yopildi.",
        "\u00ab{product}\u00bb: магазин изменил заказ, вопрос закрыт.",
        "the store cancelled or changed the order first",
    ),
}
SUBSTITUTION_UNITS = {
    "piece": ("dona", "шт"),
    "kg": ("kg", "кг"),
    "l": ("l", "л"),
    "pack": ("pachka", "уп"),
}
SUBSTITUTE_HINT = (
    " Fields: {product}, {substitute}, {qty}, {price}, {minutes}."
    " Write {{ or }} for a literal brace."
)

NOTIFY_STATUS_WORDS = {
    "confirmed": ("Qabul qilindi", "Принят"),
    "picking": ("Yig\u2018ilmoqda", "Собирается"),
    "packed": ("Tayyor", "Собран"),
    "out_for_delivery": ("Yo\u2018lda", "\u0412 пути"),
    "delivered": ("Yetkazildi", "Доставлен"),
    "delivery_failed": ("Yetkazib bo\u2018lmadi", "\u041d\u0435 доставлен"),
    "cancelled": ("Bekor qilindi", "Отменён"),
}

TEMPLATE_HINT = (
    " Fields: {number}, {total}, {status}, {reason}, {shop}. Write {{ or }} for a literal brace."
)


def language(locale: str) -> str:
    return "Uzbek" if locale == "uz" else "Russian"


NOTIFY_ENTRIES = (
    SettingDef(
        "notify.enabled",
        T.BOOL,
        "notifications",
        "Send order status messages",
        "When on, customers get a Telegram message each time their order changes status.",
        default=True,
    ),
    *(
        SettingDef(
            f"notify.{status}_{locale}",
            T.TEXT,
            "notifications",
            f"Message: {status.replace('_', ' ')} ({language(locale)})",
            f"Telegram message sent when an order becomes {status.replace('_', ' ')}, for "
            f"customers using {language(locale)}. At most 3000 characters." + TEMPLATE_HINT,
            default=texts[0 if locale == "uz" else 1],
            format=ORDER_TEMPLATE,
        )
        for status, texts in NOTIFY_TEMPLATES.items()
        for locale in ("uz", "ru")
    ),
    *(
        SettingDef(
            f"notify.word_{status}_{locale}",
            T.STR,
            "notifications",
            f"Status word: {status.replace('_', ' ')} ({language(locale)})",
            f"Word put in place of {{status}} in messages for {language(locale)}-speaking "
            f"customers when an order becomes {status.replace('_', ' ')}.",
            default=words[0 if locale == "uz" else 1],
            format=PLAIN_TEXT,
        )
        for status, words in NOTIFY_STATUS_WORDS.items()
        for locale in ("uz", "ru")
    ),
    *(
        SettingDef(
            f"notify.view_button_{locale}",
            T.STR,
            "notifications",
            f"Open order button ({language(locale)})",
            f"Text of the message button that opens the order in the Mini App, for "
            f"{language(locale)}-speaking customers.",
            default=label,
            format=PLAIN_TEXT,
        )
        for locale, label in (("uz", "Buyurtmani ko\u2018rish"), ("ru", "Посмотреть заказ"))
    ),
    *(
        SettingDef(
            f"notify.cancel_{kind}_{locale}",
            T.STR,
            "notifications",
            f"Cancel order {title} ({language(locale)})",
            f"Text of the {title} in the order confirmed message, for "
            f"{language(locale)}-speaking customers.",
            default=label,
            format=PLAIN_TEXT,
        )
        for kind, title, labels in (
            ("button", "button", ("Bekor qilish", "Отменить")),
            ("yes", "confirm button", ("Ha, bekor qilaman", "Да, отменить")),
            ("no", "keep button", ("Yo\u2018q", "Нет")),
        )
        for locale, label in zip(("uz", "ru"), labels, strict=True)
    ),
    *(
        SettingDef(
            f"notify.{kind}_{locale}",
            T.TEXT,
            "notifications",
            f"Message: {kind} request ({language(locale)})",
            f"Telegram message with approve and reject buttons sent when the picker asks the "
            f"customer about a {kind}, for customers using {language(locale)}. At most 3000 "
            f"characters." + SUBSTITUTE_HINT,
            default=texts[0 if locale == "uz" else 1],
            format=SUBSTITUTE_TEMPLATE,
        )
        for kind, texts in SUBSTITUTION_TEMPLATES.items()
        for locale in ("uz", "ru")
    ),
    *(
        SettingDef(
            f"notify.sub_{decision}_{locale}",
            T.STR,
            "notifications",
            f"Request button: {decision} ({language(locale)})",
            f"Text of the button the customer taps to {texts[2]} a substitute or weight "
            f"request, for {language(locale)}-speaking customers.",
            default=texts[0 if locale == "uz" else 1],
            format=PLAIN_TEXT,
        )
        for decision, texts in SUBSTITUTION_BUTTONS.items()
        for locale in ("uz", "ru")
    ),
    *(
        SettingDef(
            f"notify.sub_outcome_{outcome}_{locale}",
            T.TEXT,
            "notifications",
            f"Request closed: {outcome} ({language(locale)})",
            f"Text that replaces a substitute or weight request message once {texts[2]}, "
            f"for customers using {language(locale)}. Field: {{product}}."
            " Write {{ or }} for a literal brace.",
            default=texts[0 if locale == "uz" else 1],
            format=OUTCOME_TEMPLATE,
        )
        for outcome, texts in SUBSTITUTION_OUTCOMES.items()
        for locale in ("uz", "ru")
    ),
    *(
        SettingDef(
            f"notify.unit_{unit}_{locale}",
            T.STR,
            "notifications",
            f"Unit word: {unit} ({language(locale)})",
            f"Word shown after a quantity sold by {unit} in request messages for "
            f"{language(locale)}-speaking customers.",
            default=words[0 if locale == "uz" else 1],
            format=PLAIN_TEXT,
        )
        for unit, words in SUBSTITUTION_UNITS.items()
        for locale in ("uz", "ru")
    ),
)

PROPOSAL_TEXTS: dict[str, tuple[str, str, str]] = {
    "title": ("Buyurtmangiz", "Ваш заказ", "first line"),
    "subtitle": (
        "Men shunday tushundim. To\u2018g\u2018rimi?",
        "Я понял так. Верно?",
        "second line",
    ),
    "line": ("{qty} · {name} — {total}", "{qty} · {name} — {total}", "item line"),
    "choice": ("{phrase} — qaysi biri?", "{phrase} — какой именно?", "choice question"),
    "unknown": (
        "{phrase} — aniqlanmadi — buyurtma izohiga qo\u2018shiladi",
        "{phrase} — не распознано — добавим в комментарий к заказу",
        "not found line",
    ),
    "delivery": ("Yetkazib berish {fee}", "Доставка {fee}", "delivery fee line"),
    "total": ("Jami {total} so\u2018m", "Итого {total} сум", "total line"),
    "subtotal": ("Mahsulotlar {total} so\u2018m", "Товары {total} сум", "items total line"),
    "address_needed": (
        "Yetkazib berish narxi manzildan keyin hisoblanadi.",
        "Стоимость доставки посчитаем после адреса.",
        "address needed line",
    ),
    "outside": (
        "Afsuski, bu manzilga yetkazib bera olmaymiz.",
        "\u041a сожалению, на этот адрес мы не доставляем.",
        "outside delivery zones line",
    ),
    "more": ("… va yana {count} ta", "… и ещё {count}", "hidden lines count"),
    "total_changed": (
        "Narxlar o\u2018zgardi. Yangi jamini tekshirib, yana bir bor tasdiqlang.",
        "Цены изменились. Проверьте новую сумму и подтвердите ещё раз.",
        "prices changed line",
    ),
    "unavailable": (
        "{name} — hozir sotuvda yo\u2018q",
        "{name} — сейчас нет в продаже",
        "unavailable product line",
    ),
    "below_minimum": (
        "Eng kam buyurtma {total} so\u2018m. Yana mahsulot qo\u2018shing.",
        "Минимальный заказ {total} сум. Добавьте ещё товары.",
        "below minimum line",
    ),
    "out_of_stock": (
        "Ba\u2019zi mahsulotlar yetarli emas. Miqdorni kamaytiring yoki olib tashlang.",
        "Некоторых товаров не хватает. Уменьшите количество или уберите их.",
        "out of stock line",
    ),
    "confirm": ("Tasdiqlash", "Подтвердить", "confirm button"),
    "address": ("Manzil yuborish", "Отправить адрес", "address button"),
    "remove": ("✕ {name}", "✕ {name}", "remove line button"),
    "operator": ("Operator", "Оператор", "operator button"),
    "edit": ("O\u2018zgartirish", "Изменить", "edit button"),
    "cancel": ("Bekor qilish", "Отменить", "cancel button"),
    "open_cart": ("Savatni ochish", "Открыть корзину", "open cart button"),
    "confirmed": (
        "Buyurtma №{number} qabul qilindi. Jami {total} so\u2018m",
        "Заказ №{number} принят. Итого {total} сум",
        "message after confirm",
    ),
    "cancelled": ("Buyurtma bekor qilindi.", "Заказ отменён.", "message after cancel"),
    "expired": (
        "Bu taklifning vaqti tugadi. Yangi ovozli xabar yuboring.",
        "Время этого предложения истекло. Отправьте новое голосовое сообщение.",
        "message after expiry",
    ),
    "edited": (
        "Mahsulotlar savatga qo\u2018shildi. O\u2018zgartirish uchun do\u2018konni oching.",
        "Товары добавлены в корзину. Откройте магазин, чтобы изменить.",
        "message after edit",
    ),
}
PROPOSAL_HINT = (
    " Fields: {qty}, {name}, {total}, {phrase}, {fee}, {count}, {number}."
    " Write {{ or }} for a literal brace."
)

PROPOSAL_ENTRIES = tuple(
    SettingDef(
        f"notify.proposal_{key}_{locale}",
        T.TEXT,
        "notifications",
        f"Voice cart proposal: {title} ({language(locale)})",
        f"Text of the voice cart proposal message ({title}) for customers using "
        f"{language(locale)}." + PROPOSAL_HINT,
        default=uz if locale == "uz" else ru,
        format=PROPOSAL_TEMPLATE,
        fields=frozenset(template_fields(uz) or ()),
    )
    for key, (uz, ru, title) in PROPOSAL_TEXTS.items()
    for locale in ("uz", "ru")
)


COURIER_TEMPLATES = {
    "card": (
        "Buyurtma №{number}\nMijoz: {name}\nTelefon: {phone}\nManzil: {address}\n"
        "Sumkalar: {bags}\n{amount}",
        "\u0417\u0430к\u0430\u0437 №{number}\n\u041aли\u0435нт: {name}\n"
        "\u0422\u0435л\u0435ф\u043eн: {phone}\n\u0410д\u0440\u0435\u0441: {address}\n"
        "П\u0430к\u0435т\u043eв: {bags}\n{amount}",
        "the job card sent to the courier",
    ),
    "collect": (
        "Olish kerak: {amount} so\u2018m",
        "П\u043eл\u0443чить: {amount} \u0441\u0443м",
        "the amount line on a cash order",
    ),
    "outcome_delivered": (
        "Buyurtma №{number} yetkazildi. Rahmat!",
        "\u0417\u0430к\u0430\u0437 №{number} "
        "д\u043e\u0441т\u0430вл\u0435н. \u0421п\u0430\u0441и\u0431\u043e!",
        "the card text after delivery",
    ),
    "outcome_failed": (
        "Buyurtma №{number}: muammo qayd etildi. Operator siz bilan bog\u2018lanadi.",
        "\u0417\u0430к\u0430\u0437 №{number}: "
        "п\u0440\u043e\u0431л\u0435м\u0430 \u0437\u0430пи\u0441\u0430н\u0430. "
        "\u041eп\u0435\u0440\u0430т\u043e\u0440 \u0441вяж\u0435т\u0441я \u0441 в\u0430ми.",
        "the card text after a problem",
    ),
    "outcome_cancelled": (
        "Buyurtma №{number} bekor qilindi.",
        "\u0417\u0430к\u0430\u0437 №{number} \u043eтм\u0435нён.",
        "the card text after the delivery is cancelled",
    ),
    "outcome_reassigned": (
        "Buyurtma №{number} boshqa kuryerga berildi.",
        "\u0417\u0430к\u0430\u0437 №{number} "
        "п\u0435\u0440\u0435д\u0430н "
        "д\u0440\u0443\u0433\u043eм\u0443 к\u0443\u0440ь\u0435\u0440\u0443.",
        "the card text after the order is given to another courier",
    ),
}
COURIER_LABELS = {
    "paid": ("To\u2018langan", "\u041eпл\u0430ч\u0435н\u043e"),
    "button_picked_up": ("Olib ketdim", "\u0417\u0430\u0431\u0440\u0430л"),
    "button_delivered": ("Yetkazdim", "Д\u043e\u0441т\u0430вил"),
    "button_problem": ("Muammo", "П\u0440\u043e\u0431л\u0435м\u0430"),
    "reason_no_answer": ("Javob bermadi", "\u041d\u0435 \u043eтв\u0435ч\u0430\u0435т"),
    "reason_wrong_address": (
        "Manzil noto\u2018g\u2018ri",
        "\u041d\u0435в\u0435\u0440ный \u0430д\u0440\u0435\u0441",
    ),
    "reason_refused": ("Rad etdi", "\u041eтк\u0430\u0437\u0430л\u0441я"),
    "reason_other": ("Boshqa", "Д\u0440\u0443\u0433\u043e\u0435"),
    "button_back": ("Orqaga", "\u041d\u0430\u0437\u0430\u0434"),
}
COURIER_HINT = (
    " Fields: {number}, {name}, {phone}, {address}, {bags}, {amount}."
    " Write {{ or }} for a literal brace."
)

COURIER_ENTRIES = (
    *(
        SettingDef(
            f"courier.{name}_{locale}",
            T.TEXT,
            "notifications",
            f"Courier: {name.replace('_', ' ')} ({language(locale)})",
            f"Telegram text for {texts[2]}, for couriers using {language(locale)}. At most "
            f"3000 characters." + COURIER_HINT,
            default=texts[0 if locale == "uz" else 1],
            format=COURIER_TEMPLATE,
        )
        for name, texts in COURIER_TEMPLATES.items()
        for locale in ("uz", "ru")
    ),
    *(
        SettingDef(
            f"courier.{name}_{locale}",
            T.STR,
            "notifications",
            f"Courier: {name.replace('_', ' ')} ({language(locale)})",
            f"Label on the courier job card ({name.replace('_', ' ')}) for couriers using "
            f"{language(locale)}.",
            default=texts[0 if locale == "uz" else 1],
            format=PLAIN_TEXT,
        )
        for name, texts in COURIER_LABELS.items()
        for locale in ("uz", "ru")
    ),
)

STAFF_ALERT_ENTRIES = (
    SettingDef(
        "orders.staff_alert_enabled",
        T.BOOL,
        "notifications",
        "Alert staff about new orders",
        "When on, operators and pickers with a linked Telegram account get a Telegram message "
        "as soon as a customer places an order.",
        default=True,
    ),
    SettingDef(
        "orders.staff_alert_include_admins",
        T.BOOL,
        "notifications",
        "Also alert owners and admins",
        "When on, owners and admins with a linked Telegram account also get the new-order "
        "message. Turn off to alert only operators and pickers.",
        default=True,
    ),
    *(
        SettingDef(
            f"orders.staff_alert_{locale}",
            T.TEXT,
            "notifications",
            f"New-order staff alert ({language(locale)})",
            f"Telegram message sent to staff using {language(locale)} when a new order arrives."
            " At most 3000 characters. Fields: {number}, {total}, {items}."
            " Write {{ or }} for a literal brace.",
            default=text,
            format=PROPOSAL_TEMPLATE,
            fields=frozenset({"number", "total", "items"}),
        )
        for locale, text in (
            ("uz", "\U0001f6d2 Yangi buyurtma №{number}\n{items} ta mahsulot · {total} so\u2018m"),
            ("ru", "\U0001f6d2 Новый заказ №{number}\n{items} поз. · {total} сум"),
        )
    ),
)

CHAT_ALERT_TEXTS = (
    ("staff", "staff", "a customer", "uz", "Buyurtma №{number}: mijozdan xabar: {text}"),
    ("staff", "staff", "a customer", "ru", "Заказ №{number}: сообщение от клиента: {text}"),
    (
        "customer",
        "the customer",
        "the store",
        "uz",
        "Buyurtma №{number}: do\u2018kondan xabar: {text}",
    ),
    (
        "customer",
        "the customer",
        "the store",
        "ru",
        "Заказ №{number}: сообщение от магазина: {text}",
    ),
)

CHAT_ALERT_ENTRIES = (
    SettingDef(
        "chat.staff_alert_enabled",
        T.BOOL,
        "notifications",
        "Alert staff about chat messages",
        "When on, operators, pickers and the order's courier with a linked Telegram account get "
        "a Telegram message when a customer writes in an order's chat, at most once per order "
        "every 2 minutes.",
        default=True,
    ),
    SettingDef(
        "chat.customer_alert_enabled",
        T.BOOL,
        "notifications",
        "Alert customers about chat messages",
        "When on, a customer with a linked Telegram account gets a Telegram message when the "
        "store writes in their order's chat.",
        default=True,
    ),
    *(
        SettingDef(
            f"chat.{side}_alert_{locale}",
            T.TEXT,
            "notifications",
            f"Chat alert to {reader} ({language(locale)})",
            f"Telegram message sent to {reader} using {language(locale)} when {writer} writes"
            " in an order's chat. At most 3000 characters. Fields: {number}, {text}."
            " Write {{ or }} for a literal brace.",
            default=text,
            format=PROPOSAL_TEMPLATE,
            fields=frozenset({"number", "text"}),
        )
        for side, reader, writer, locale, text in CHAT_ALERT_TEXTS
    ),
)


ENTRIES = (
    SettingDef(
        "chat.enabled",
        T.BOOL,
        "orders",
        "Order chat",
        "When on, a customer and the store can write to each other about an order.",
        default=True,
    ),
    SettingDef(
        "chat.closed_hours",
        T.INT,
        "orders",
        "Order chat stays open, hours",
        "How many hours after an order is delivered or cancelled both sides may still write.",
        default=24,
        min=0,
        max=720,
    ),
    SettingDef(
        "chat.max_per_10_minutes",
        T.INT,
        "orders",
        "Most chat messages in 10 minutes",
        "How many messages one person may send in one order's chat within 10 minutes.",
        default=20,
        min=1,
        max=1000,
    ),
    SettingDef(
        "cart.max_line_qty",
        T.DECIMAL,
        "orders",
        "Largest quantity per cart line",
        "The most a customer can put in the cart for one product, in the product's unit.",
        default=Decimal("100"),
        min=Decimal("0.001"),
        max=Decimal("999999.999"),
    ),
    SettingDef(
        "cart.max_lines",
        T.INT,
        "orders",
        "Most products in one cart",
        "How many different products one cart can hold.",
        default=60,
        min=1,
        max=1000,
    ),
    SettingDef(
        "cart.guest_writes_per_minute",
        T.INT,
        "orders",
        "Guest cart changes per minute per IP",
        "Cart changes allowed from one IP address per minute for visitors who are not signed in.",
        default=120,
        min=1,
        max=10000,
    ),
    SettingDef(
        "store.location_lat",
        T.DECIMAL,
        "store",
        "Store latitude",
        "Latitude of the store. Address maps open centred here when a customer has no pin yet.",
        default=Decimal("40.7821"),
        min=Decimal("-90"),
        max=Decimal("90"),
    ),
    SettingDef(
        "store.location_lng",
        T.DECIMAL,
        "store",
        "Store longitude",
        "Longitude of the store. Address maps open centred here when a customer has no pin yet.",
        default=Decimal("72.3442"),
        min=Decimal("-180"),
        max=Decimal("180"),
    ),
    SettingDef(
        "maps.tile_url",
        T.STR,
        "store",
        "Map tile address",
        "Tile server for customer maps, with {z}, {x} and {y} placeholders.",
        default="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        format=TILE_URL,
    ),
    SettingDef(
        "maps.attribution",
        T.STR,
        "store",
        "Map attribution",
        "Credit line shown on customer maps, as the tile server's licence requires.",
        default="© OpenStreetMap contributors",
        format=PLAIN_TEXT,
    ),
    SettingDef(
        "store.name",
        T.STR,
        "store",
        "Store name",
        "Name shown to customers in the bot, the Mini App and receipts.",
        default="Yetkaz",
    ),
    SettingDef(
        "brand.short_name",
        T.STR,
        "brand",
        "Short name",
        "Name under the home-screen icon, at most 12 characters. Empty uses the store name. "
        "Edited on the Branding page.",
        default="",
        max=12,
        format=PLAIN_TEXT,
    ),
    SettingDef(
        "brand.tagline_uz",
        T.STR,
        "brand",
        "Tagline (Uzbek)",
        "One line under the shop name, in Uzbek, at most 80 characters. "
        "Edited on the Branding page.",
        default="",
        max=80,
        format=PLAIN_TEXT,
    ),
    SettingDef(
        "brand.tagline_ru",
        T.STR,
        "brand",
        "Tagline (Russian)",
        "One line under the shop name, in Russian, at most 80 characters. "
        "Edited on the Branding page.",
        default="",
        max=80,
        format=PLAIN_TEXT,
    ),
    SettingDef(
        "brand.primary_color",
        T.STR,
        "brand",
        "Primary colour",
        "Brand colour as #RRGGBB. It must be dark enough for white button text "
        "(contrast 4.5 or more). Edited on the Branding page.",
        default="#0B6E4F",
        format=BRAND_COLOR,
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
        "payment.transfer_card",
        T.STR,
        "payments",
        "Card for transfer payments",
        "Card number and holder name shown to customers who pay by card-to-card transfer. "
        "Empty hides the transfer option.",
        default="",
    ),
    SettingDef(
        "picking.overweight_pct",
        T.INT,
        "orders",
        "Allowed overweight (%)",
        "A weighed line may be picked up to this percentage above the requested weight"
        " without asking the customer. Heavier weights need the customer's approval.",
        default=10,
        min=0,
        max=100,
    ),
    SettingDef(
        "picking.empty_cancel_reason_uz",
        T.TEXT,
        "orders",
        "Reason for an order with nothing to pack (Uzbek)",
        "Cancel reason shown to customers using Uzbek when a picker closes an order"
        " because none of its products are in the store.",
        default="Buyurtmadagi mahsulotlar do\u2018konda qolmagan.",
    ),
    SettingDef(
        "picking.empty_cancel_reason_ru",
        T.TEXT,
        "orders",
        "Reason for an order with nothing to pack (Russian)",
        "Cancel reason shown to customers using Russian when a picker closes an order"
        " because none of its products are in the store.",
        default="Товаров из заказа нет в наличии.",
    ),
    SettingDef(
        "substitution.timeout_minutes",
        T.INT,
        "orders",
        "Substitution answer timeout (minutes)",
        "How long the customer has to approve a substitute or an overweight line."
        " When the time runs out the line is dropped from the order.",
        default=5,
        min=1,
        max=120,
    ),
    SettingDef(
        "ops.late_minutes",
        T.INT,
        "orders",
        "Late order threshold (minutes)",
        "On the operations board an active order is flagged late when more than this many"
        " minutes have passed since it was placed.",
        default=45,
        min=1,
        max=1440,
    ),
    SettingDef(
        "ops.stuck_minutes",
        T.INT,
        "orders",
        "Stuck order threshold (minutes)",
        "On the operations board a confirmed or packed order is flagged stuck when it has"
        " stayed in that status for more than this many minutes.",
        default=20,
        min=1,
        max=1440,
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
        "delivery.free_from",
        T.INT,
        "delivery",
        "Free delivery from (UZS)",
        "Cart subtotal from which delivery is free when a zone has no own free-from amount."
        " 0 means no free delivery.",
        default=0,
        min=0,
        max=1_000_000_000,
    ),
    SettingDef(
        "delivery.self_delivery_enabled",
        T.BOOL,
        "delivery",
        "Staff deliver orders themselves",
        "When on, an owner, admin, operator, picker or courier can take a packed order and"
        " deliver it without being assigned by an operator.",
        default=True,
    ),
    SettingDef(
        "delivery.picker_can_assign",
        T.BOOL,
        "delivery",
        "Pickers send orders to couriers",
        "When on, a picker can give a packed order to a store courier or an outside driver from"
        " the packing screen. Owners, admins and operators can always do it.",
        default=True,
    ),
    SettingDef(
        "delivery.link_enabled",
        T.BOOL,
        "delivery",
        "Delivery link without login",
        "When on, every courier delivery gets a private link that opens the delivery card and"
        " lets the driver mark it delivered without signing in.",
        default=True,
    ),
    SettingDef(
        "delivery.link_hours",
        T.INT,
        "delivery",
        "Delivery link lifetime (hours)",
        "How many hours a delivery link keeps working after the delivery is assigned.",
        default=48,
        min=1,
        max=720,
    ),
    SettingDef(
        "delivery.yandex_enabled",
        T.BOOL,
        "delivery",
        "Yandex delivery",
        "When on, operators can hand packed orders to Yandex and paste the tracking link.",
        default=True,
    ),
    SettingDef(
        "delivery.yandex_mode",
        T.ENUM,
        "delivery",
        "Yandex delivery mode",
        "manual: operators book Yandex themselves and paste the tracking link."
        " api: the system books, accepts, polls and cancels Yandex claims with the token.",
        default="manual",
        options=("manual", "api"),
    ),
    SettingDef(
        "delivery.yandex_api_url",
        T.STR,
        "delivery",
        "Yandex Delivery API address",
        "Base address of the Yandex Delivery (cargo claims) API: https://b2b.taxi.yandex.net"
        " or the test host https://b2b.taxi.tst.yandex.net. The token is sent only there.",
        default="https://b2b.taxi.yandex.net",
        format=YANDEX_API_URL,
    ),
    SettingDef(
        "delivery.yandex_taxi_class",
        T.ENUM,
        "delivery",
        "Yandex courier class",
        "courier: walking or bike couriers; express: car couriers.",
        default="courier",
        options=("courier", "express"),
    ),
    SettingDef(
        "delivery.yandex_poll_seconds",
        T.INT,
        "delivery",
        "Yandex status check interval",
        "Seconds between status checks of active Yandex deliveries in API mode.",
        default=30,
        min=10,
        max=600,
    ),
    SettingDef(
        "delivery.yandex_pickup_address",
        T.STR,
        "delivery",
        "Yandex pickup address",
        "Store address text sent to Yandex as the pickup point in API mode.",
        default="",
    ),
    SettingDef(
        "delivery.yandex_pickup_email",
        T.STR,
        "delivery",
        "Yandex pickup email",
        "Store contact email sent to Yandex with the pickup point in API mode. Optional.",
        default="",
        format=EMAIL,
    ),
    SettingDef(
        "dispatch.auto_enabled",
        T.BOOL,
        "delivery",
        "Automatic dispatch",
        "When on, packed delivery orders are assigned automatically: a free own courier on"
        " shift first, otherwise Yandex if allowed. Operators can always reassign.",
        default=False,
    ),
    SettingDef(
        "dispatch.own_max_active",
        T.INT,
        "delivery",
        "Orders per courier for automatic dispatch",
        "An own courier counts as free while they carry fewer active deliveries than this.",
        default=1,
        min=1,
        max=5,
    ),
    SettingDef(
        "dispatch.yandex_fallback",
        T.BOOL,
        "delivery",
        "Fall back to Yandex",
        "When no own courier is free, book Yandex automatically (API mode only; prepayment"
        " rules still apply). Orders in Yandex-only zones always go to Yandex, even when"
        " this is off.",
        default=True,
    ),
    SettingDef(
        "dispatch.yandex_after_minutes",
        T.INT,
        "delivery",
        "Wait before Yandex (minutes)",
        "How long a packed order waits for a free own courier before automatic dispatch"
        " books Yandex. Orders in Yandex-only zones go to Yandex at once.",
        default=10,
        min=0,
        max=120,
    ),
    SettingDef(
        "delivery.yandex_cod_allowed",
        T.BOOL,
        "delivery",
        "Cash on delivery with Yandex",
        "When off, orders sent by Yandex must be paid by transfer before they are handed over,"
        " and cash is refused at checkout for Yandex-only zones.",
        default=False,
    ),
    SettingDef(
        "delivery.yandex_tracking_hosts",
        T.STR,
        "delivery",
        "Allowed Yandex tracking hosts",
        "Comma-separated lowercase hostnames (no spaces, schemes or paths) a pasted tracking"
        " link may use; subdomains are allowed.",
        default="yandex.uz,yandex.ru,yandex.com,go.yandex",
        format=HOST_LIST,
    ),
    *(
        SettingDef(
            f"notify.yandex_tracking_{locale}",
            T.TEXT,
            "notifications",
            f"Message: Yandex tracking link ({language(locale)})",
            f"Telegram message with the Yandex tracking link, for customers using"
            f" {language(locale)}. Fields: {{number}}, {{url}}. Write {{{{ or }}}} for a"
            f" literal brace.",
            default=text,
            format=PROPOSAL_TEMPLATE,
            fields=frozenset({"number", "url"}),
        )
        for locale, text in (
            ("uz", "#{number} buyurtmangiz Yandex orqali yuborildi. Kuzatish: {url}"),
            ("ru", "Ваш заказ #{number} передан в Яндекс. Отслеживание: {url}"),
        )
    ),
    SettingDef(
        "inventory.allow_negative",
        T.BOOL,
        "inventory",
        "Allow negative stock",
        "When on, sales and write-offs may take on-hand below zero;"
        " such products are listed under negative on the stock page.",
        default=True,
    ),
    SettingDef(
        "inventory.low_default",
        T.DECIMAL,
        "inventory",
        "Default low-stock threshold",
        "Customers see low stock when available quantity is at or below this,"
        " unless the product has its own threshold.",
        default=Decimal("0"),
        min=Decimal("0"),
        max=Decimal("999999.999"),
    ),
    SettingDef(
        "catalog.show_out_of_stock",
        T.BOOL,
        "inventory",
        "Show out-of-stock products",
        "When on, customers see out-of-stock products after available ones in category"
        " lists; when off, they are hidden from the lists.",
        default=True,
    ),
    SettingDef(
        "catalog.buy_again_days",
        T.INT,
        "orders",
        "Buy-again look-back days",
        "How many days of a customer's past orders count when choosing the products"
        " shown in the buy-again row on the home page.",
        default=180,
        min=1,
        max=3650,
    ),
    SettingDef(
        "catalog.buy_again_count",
        T.INT,
        "orders",
        "Buy-again products shown",
        "How many of a customer's most often ordered products the home page buy-again row shows.",
        default=10,
        min=1,
        max=30,
    ),
    SettingDef(
        "catalog.search_min_similarity",
        T.DECIMAL,
        "inventory",
        "Search typo tolerance",
        "Minimum trigram word similarity (0 to 1) for a customer search to match a product"
        " name or alias that does not contain the typed word. Lower finds more typos.",
        default=Decimal("0.3"),
        min=Decimal("0.05"),
        max=Decimal("1"),
    ),
    SettingDef(
        "catalog.search_max_per_minute",
        T.INT,
        "inventory",
        "Customer searches per minute per IP",
        "Searches allowed from one IP address per minute before the catalog search answers"
        " with too many searches.",
        default=120,
        min=1,
        max=10000,
    ),
    SettingDef(
        "alerts.daily_time",
        T.ENUM,
        "inventory",
        "Daily stock alerts time",
        "Local time (Asia/Tashkent) when the low-stock and expiring-soon lists are built"
        " and the owner summary is sent. Takes effect from the next scheduled run.",
        default="08:00",
        options=tuple(f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)),
    ),
    SettingDef(
        "alerts.expiry_days",
        T.INT,
        "inventory",
        "Expiring-soon window (days)",
        "Stock batches that expire within this many days, or have already expired,"
        " are listed as expiring soon.",
        default=7,
        min=1,
        max=60,
    ),
    SettingDef(
        "alerts.owner_summary",
        T.BOOL,
        "inventory",
        "Send daily summary to owners",
        "When on, every active owner with a linked Telegram account receives the daily"
        " low-stock and expiring-soon summary.",
        default=True,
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
        "auth.register_max_per_ip",
        T.INT,
        "auth",
        "Sign-ups per IP address",
        "Customer sign-up attempts allowed from one IP address inside the sign-up window.",
        default=10,
        min=1,
        max=1000,
    ),
    SettingDef(
        "auth.register_window_minutes",
        T.INT,
        "auth",
        "Sign-up window (minutes)",
        "Period over which customer sign-up attempts per IP address are counted.",
        default=60,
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
    SettingDef(
        "system.job_max_attempts",
        T.INT,
        "system",
        "Job attempts before giving up",
        "How many times a background job is tried before it is marked failed.",
        default=5,
        min=1,
        max=50,
    ),
    SettingDef(
        "system.job_retry_base_seconds",
        T.INT,
        "system",
        "First job retry delay (seconds)",
        "Wait before the first retry of a failed job; each later retry waits twice as long.",
        default=10,
        min=1,
        max=3600,
    ),
    SettingDef(
        "system.job_retry_max_seconds",
        T.INT,
        "system",
        "Longest job retry delay (seconds)",
        "Upper limit for the wait between retries of a failed job.",
        default=3600,
        min=1,
        max=86400,
    ),
    SettingDef(
        "system.worker_poll_seconds",
        T.INT,
        "system",
        "Worker poll interval (seconds)",
        "How often the worker looks for new jobs when the queue is empty and sends a heartbeat.",
        default=2,
        min=1,
        max=60,
    ),
    SettingDef(
        "system.job_lock_timeout_seconds",
        T.INT,
        "system",
        "Job lock timeout (seconds)",
        "A running job whose lock has not been refreshed this long is handed to another worker; "
        "the worker refreshes the lock every poll interval while the job runs.",
        default=600,
        min=30,
        max=86400,
    ),
    secret(
        "system.secret_key",
        "system",
        "SECRET_KEY",
        "Signing key",
        "Key that signs staff sessions. Changing it signs everyone out.",
    ),
    shop_secret(
        "telegram.bot_token",
        "telegram",
        "TELEGRAM_BOT_TOKEN",
        "Bot token",
        "Token from BotFather for the store's Telegram bot.",
    ),
    shop_env_value(
        "telegram.bot_username",
        "telegram",
        "TELEGRAM_BOT_USERNAME",
        "Bot username",
        "Public username of the store's Telegram bot.",
    ),
    SettingDef(
        "telegram.webapp_url",
        T.STR,
        "telegram",
        "Mini App URL",
        "Address the bot's shop button opens. Empty hides the button.",
        default="",
        format=HTTPS_URL,
    ),
    SettingDef(
        "telegram.init_data_max_age_minutes",
        T.INT,
        "telegram",
        "Mini App sign-in lifetime (minutes)",
        "Telegram Mini App sign-in data older than this is refused and the customer must reopen "
        "the Mini App.",
        default=1440,
        min=5,
        max=1440,
    ),
    SettingDef(
        "telegram.signin_max_failures_per_ip",
        T.INT,
        "telegram",
        "Refused Mini App sign-ins per IP address",
        "Refused (invalid or expired) Telegram Mini App sign-ins allowed from one IP address "
        "inside the failure window before that address is blocked. Successful sign-ins are not "
        "counted.",
        default=30,
        min=1,
        max=1000,
    ),
    SettingDef(
        "telegram.signin_failure_window_minutes",
        T.INT,
        "telegram",
        "Mini App sign-in failure window (minutes)",
        "Period over which refused Telegram Mini App sign-ins per IP address are counted.",
        default=15,
        min=1,
        max=1440,
    ),
    SettingDef(
        "voice.operator_claim_minutes",
        T.INT,
        "voice",
        "Operator claim lifetime (minutes)",
        "An operator who opens a voice request holds it for this many minutes; after that "
        "another operator can take it without a takeover.",
        default=10,
        min=1,
        max=240,
    ),
    SettingDef(
        "voice.learn_from_customer_choice",
        T.BOOL,
        "voice",
        "Learn aliases from customer choices",
        "When a customer taps one of the offered products in a voice proposal, the spoken "
        "phrase is learned as an alias for that product.",
        default=True,
    ),
    SettingDef(
        "voice.operator_sound",
        T.BOOL,
        "voice",
        "Sound for new voice requests",
        "The operator console plays a short beep when a new voice request needs an operator.",
        default=True,
    ),
    SettingDef(
        "voice.operator_attention_minutes",
        T.INT,
        "voice",
        "Voice request attention age (minutes)",
        "In the operator console a waiting request turns orange after this many minutes.",
        default=2,
        min=1,
        max=1440,
    ),
    SettingDef(
        "voice.operator_alert_enabled",
        T.BOOL,
        "voice",
        "Alert operators in Telegram",
        "When a voice request needs an operator, active operators with a linked Telegram "
        "account get a short Telegram message.",
        default=True,
    ),
    SettingDef(
        "voice.operator_alert_uz",
        T.TEXT,
        "voice",
        "Operator alert message (Uzbek)",
        "Telegram message sent to operators using Uzbek when a voice request waits for them.",
        default="Yangi ovozli buyurtma operatorni kutmoqda.",
    ),
    SettingDef(
        "voice.operator_alert_ru",
        T.TEXT,
        "voice",
        "Operator alert message (Russian)",
        "Telegram message sent to operators using Russian when a voice request waits for them.",
        default="Новый голосовой заказ ждёт оператора.",
    ),
    SettingDef(
        "voice.operator_dismiss_text_uz",
        T.TEXT,
        "voice",
        "Dismissed request reply (Uzbek)",
        "Telegram reply sent to an Uzbek-speaking customer when an operator dismisses a voice "
        "request as a duplicate or unclear. Spam and called-customer dismissals send nothing.",
        default="Kechirasiz, buyurtmangizni qabul qila olmadik. Iltimos, qaytadan yuboring "
        "yoki bizga qo\u2018ng\u2018iroq qiling.",
    ),
    SettingDef(
        "voice.operator_dismiss_text_ru",
        T.TEXT,
        "voice",
        "Dismissed request reply (Russian)",
        "Telegram reply sent to a Russian-speaking customer when an operator dismisses a voice "
        "request as a duplicate or unclear. Spam and called-customer dismissals send nothing.",
        default="Извините, мы не смогли принять ваш заказ. Пожалуйста, отправьте заказ ещё раз "
        "или позвоните нам.",
    ),
    SettingDef(
        "voice.proposal_ttl_minutes",
        T.INT,
        "voice",
        "Voice cart proposal lifetime (minutes)",
        "An unconfirmed voice cart proposal closes after this many minutes; nothing is ordered.",
        default=120,
        min=5,
        max=1440,
    ),
    SettingDef(
        "voice.merge_minutes",
        T.INT,
        "voice",
        "Add to the open voice list (minutes)",
        "A new voice or text order is added to the customer's open list only when that list "
        "was created or last changed within this many minutes; an older list is closed and a "
        "new one starts. With 0, every order starts a new list.",
        default=10,
        min=0,
        max=240,
    ),
    SettingDef(
        "voice.retention_days",
        T.INT,
        "voice",
        "Keep voice audio (days)",
        "Voice recordings older than this are deleted by the daily retention job."
        " Transcripts and the parsed order stay with the request.",
        default=30,
        min=1,
        max=365,
    ),
    SettingDef(
        "voice.stuck_minutes",
        T.INT,
        "voice",
        "Stuck voice request (minutes)",
        "A voice or text request still waiting for transcription or parsing after this"
        " many minutes is retried once, then handed to an operator.",
        default=10,
        min=2,
        max=120,
    ),
    SettingDef(
        "voice.retention_time",
        T.ENUM,
        "voice",
        "Voice audio cleanup time",
        "Local time (Asia/Tashkent) when old voice recordings are deleted."
        " Takes effect from the next scheduled run.",
        default="03:00",
        options=tuple(f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)),
    ),
    SettingDef(
        "voice.max_seconds",
        T.INT,
        "voice",
        "Longest voice message (seconds)",
        "Voice orders longer than this are refused with a polite request to send a shorter one.",
        default=120,
        min=5,
        max=600,
    ),
    SettingDef(
        "voice.max_bytes",
        T.INT,
        "voice",
        "Largest voice message file (bytes)",
        "Voice message files bigger than this are not downloaded and go to an operator.",
        default=5 * 1024 * 1024,
        min=64 * 1024,
        max=20 * 1024 * 1024,
    ),
    SettingDef(
        "voice.max_per_hour",
        T.INT,
        "voice",
        "Voice messages per customer per hour",
        "A customer who sends more voice orders than this within an hour is asked to wait; "
        "nothing is stored for the refused messages.",
        default=20,
        min=1,
        max=1000,
    ),
    SettingDef(
        "voice.app_enabled",
        T.BOOL,
        "voice",
        "Accept voice orders in the app",
        "When on, signed-in customers can hold the microphone on the home screen of the app "
        "and their recording goes through the same voice pipeline.",
        default=True,
    ),
    SettingDef(
        "voice.text_orders_enabled",
        T.BOOL,
        "voice",
        "Accept typed orders in Telegram",
        "When on, a typed shopping list in the bot goes through the same pipeline as a voice "
        "order and other typed messages reach an operator. When off, typed messages get the "
        "menu reply.",
        default=True,
    ),
    SettingDef(
        "voice.text_min_chars",
        T.INT,
        "voice",
        "Shortest typed order",
        "Typed messages shorter than this many characters get the menu reply instead of "
        "reaching the order pipeline.",
        default=2,
        min=1,
        max=100,
    ),
    SettingDef(
        "voice.text_max_chars",
        T.INT,
        "voice",
        "Longest typed order",
        "Typed messages longer than this many characters are refused politely.",
        default=1000,
        min=10,
        max=4000,
    ),
    SettingDef(
        "voice.operator_help_uz",
        T.TEXT,
        "voice",
        "Message: voice handed to an operator (Uzbek)",
        "Telegram message sent when a voice order cannot be processed automatically, for "
        "customers using Uzbek.",
        default="Ovozli xabaringizni ololmadik. Operatorimiz tez orada yordam beradi.",
    ),
    SettingDef(
        "voice.operator_help_ru",
        T.TEXT,
        "voice",
        "Message: voice handed to an operator (Russian)",
        "Telegram message sent when a voice order cannot be processed automatically, for "
        "customers using Russian.",
        default="Мы не смогли получить ваше голосовое сообщение. Оператор скоро поможет.",
    ),
    SettingDef(
        "voice.not_heard_uz",
        T.TEXT,
        "voice",
        "Message: nothing was heard (Uzbek)",
        "Telegram message sent when a voice message has no recognisable speech, for customers "
        "using Uzbek. No operator is involved.",
        default="Ovozli xabaringizni eshita olmadik. Iltimos, qaytadan aytib yuboring.",
    ),
    SettingDef(
        "voice.not_heard_ru",
        T.TEXT,
        "voice",
        "Message: nothing was heard (Russian)",
        "Telegram message sent when a voice message has no recognisable speech, for customers "
        "using Russian. No operator is involved.",
        default="Мы не расслышали ваше голосовое сообщение. Пожалуйста, скажите ещё раз.",
    ),
    SettingDef(
        "voice.operator_pending_uz",
        T.TEXT,
        "voice",
        "Message: voice order waiting for an operator check (Uzbek)",
        "Telegram message sent when a voice order was understood and an operator will check "
        "it and send the basket, for customers using Uzbek.",
        default="Ovozli buyurtmangizni oldik. Operatorimiz tekshirib, tez orada savatingizni "
        "yuboradi.",
    ),
    SettingDef(
        "voice.operator_pending_ru",
        T.TEXT,
        "voice",
        "Message: voice order waiting for an operator check (Russian)",
        "Telegram message sent when a voice order was understood and an operator will check "
        "it and send the basket, for customers using Russian.",
        default="Мы получили ваш голосовой заказ. Оператор проверит \u0435\u0433\u043e и скоро "
        "пришлёт корзину.",
    ),
    SettingDef(
        "voice.operator_chat_uz",
        T.TEXT,
        "voice",
        "Message: voice question or chat forwarded to an operator (Uzbek)",
        "Telegram message sent when a voice message is a question or chat and goes to an "
        "operator, for customers using Uzbek.",
        default="Xabaringizni oldik. Operatorimiz tez orada javob beradi.",
    ),
    SettingDef(
        "voice.operator_chat_ru",
        T.TEXT,
        "voice",
        "Message: voice question or chat forwarded to an operator (Russian)",
        "Telegram message sent when a voice message is a question or chat and goes to an "
        "operator, for customers using Russian.",
        default="Мы получили ваше сообщение. Оператор скоро ответит.",
    ),
    SettingDef(
        "voice.stt_provider",
        T.ENUM,
        "voice",
        "Speech-to-text provider",
        "Service that turns voice orders into text. With the fake provider, or when the "
        "chosen provider has no API key, every voice order goes to an operator.",
        default="fake",
        options=("fake", "elevenlabs", "aisha"),
    ),
    SettingDef(
        "voice.stt_timeout_seconds",
        T.INT,
        "voice",
        "Speech-to-text timeout (seconds)",
        "How long to wait for the speech-to-text service before retrying later.",
        default=30,
        min=5,
        max=120,
    ),
    SettingDef(
        "voice.elevenlabs_model",
        T.ENUM,
        "voice",
        "ElevenLabs model",
        "ElevenLabs speech-to-text model used for voice orders.",
        default="scribe_v2",
        options=("scribe_v2",),
    ),
    SettingDef(
        "voice.audio_timeout_seconds",
        T.INT,
        "voice",
        "Audio conversion timeout (seconds)",
        "How long converting a voice message for the speech-to-text service may take before "
        "the message goes to an operator.",
        default=20,
        min=5,
        max=120,
    ),
    SettingDef(
        "voice.stt_auto_language",
        T.BOOL,
        "voice",
        "Detect voice language automatically",
        "When on, the speech-to-text service detects the language itself instead of using "
        "the customer's chosen language.",
        default=False,
    ),
    SettingDef(
        "voice.tts_provider",
        T.ENUM,
        "voice",
        "Read-aloud provider",
        "Service that reads the understood order back to the customer in the app. With the "
        "fake provider, or when the chosen provider has no API key, nothing is read aloud.",
        default="fake",
        options=("fake", "elevenlabs"),
    ),
    SettingDef(
        "voice.tts_voice",
        T.STR,
        "voice",
        "Read-aloud voice",
        "ElevenLabs voice id used to read orders aloud.",
        default="JBFqnCBsd6RMkjVDRZzb",
    ),
    SettingDef(
        "voice.tts_model",
        T.ENUM,
        "voice",
        "Read-aloud model",
        "ElevenLabs text-to-speech model used to read orders aloud.",
        default="eleven_v3",
        options=("eleven_v3", "eleven_multilingual_v2"),
    ),
    SettingDef(
        "voice.propose_partial",
        T.BOOL,
        "voice",
        "Show the customer what was understood",
        "When on, a voice or text order with at least one recognised product is shown to the "
        "customer at once, with unclear items marked, instead of waiting for an operator. "
        "The customer can still ask for an operator.",
        default=True,
    ),
    SettingDef(
        "voice.llm_provider",
        T.ENUM,
        "voice",
        "Order parser language model",
        "Language model used when the built-in rule parser cannot read a voice order. With "
        "the fake provider, or when the chosen provider has no API key, only the rule parser "
        "is used.",
        default="fake",
        options=("fake", "anthropic"),
    ),
    SettingDef(
        "voice.llm_model",
        T.ENUM,
        "voice",
        "Order parser model",
        "Anthropic model that turns voice transcripts into order lines.",
        default="claude-opus-5-5",
        options=("claude-opus-5-5",),
    ),
    SettingDef(
        "voice.llm_effort",
        T.ENUM,
        "voice",
        "Order parser effort",
        "How much thinking the language model spends on each voice order. Higher is slower "
        "and costs more.",
        default="low",
        options=("low", "medium", "high"),
    ),
    SettingDef(
        "voice.llm_timeout_seconds",
        T.INT,
        "voice",
        "Order parser timeout (seconds)",
        "How long to wait for the language model before retrying later.",
        default=20,
        min=5,
        max=120,
    ),
    SettingDef(
        "voice.llm_always",
        T.BOOL,
        "voice",
        "Always use the language model",
        "When on, every voice order is read by the language model, which gives cleaner product "
        "phrases; when off, only orders the rule parser cannot read go to it.",
        default=True,
    ),
    SettingDef(
        "voice.match_sure",
        T.DECIMAL,
        "voice",
        "Sure match score",
        "Lowest score (0 to 1) at which the best product for a spoken item is taken without"
        " asking, provided it leads the next product by the sure match gap.",
        default=Decimal("0.80"),
        min=Decimal("0"),
        max=Decimal("1"),
    ),
    SettingDef(
        "voice.match_gap",
        T.DECIMAL,
        "voice",
        "Sure match gap",
        "How far (0 to 1) the best product must lead the second one for a spoken item to be"
        " matched without asking.",
        default=Decimal("0.15"),
        min=Decimal("0"),
        max=Decimal("1"),
    ),
    SettingDef(
        "voice.match_choice_min",
        T.DECIMAL,
        "voice",
        "Choice minimum score",
        "Lowest score (0 to 1) a product needs to be offered as one of the choices for a"
        " spoken item.",
        default=Decimal("0.45"),
        min=Decimal("0"),
        max=Decimal("1"),
    ),
    SettingDef(
        "voice.match_choice_spread",
        T.DECIMAL,
        "voice",
        "Choice closeness",
        "Products scoring within this distance (0 to 1) of the best one count as close; two"
        " or three close products are offered as a choice.",
        default=Decimal("0.15"),
        min=Decimal("0"),
        max=Decimal("1"),
    ),
    SettingDef(
        "voice.auto_threshold",
        T.DECIMAL,
        "voice",
        "Automatic proposal confidence",
        "Lowest request confidence (0 to 1) at which a voice order is sent to the customer as"
        " a cart proposal; below it an operator checks the order first.",
        default=Decimal("0.70"),
        min=Decimal("0"),
        max=Decimal("1"),
    ),
    SettingDef(
        "voice.llm_pick_min",
        T.DECIMAL,
        "voice",
        "Language model pick confidence",
        "Lowest confidence (0 to 1) the language model must report for its product pick to be"
        " offered for a spoken item the catalog search could not match. The customer confirms"
        " the pick unless it also passes the sure confidence and the sure base score.",
        default=Decimal("0.50"),
        min=Decimal("0"),
        max=Decimal("1"),
    ),
    SettingDef(
        "voice.llm_sure_min",
        T.DECIMAL,
        "voice",
        "Language model sure confidence",
        "A language model pick becomes a sure match only when the model reports at least this"
        " confidence (0 to 1) and the product passes the sure base score; otherwise the"
        " customer chooses.",
        default=Decimal("0.85"),
        min=Decimal("0"),
        max=Decimal("1"),
    ),
    SettingDef(
        "voice.llm_sure_base",
        T.DECIMAL,
        "voice",
        "Language model sure base score",
        "A language model pick becomes a sure match only when the catalog search already scored"
        " that product at least this much (0 to 1); otherwise the customer chooses.",
        default=Decimal("0.6"),
        min=Decimal("0"),
        max=Decimal("1"),
    ),
    SettingDef(
        "voice.llm_max_picks",
        T.INT,
        "voice",
        "Language model picks per request",
        "Most spoken items in one voice order the language model is asked to match; the rest"
        " stay unmatched for an operator.",
        default=5,
        min=0,
        max=50,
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
    shop_secret(
        "delivery.yandex_token",
        "delivery",
        "YANDEX_DELIVERY_TOKEN",
        "Yandex Delivery token",
        "Token for booking Yandex couriers.",
    ),
    shop_secret(
        "payments.click_secret_key",
        "payments",
        "CLICK_SECRET_KEY",
        "Click secret key",
        "Secret key that signs Click payment callbacks.",
    ),
    shop_env_value(
        "payments.click_service_id",
        "payments",
        "CLICK_SERVICE_ID",
        "Click service ID",
        "Service ID issued by Click for this store.",
    ),
    shop_env_value(
        "payments.click_merchant_id",
        "payments",
        "CLICK_MERCHANT_ID",
        "Click merchant ID",
        "Merchant ID issued by Click for this store.",
    ),
    SettingDef(
        "payments.click_callbacks_per_minute",
        T.INT,
        "payments",
        "Click callbacks per minute per IP",
        "Prepare or Complete callbacks accepted from one IP address per minute, per endpoint.",
        default=120,
        min=10,
        max=10000,
    ),
    shop_env_value(
        "payments.click_merchant_user_id",
        "payments",
        "CLICK_MERCHANT_USER_ID",
        "Click merchant user ID",
        "Merchant user ID issued by Click for this store.",
    ),
    shop_secret(
        "payments.payme_secret_key",
        "payments",
        "PAYME_SECRET_KEY",
        "Payme secret key",
        "Secret key that authenticates Payme payment callbacks.",
    ),
    shop_env_value(
        "payments.payme_merchant_id",
        "payments",
        "PAYME_MERCHANT_ID",
        "Payme merchant ID",
        "Merchant ID issued by Payme for this store.",
    ),
    shop_env_value(
        "payments.payme_login",
        "payments",
        "PAYME_LOGIN",
        "Payme login",
        "Login Payme sends with each Merchant API call (Basic auth user name).",
    ),
    SettingDef(
        "payments.payme_checkout_url",
        T.ENUM,
        "payments",
        "Payme checkout address",
        "Where customers are sent to pay: https://checkout.paycom.uz, or the sandbox"
        " https://test.paycom.uz.",
        default="https://checkout.paycom.uz",
        options=("https://checkout.paycom.uz", "https://test.paycom.uz"),
    ),
    SettingDef(
        "payments.payme_callbacks_per_minute",
        T.INT,
        "payments",
        "Payme callbacks per minute per IP",
        "Merchant API calls accepted from one IP address per minute.",
        default=120,
        min=10,
        max=10000,
    ),
    SettingDef(
        "pos.return_days",
        T.INT,
        "store",
        "POS return period (days)",
        "How many store days after an in-store sale a cashier may still accept a return.",
        default=14,
        min=0,
        max=365,
    ),
    SettingDef(
        "pos.receipt_header",
        T.STR,
        "store",
        "Receipt header",
        "Text printed at the top of POS receipts, under the store name. At most 500 characters.",
        default="",
        format=PLAIN_TEXT,
    ),
    SettingDef(
        "pos.receipt_footer",
        T.STR,
        "store",
        "Receipt footer",
        "Text printed at the bottom of POS receipts. At most 500 characters.",
        default="",
        format=PLAIN_TEXT,
    ),
    *NOTIFY_ENTRIES,
    *COURIER_ENTRIES,
    *PROPOSAL_ENTRIES,
    *STAFF_ALERT_ENTRIES,
    *CHAT_ALERT_ENTRIES,
)

REGISTRY: dict[str, SettingDef] = {entry.key: entry for entry in ENTRIES}
