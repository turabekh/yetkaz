import re

from app.core.accounts.errors import PhoneInvalid

COUNTRY_CODE = "998"
NATIONAL_DIGITS = 9
SEPARATORS = re.compile(r"[\s\-().]")
NATIONAL_PATTERN = re.compile(r"[1-9][0-9]{8}")


def normalise_phone(raw: str) -> str:
    text = SEPARATORS.sub("", raw.strip())
    if len(text) > 20:
        raise PhoneInvalid()
    if text.startswith("00" + COUNTRY_CODE):
        text = "+" + text[2:]
    elif len(text) == NATIONAL_DIGITS + 1 and text.startswith("0"):
        text = text[1:]
    if text.startswith("+"):
        if not text.startswith("+" + COUNTRY_CODE):
            raise PhoneInvalid()
        national = text[1 + len(COUNTRY_CODE) :]
    elif len(text) == len(COUNTRY_CODE) + NATIONAL_DIGITS and text.startswith(COUNTRY_CODE):
        national = text[len(COUNTRY_CODE) :]
    else:
        national = text
    if not NATIONAL_PATTERN.fullmatch(national):
        raise PhoneInvalid()
    return f"+{COUNTRY_CODE}{national}"


def mask_phone(phone: str) -> str:
    if len(phone) < 8:
        return "***"
    return phone[:6] + "*" * (len(phone) - 8) + phone[-2:]
