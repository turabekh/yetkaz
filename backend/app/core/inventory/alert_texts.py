from decimal import Decimal

TEXTS: dict[str, dict[str, str]] = {
    "uz": {
        "title": "Kunlik ombor hisoboti",
        "low": "Kam qoldi: {count}",
        "expiring": "Muddati yaqin: {count}",
        "low_line": "- {name}: {available}",
        "expiring_line": "- {name}: {qty}, {expiry_date}",
        "more": "… va yana {count} ta",
    },
    "ru": {
        "title": "Ежедневный отчёт по складу",
        "low": "Заканчивается: {count}",
        "expiring": "Скоро истекает срок: {count}",
        "low_line": "- {name}: {available}",
        "expiring_line": "- {name}: {qty}, {expiry_date}",
        "more": "… и ещё {count}",
    },
}

UNIT_WORDS: dict[str, dict[str, str]] = {
    "uz": {"kg": "kg", "l": "l"},
    "ru": {"kg": "кг", "l": "л"},
}

DEFAULT_LOCALE = "uz"


def texts_for(locale: str) -> dict[str, str]:
    return TEXTS.get(locale, TEXTS[DEFAULT_LOCALE])


def plain_number(value: Decimal) -> str:
    text = f"{value:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def format_qty(locale: str, value: Decimal, unit: str) -> str:
    words = UNIT_WORDS.get(locale, UNIT_WORDS[DEFAULT_LOCALE])
    number = plain_number(value)
    if unit not in words:
        return number
    return f"{number.replace('.', ',')} {words[unit]}"
