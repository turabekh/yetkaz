import re

from app.core.catalog.search import normalise_search_text

ACKNOWLEDGEMENT_WORDS: tuple[str, ...] = (
    "ha",
    "ok",
    "okey",
    "xo\u2018p",
    "rahmat",
    "raxmat",
    "spasibo",
    "спасибо",
    "да",
    "ок",
    "хорошо",
)

NOT_WORD = re.compile("[^\\w\u2018']+")
WORD_CHAR = re.compile(r"[^\W_]")


def _bare(text: str) -> str:
    return NOT_WORD.sub(" ", normalise_search_text(text)).strip()


ACKNOWLEDGEMENTS = frozenset(_bare(word) for word in ACKNOWLEDGEMENT_WORDS)


def is_acknowledgement(text: str) -> bool:
    if not WORD_CHAR.search(text):
        return bool(text.strip())
    return _bare(text) in ACKNOWLEDGEMENTS
