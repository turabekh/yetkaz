from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Protocol

from app.core.accounts.entities import ThrottleLimits
from app.core.accounts.ports import LoginThrottle
from app.core.catalog.entities import Product
from app.core.catalog.errors import CatalogSearchQueryTooLong, CatalogTooManySearches
from app.core.catalog.search import UZ_APOSTROPHE, normalise_search_text
from app.core.catalog.storefront import ProductCard, StorefrontService
from app.core.clock import Clock
from app.core.inventory.ports import SettingsReader

SEARCH_DEFAULT_LIMIT = 20
SEARCH_MAX_LIMIT = 30
SEARCH_MIN_CHARS = 2
SEARCH_MAX_CHARS = 100
SEARCH_THROTTLE_PREFIX = "catalog-search-ip:"
UNKNOWN_IP = "unknown"
MIN_WORD_CHARS = 2


@dataclass(frozen=True)
class SearchTerms:
    text: str
    plain: str
    words: tuple[str, ...]


@dataclass(frozen=True)
class SearchResult:
    query: str
    items: list[ProductCard]


class SearchRepo(Protocol):
    async def search(
        self,
        store_id: str,
        terms: SearchTerms,
        min_similarity: Decimal,
        low_default: Decimal,
        include_out: bool,
        limit: int,
    ) -> list[Product]: ...


def search_terms(query: str) -> SearchTerms:
    text = normalise_search_text(query)
    plain = text.replace(UZ_APOSTROPHE, "")
    words = tuple(dict.fromkeys(w for w in plain.split(" ") if len(w) >= MIN_WORD_CHARS))
    return SearchTerms(text, plain, words)


@dataclass
class CustomerSearch:
    storefront: StorefrontService
    repo: SearchRepo
    settings: SettingsReader
    throttle: LoginThrottle
    clock: Clock

    async def search(
        self, query: str, limit: int = SEARCH_DEFAULT_LIMIT, ip: str | None = None
    ) -> SearchResult:
        store_id = await self.storefront.store_id()
        await self.count_search(store_id, SEARCH_THROTTLE_PREFIX + (ip or UNKNOWN_IP))
        include_out = bool(await self.settings.get("catalog.show_out_of_stock", store_id))
        return await self.run(store_id, query, limit, include_out)

    async def staff_search(
        self, store_id: str, query: str, limit: int, throttle_key: str
    ) -> SearchResult:
        await self.count_search(store_id, throttle_key)
        return await self.run(store_id, query, limit, True)

    async def staff_cards(self, store_id: str, product_ids: list[str]) -> dict[str, ProductCard]:
        products = []
        for product_id in dict.fromkeys(product_ids):
            product = await self.storefront.products.get(store_id, product_id)
            if product is not None:
                products.append(product)
        return {c.product.id: c for c in await self.storefront.cards(store_id, products)}

    async def run(self, store_id: str, query: str, limit: int, include_out: bool) -> SearchResult:
        terms = search_terms(query)
        if len(terms.text) > SEARCH_MAX_CHARS:
            raise CatalogSearchQueryTooLong(fields={"q": "too_long"})
        if sum(ch.isalnum() for ch in terms.plain) < SEARCH_MIN_CHARS:
            return SearchResult(terms.text, [])
        limit = max(1, min(limit, SEARCH_MAX_LIMIT))
        min_similarity = Decimal(await self.settings.get("catalog.search_min_similarity", store_id))
        low_default = Decimal(await self.settings.get("inventory.low_default", store_id))
        products = await self.repo.search(
            store_id, terms, min_similarity, low_default, include_out, limit
        )
        return SearchResult(terms.text, await self.storefront.cards(store_id, products))

    async def count_search(self, store_id: str, key: str) -> None:
        limit = int(await self.settings.get("catalog.search_max_per_minute", store_id))
        window = timedelta(minutes=1)
        limits = ThrottleLimits(max_per_username=limit, max_per_ip=limit, window=window)
        now = self.clock.now()
        if await self.throttle.blocked(key, None, now, limits):
            raise CatalogTooManySearches()
        await self.throttle.record_failure(key, None, now)
