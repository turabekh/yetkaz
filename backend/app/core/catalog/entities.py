from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

QUANTITY_PLACES = Decimal("0.001")


class Unit(StrEnum):
    PIECE = "piece"
    KG = "kg"
    LITRE = "l"
    PACK = "pack"


def quantity(value: str | int | Decimal) -> Decimal:
    return Decimal(value).quantize(QUANTITY_PLACES)


@dataclass(frozen=True)
class Category:
    id: str
    store_id: str
    name_uz: str
    name_ru: str
    parent_id: str | None = None
    sort: int = 0


@dataclass(frozen=True)
class Product:
    id: str
    store_id: str
    name_uz: str
    name_ru: str
    unit: Unit
    step: Decimal
    is_weighed: bool
    price: int
    search_text: str
    category_id: str | None = None
    last_cost: int | None = None
    shelf_location: str | None = None
    track_expiry: bool = False
    low_stock_threshold: Decimal | None = None
    active: bool = True


class AliasSource(StrEnum):
    MANUAL = "manual"
    LEARNED = "learned"


@dataclass(frozen=True)
class ProductAlias:
    id: str
    store_id: str
    product_id: str
    text: str
    source: AliasSource = AliasSource.MANUAL
    hits: int = 0


@dataclass(frozen=True)
class ProductBarcode:
    id: str
    store_id: str
    product_id: str
    code: str
