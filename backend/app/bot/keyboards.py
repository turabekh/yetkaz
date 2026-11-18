from app.bot.texts import CATALOGUES, t
from app.core.messaging.ports import Button, Keyboard
from app.core.settings.entities import is_https_url


def main_menu(locale: str | None, webapp_url: str) -> Keyboard:
    rows: list[tuple[Button, ...]] = []
    if is_https_url(webapp_url):
        rows.append((Button(t(locale, "menu_shop"), webapp_url=webapp_url),))
    rows.append(
        (
            Button(t(locale, "menu_send_address"), request_location=True),
            Button(t(locale, "menu_addresses")),
        )
    )
    rows.append((Button(t(locale, "menu_orders")), Button(t(locale, "menu_help"))))
    rows.append((Button(t(locale, "menu_language")),))
    return Keyboard(tuple(rows))


def address_landmark_keyboard(locale: str | None) -> Keyboard:
    return Keyboard(((Button(t(locale, "address_cancel")),),))


def address_phone_keyboard(locale: str | None) -> Keyboard:
    return Keyboard(
        (
            (Button(t(locale, "address_share_phone"), request_contact=True),),
            (Button(t(locale, "address_cancel")),),
        )
    )


def language_picker(choices: list[tuple[str, str]]) -> Keyboard:
    return Keyboard(
        tuple(
            (Button(CATALOGUES[locale]["language_name"], callback=data),)
            for locale, data in choices
        ),
        inline=True,
    )
