import re

UZ_APOSTROPHE = chr(0x02BB)
APOSTROPHE_CODEPOINTS = (0x27, 0x60, 0xB4, 0x2018, 0x2019, 0x02BC, 0x02BB)
APOSTROPHE_VARIANTS = re.compile(
    "[" + "".join(re.escape(chr(code)) for code in APOSTROPHE_CODEPOINTS) + "]"
)
SPACES = re.compile(r"\s+")


def normalise_search_text(*parts: str | None) -> str:
    joined = " ".join(part for part in parts if part)
    unified = APOSTROPHE_VARIANTS.sub(UZ_APOSTROPHE, joined.lower())
    return SPACES.sub(" ", unified).strip()
