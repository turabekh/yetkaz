from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.core.catalog.customer_search import SearchTerms
from app.core.catalog.entities import Product
from app.core.catalog.search import UZ_APOSTROPHE, normalise_search_text
from app.core.catalog.seeding import DemoCategory, all_demo_products
from app.core.inventory.entities import Availability
from app.core.settings.registry import REGISTRY
from app.core.voice.matching import AliasHit, TrigramHit

EVAL_STORE = "eval"
SIMILARITY_PLACES = Decimal("0.001")


def trigram_sequence(text: str) -> list[str]:
    found: list[str] = []
    for word in "".join(c if c.isalnum() else " " for c in text.lower()).split():
        padded = f"  {word} "
        found.extend(padded[i : i + 3] for i in range(len(padded) - 2))
    return found


def trigrams(text: str) -> set[str]:
    return set(trigram_sequence(text))


def word_similarity(query: str, target: str) -> Decimal:
    wanted = trigrams(query)
    if not wanted:
        return Decimal(0)
    sequence = trigram_sequence(target)
    best = 0
    for start in range(len(sequence)):
        shared: set[str] = set()
        for trigram in sequence[start:]:
            if trigram in wanted:
                shared.add(trigram)
                best = max(best, len(shared))
    return (Decimal(best) / Decimal(len(wanted))).quantize(SIMILARITY_PLACES)


def plain(text: str) -> str:
    return text.replace(UZ_APOSTROPHE, "")


def demo_products(catalog: tuple[DemoCategory, ...]) -> list[Product]:
    return [
        Product(
            id=f"demo-{index:03d}",
            store_id=EVAL_STORE,
            name_uz=demo.name_uz,
            name_ru=demo.name_ru,
            unit=demo.unit,
            step=demo.step,
            is_weighed=demo.is_weighed,
            price=demo.price,
            search_text=normalise_search_text(demo.name_uz, demo.name_ru),
        )
        for index, demo in enumerate(all_demo_products(catalog))
    ]


@dataclass
class MemoryCandidateRepo:
    products: list[Product]

    async def alias_hits(
        self, store_id: str, phrase: str, words: Sequence[str], limit: int
    ) -> list[AliasHit]:
        return []

    async def trigram_hits(
        self, store_id: str, terms: SearchTerms, min_similarity: Decimal, limit: int
    ) -> list[TrigramHit]:
        if not terms.plain:
            return []
        hits: list[TrigramHit] = []
        for product in self.products:
            text = product.search_text
            similarity = max(
                word_similarity(terms.text, text), word_similarity(terms.plain, plain(text))
            )
            contains = any(word in plain(text) for word in terms.words)
            if contains or similarity >= min_similarity:
                hits.append(TrigramHit(product, similarity))
        hits.sort(key=lambda h: (-h.similarity, h.product.name_uz, h.product.id))
        return hits[:limit]

    async def purchase_counts(
        self,
        store_id: str,
        customer_id: str,
        since: datetime,
        excluded_status: str,
        product_ids: Collection[str],
    ) -> dict[str, int]:
        return {}


class AllInStock:
    async def availability_for(
        self, store_id: str, product_ids: Collection[str]
    ) -> dict[str, Availability]:
        return dict.fromkeys(product_ids, Availability.IN)


class RegistryDefaults:
    async def get(self, key: str, store_id: str | None = None) -> Any:
        return REGISTRY[key].default
