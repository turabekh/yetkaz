from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.audit.service import AuditService
from app.core.catalog.categories import Tree
from app.core.catalog.entities import AliasSource, Product, ProductAlias, Unit, quantity
from app.core.catalog.errors import (
    ProductAliasInvalid,
    ProductCategoryNotFound,
    ProductFieldInvalid,
    ProductNameInvalid,
    ProductNameTaken,
    ProductNotFound,
    ProductPriceInvalid,
    ProductShelfInvalid,
    ProductStepInvalid,
    ProductThresholdInvalid,
    ProductUnitInvalid,
    ProductWeighedUnit,
)
from app.core.catalog.ports import CategoryRepo, ProductAliasRepo, ProductQuery, ProductRepo
from app.core.catalog.search import normalise_search_text
from app.core.ids import new_id

MAX_PRODUCT_NAME = 200
MAX_SHELF_LOCATION = 64
MAX_ALIAS = 200
MAX_ALIASES = 50
MAX_PRICE = 2**53 - 1
MAX_QUANTITY = Decimal("999999999.999")
MAX_PAGE = 100
WEIGHED_UNITS = frozenset({Unit.KG, Unit.LITRE})
REQUIRED_ON_CREATE = ("name_uz", "name_ru", "unit", "price")
EDITABLE = frozenset(
    {
        "name_uz",
        "name_ru",
        "unit",
        "step",
        "is_weighed",
        "price",
        "category_id",
        "shelf_location",
        "track_expiry",
        "low_stock_threshold",
        "active",
    }
)
BOOLEAN_FIELDS = ("is_weighed", "track_expiry", "active")


@dataclass(frozen=True)
class ProductDetail:
    product: Product
    aliases: list[ProductAlias]


@dataclass(frozen=True)
class ProductPage:
    items: list[Product]
    total: int


def clean_product_name(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ProductNameInvalid(fields={field: "invalid"})
    name = " ".join(value.split())
    if not 1 <= len(name) <= MAX_PRODUCT_NAME:
        raise ProductNameInvalid(fields={field: "invalid"})
    return name


def clean_unit(value: Any) -> Unit:
    try:
        return Unit(value)
    except ValueError as exc:
        raise ProductUnitInvalid(fields={"unit": "invalid"}) from exc


def clean_quantity(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | str | Decimal):
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    if not number.is_finite() or number.as_tuple().exponent < -3 or number > MAX_QUANTITY:
        return None
    return quantity(number)


def clean_step(value: Any) -> Decimal:
    step = clean_quantity(value)
    if step is None or step <= 0:
        raise ProductStepInvalid(fields={"step": "invalid"})
    return step


def clean_threshold(value: Any) -> Decimal | None:
    if value is None:
        return None
    threshold = clean_quantity(value)
    if threshold is None or threshold < 0:
        raise ProductThresholdInvalid(fields={"low_stock_threshold": "invalid"})
    return threshold


def clean_price(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_PRICE:
        raise ProductPriceInvalid(fields={"price": "invalid"})
    return value


def clean_shelf(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ProductShelfInvalid(fields={"shelf_location": "invalid"})
    shelf = " ".join(value.split())
    if len(shelf) > MAX_SHELF_LOCATION:
        raise ProductShelfInvalid(fields={"shelf_location": "invalid"})
    return shelf or None


def clean_aliases(values: Any) -> list[str]:
    if not isinstance(values, list | tuple) or len(values) > MAX_ALIASES:
        raise ProductAliasInvalid(fields={"aliases": "invalid"})
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            raise ProductAliasInvalid(fields={"aliases": "invalid"})
        text = " ".join(value.split())
        if not 1 <= len(text) <= MAX_ALIAS:
            raise ProductAliasInvalid(fields={"aliases": "invalid"})
        key = alias_key(text)
        if key not in seen:
            seen.add(key)
            cleaned.append(text)
    return cleaned


def alias_key(text: str) -> str:
    return normalise_search_text(text)


def product_snapshot(product: Product) -> dict:
    return {
        "name_uz": product.name_uz,
        "name_ru": product.name_ru,
        "unit": product.unit.value,
        "step": str(product.step),
        "is_weighed": product.is_weighed,
        "price": product.price,
        "category_id": product.category_id,
        "shelf_location": product.shelf_location,
        "track_expiry": product.track_expiry,
        "low_stock_threshold": (
            None if product.low_stock_threshold is None else str(product.low_stock_threshold)
        ),
        "active": product.active,
    }


def build_search_text(product: Product, alias_texts: Sequence[str]) -> str:
    return normalise_search_text(product.name_uz, product.name_ru, *alias_texts)


def query_words(text: str | None) -> list[str]:
    return normalise_search_text(text).split() if text else []


@dataclass
class ProductService:
    products: ProductRepo
    aliases: ProductAliasRepo
    categories: CategoryRepo
    audit: AuditService

    async def get(self, store_id: str, product_id: str) -> ProductDetail:
        product = await self.products.get(store_id, product_id)
        if product is None:
            raise ProductNotFound()
        return ProductDetail(product, await self.aliases.list_for_product(store_id, product_id))

    async def list(
        self,
        store_id: str,
        query: str | None = None,
        category_id: str | None = None,
        status: str = "all",
        limit: int = 50,
        offset: int = 0,
    ) -> ProductPage:
        category_ids = None
        if category_id is not None:
            tree = Tree(await self.categories.list_for_store(store_id))
            category_ids = {category_id} | {
                c
                for c in tree.by_id
                if category_id in tree.by_id and tree.is_within(c, category_id)
            }
        items, total = await self.products.search(
            store_id,
            ProductQuery(
                words=query_words(query),
                category_ids=category_ids,
                status=status if status in ("active", "inactive") else "all",
                limit=max(1, min(limit, MAX_PAGE)),
                offset=max(0, offset),
            ),
        )
        return ProductPage(items, total)

    async def create(self, store_id: str, data: Mapping[str, Any]) -> ProductDetail:
        missing = {f: "required" for f in REQUIRED_ON_CREATE if data.get(f) is None}
        if missing:
            raise ProductFieldInvalid(fields=missing)
        draft = Product(
            id=new_id(),
            store_id=store_id,
            name_uz="",
            name_ru="",
            unit=Unit.PIECE,
            step=quantity(1),
            is_weighed=False,
            price=0,
            search_text="",
        )
        product = await self.apply(draft, {k: v for k, v in data.items() if k in EDITABLE})
        alias_texts = clean_aliases(data.get("aliases") or [])
        product = replace(product, search_text=build_search_text(product, alias_texts))
        await self.products.add(product)
        aliases = [
            ProductAlias(id=new_id(), store_id=store_id, product_id=product.id, text=text)
            for text in alias_texts
        ]
        for alias in aliases:
            await self.aliases.add(alias)
        await self.audit.record(
            "product.create",
            "product",
            product.id,
            after={**product_snapshot(product), "aliases": alias_texts},
            store_id=store_id,
        )
        return ProductDetail(product, aliases)

    async def update(
        self, store_id: str, product_id: str, changes: Mapping[str, Any]
    ) -> ProductDetail:
        current = await self.products.get(store_id, product_id)
        if current is None:
            raise ProductNotFound()
        existing = await self.aliases.list_for_product(store_id, product_id)
        edited = await self.apply(current, {k: v for k, v in changes.items() if k in EDITABLE})
        manual = [a for a in existing if a.source == AliasSource.MANUAL]
        learned = [a for a in existing if a.source == AliasSource.LEARNED]
        kept, removed, added = manual, [], []
        if "aliases" in changes:
            wanted = clean_aliases(changes["aliases"] or [])
            taken = {alias_key(a.text) for a in learned}
            wanted = [t for t in wanted if alias_key(t) not in taken]
            by_key = {alias_key(a.text): a for a in manual}
            kept = [by_key[alias_key(t)] for t in wanted if alias_key(t) in by_key]
            removed = [a for a in manual if a not in kept]
            added = [
                ProductAlias(id=new_id(), store_id=store_id, product_id=product_id, text=t)
                for t in wanted
                if alias_key(t) not in by_key
            ]
        final_aliases = [*kept, *added, *learned]
        edited = replace(
            edited, search_text=build_search_text(edited, [a.text for a in final_aliases])
        )
        before, after = product_snapshot(current), product_snapshot(edited)
        changed = [k for k in after if before[k] != after[k]]
        alias_change = bool(removed or added)
        if not changed and not alias_change and edited.search_text == current.search_text:
            return ProductDetail(current, existing)
        await self.products.update(edited)
        if removed:
            await self.aliases.delete(store_id, [a.id for a in removed])
        for alias in added:
            await self.aliases.add(alias)
        audit_before = {k: before[k] for k in changed}
        audit_after = {k: after[k] for k in changed}
        if alias_change:
            audit_before["aliases"] = [a.text for a in manual]
            audit_after["aliases"] = [a.text for a in [*kept, *added]]
        if audit_after:
            await self.audit.record(
                "product.update",
                "product",
                product_id,
                before=audit_before,
                after=audit_after,
                store_id=store_id,
            )
        if "price" in changed:
            await self.audit.record(
                "product.price",
                "product",
                product_id,
                before={"price": current.price},
                after={"price": edited.price},
                store_id=store_id,
            )
        return ProductDetail(edited, final_aliases)

    async def apply(self, product: Product, data: Mapping[str, Any]) -> Product:
        for field in BOOLEAN_FIELDS:
            if field in data and not isinstance(data[field], bool):
                raise ProductFieldInvalid(fields={field: "invalid"})
        if "step" in data and data["step"] is None:
            raise ProductStepInvalid(fields={"step": "invalid"})
        values: dict[str, Any] = {}
        if "name_uz" in data:
            values["name_uz"] = clean_product_name(data["name_uz"], "name_uz")
        if "name_ru" in data:
            values["name_ru"] = clean_product_name(data["name_ru"], "name_ru")
        if "unit" in data:
            values["unit"] = clean_unit(data["unit"])
        if "step" in data:
            values["step"] = clean_step(data["step"])
        if "price" in data:
            values["price"] = clean_price(data["price"])
        if "low_stock_threshold" in data:
            values["low_stock_threshold"] = clean_threshold(data["low_stock_threshold"])
        if "shelf_location" in data:
            values["shelf_location"] = clean_shelf(data["shelf_location"])
        for field in BOOLEAN_FIELDS:
            if field in data:
                values[field] = data[field]
        if "category_id" in data:
            values["category_id"] = data["category_id"]
        result = replace(product, **values)
        if result.is_weighed and result.unit not in WEIGHED_UNITS:
            raise ProductWeighedUnit(fields={"is_weighed": "invalid"})
        moved = result.category_id is not None and result.category_id != product.category_id
        if moved and await self.categories.get(product.store_id, result.category_id) is None:
            raise ProductCategoryNotFound(fields={"category_id": "not_found"})
        if result.name_uz != product.name_uz:
            clash = await self.products.find_by_name(product.store_id, result.name_uz)
            if clash is not None and clash.id != product.id:
                raise ProductNameTaken(fields={"name_uz": "taken"})
        return result
