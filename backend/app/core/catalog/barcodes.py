from typing import Any

from app.core.catalog.errors import ProductBarcodeInvalid

MAX_BARCODE = 64
MAX_BARCODES = 50


def is_barcode_char(char: str) -> bool:
    return "!" <= char <= "~"


def normalise_barcode(value: Any, field: str = "code") -> str:
    if not isinstance(value, str):
        raise ProductBarcodeInvalid(fields={field: "invalid"})
    code = value.strip()
    if not 1 <= len(code) <= MAX_BARCODE or not all(is_barcode_char(c) for c in code):
        raise ProductBarcodeInvalid(fields={field: "invalid"})
    return code


def clean_barcodes(values: Any) -> list[str]:
    if not isinstance(values, list | tuple) or len(values) > MAX_BARCODES:
        raise ProductBarcodeInvalid(fields={"barcodes": "invalid"})
    cleaned: list[str] = []
    for value in values:
        code = normalise_barcode(value, "barcodes")
        if code not in cleaned:
            cleaned.append(code)
    return cleaned
