import re

KEY_PART = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
MAX_KEY_PARTS = 8


class InvalidStorageKey(ValueError):
    pass


def check_key(key: str) -> list[str]:
    parts = key.split("/")
    if not 1 <= len(parts) <= MAX_KEY_PARTS:
        raise InvalidStorageKey(key)
    for part in parts:
        if not KEY_PART.match(part) or ".." in part:
            raise InvalidStorageKey(key)
    return parts
