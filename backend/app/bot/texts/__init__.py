import json
from pathlib import Path

HERE = Path(__file__).parent
LOCALES = ("uz", "ru")
CATALOGUES: dict[str, dict[str, str]] = {
    locale: json.loads((HERE / f"{locale}.json").read_text(encoding="utf-8")) for locale in LOCALES
}
DEFAULT_LOCALE = "uz"


def t(locale: str | None, key: str) -> str:
    return CATALOGUES.get(locale or DEFAULT_LOCALE, CATALOGUES[DEFAULT_LOCALE])[key]


def menu_labels(key: str) -> set[str]:
    return {catalogue[key] for catalogue in CATALOGUES.values()}
