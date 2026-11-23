import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from eval.voice.metrics import ExpectedItem

EVAL_DIR = Path(__file__).parent
MANIFEST_PATH = EVAL_DIR / "manifest.json"
REAL_MANIFEST_PATH = EVAL_DIR / "samples" / "real" / "manifest.json"
UNITS = frozenset({"piece", "kg", "l", "pack"})
LANGUAGES = frozenset({"uz", "ru"})
MIME_BY_SUFFIX = {
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".webm": "audio/webm",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
}


class ManifestError(Exception):
    pass


@dataclass(frozen=True)
class Sample:
    id: str
    path: Path
    language: str
    transcript: str
    items: tuple[ExpectedItem, ...]
    notes: str = ""

    @property
    def mime(self) -> str:
        return MIME_BY_SUFFIX[self.path.suffix.lower()]


def parse_item(sample_id: str, raw: dict, products: frozenset[str]) -> ExpectedItem:
    name = raw.get("product")
    if not isinstance(name, str) or name not in products:
        raise ManifestError(f"{sample_id}: unknown product {name!r}")
    unit = raw.get("unit")
    if unit not in UNITS:
        raise ManifestError(f"{sample_id}: bad unit {unit!r} for {name}")
    try:
        qty = Decimal(str(raw.get("qty")))
    except InvalidOperation:
        raise ManifestError(f"{sample_id}: bad qty for {name}") from None
    if not qty.is_finite() or qty <= 0:
        raise ManifestError(f"{sample_id}: bad qty for {name}")
    return ExpectedItem(name, qty.quantize(Decimal("0.001")), unit)


def parse_sample(base: Path, raw: dict, products: frozenset[str]) -> Sample:
    sample_id = raw.get("id")
    if not isinstance(sample_id, str) or not sample_id:
        raise ManifestError("a sample has no id")
    file = raw.get("file")
    if not isinstance(file, str):
        raise ManifestError(f"{sample_id}: no file")
    path = (base / file).resolve()
    if not path.is_file():
        raise ManifestError(f"{sample_id}: missing file {file}")
    if path.suffix.lower() not in MIME_BY_SUFFIX:
        raise ManifestError(f"{sample_id}: unsupported audio type {path.suffix}")
    language = raw.get("language")
    if language not in LANGUAGES:
        raise ManifestError(f"{sample_id}: language must be uz or ru")
    transcript = raw.get("transcript")
    if not isinstance(transcript, str) or not transcript.strip():
        raise ManifestError(f"{sample_id}: no reference transcript")
    items = tuple(parse_item(sample_id, item, products) for item in raw.get("items") or [])
    return Sample(sample_id, path, language, transcript, items, str(raw.get("notes") or ""))


def load_manifest(path: Path, products: frozenset[str]) -> list[Sample]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ManifestError(f"manifest not found: {path}") from None
    except json.JSONDecodeError as error:
        raise ManifestError(f"manifest is not valid JSON: {path}: {error}") from None
    if not isinstance(data, list):
        raise ManifestError(f"manifest must be a list of samples: {path}")
    samples = [parse_sample(path.parent, raw, products) for raw in data]
    ids = [s.id for s in samples]
    if len(ids) != len(set(ids)):
        raise ManifestError(f"duplicate sample ids in {path}")
    return samples
