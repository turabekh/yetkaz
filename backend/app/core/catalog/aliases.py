import logging
from collections.abc import Collection, Iterable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, replace
from typing import Any, Literal, Protocol

from app.core.audit.service import AuditService
from app.core.catalog.entities import AliasSource, Product, ProductAlias
from app.core.catalog.ports import ProductRepo
from app.core.catalog.products import build_search_text
from app.core.catalog.search import APOSTROPHE_VARIANTS, UZ_APOSTROPHE, normalise_search_text
from app.core.clock import Clock
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.ids import new_id
from app.core.voice.parsing import RuleOrderParser

MIN_ALIAS = 2
MAX_ALIAS = 60
MAX_FIXES = 50
MAX_MANUAL_ALIAS = 200
# AI-CONTEXT: capped so noisy fixes cannot bloat search_text; lowest-hits oldest goes first.
MAX_LEARNED_PER_PRODUCT = 30
LOG = logging.getLogger(__name__)
AliasSourceFilter = Literal["manual", "learned"]


class AliasNotFound(NotFound):
    code = "alias.not_found"
    default_message = "Alias not found."


class AliasTaken(Conflict):
    code = "alias.taken"
    default_message = "This product already has this alias."


class AliasInvalid(ValidationFailed):
    code = "alias.invalid"
    default_message = "The alias is not valid."


@dataclass(frozen=True)
class AliasQuery:
    q: str | None = None
    source: AliasSourceFilter | None = None
    product_id: str | None = None
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class AliasListing:
    alias: ProductAlias
    product_name_uz: str
    product_name_ru: str


class AliasRepo(Protocol):
    async def lock(self, store_id: str) -> None: ...

    async def get(self, store_id: str, alias_id: str) -> ProductAlias | None: ...

    async def by_text(self, store_id: str, text: str) -> list[ProductAlias]: ...

    async def texts_for_product(self, store_id: str, product_id: str) -> list[str]: ...

    async def add(self, alias: ProductAlias) -> None: ...

    async def update(self, alias: ProductAlias) -> None: ...

    async def delete(self, store_id: str, alias_ids: Collection[str]) -> None: ...

    async def set_search_text(self, store_id: str, product_id: str, search_text: str) -> None: ...

    async def page(self, store_id: str, query: AliasQuery) -> tuple[list[AliasListing], int]: ...

    async def learned_beyond(self, store_id: str, product_id: str, keep: int) -> list[str]: ...

    def savepoint(self) -> AbstractAsyncContextManager[None]: ...


def has_letter(text: str) -> bool:
    return any(c.isalpha() for c in text)


def learnable_phrase(raw: Any) -> str | None:
    if not isinstance(raw, str) or len(raw) > 400:
        return None
    text = normalise_search_text(raw)
    items = RuleOrderParser().parse_text(text).items
    if len(items) == 1 and items[0].phrase:
        text = normalise_search_text(items[0].phrase)
    if not MIN_ALIAS <= len(text) <= MAX_ALIAS or not has_letter(text):
        return None
    return text


def fix_key(fix: Any) -> str | None:
    if not isinstance(fix, dict) or not isinstance(fix.get("product_id"), str):
        return None
    phrase = fix.get("phrase")
    if not isinstance(phrase, str) or len(phrase) > 400:
        return None
    return f"{normalise_search_text(phrase)}|{fix['product_id']}"


def edited_text(text: str, source: AliasSource) -> str:
    if source == AliasSource.LEARNED:
        return normalise_search_text(text)
    return APOSTROPHE_VARIANTS.sub(UZ_APOSTROPHE, " ".join(text.split()))


def own_name(product: Product, text: str) -> bool:
    return text in (normalise_search_text(product.name_uz), normalise_search_text(product.name_ru))


def alias_snapshot(alias: ProductAlias) -> dict[str, Any]:
    return {
        "text": alias.text,
        "product_id": alias.product_id,
        "source": alias.source.value,
        "hits": alias.hits,
    }


@dataclass
class AliasLearning:
    repo: AliasRepo
    products: ProductRepo
    audit: AuditService
    clock: Clock

    async def rebuild(self, store_id: str, product_ids: Iterable[str]) -> None:
        for product_id in sorted(set(product_ids)):
            product = await self.products.get(store_id, product_id)
            if product is None:
                continue
            texts = await self.repo.texts_for_product(store_id, product_id)
            await self.repo.set_search_text(store_id, product_id, build_search_text(product, texts))

    async def learn(
        self,
        store_id: str,
        fixes: Any,
        actor_id: str | None,
        request_id: str | None = None,
        decrement: bool = True,
    ) -> list[dict[str, str]]:
        if not isinstance(fixes, list) or not fixes:
            return []
        await self.repo.lock(store_id)
        learned: list[dict[str, str]] = []
        touched: set[str] = set()
        now = self.clock.now()
        for fix in fixes[:MAX_FIXES]:
            if not isinstance(fix, dict):
                continue
            product_id = fix.get("product_id")
            text = learnable_phrase(fix.get("phrase"))
            if not isinstance(product_id, str) or text is None:
                continue
            product = await self.products.get(store_id, product_id)
            raw = normalise_search_text(str(fix.get("phrase")))
            if product is None or own_name(product, text) or own_name(product, raw):
                continue
            existing = await self.repo.by_text(store_id, text)
            if not decrement:
                existing = [a for a in existing if a.product_id == product_id]
            mine = next((a for a in existing if a.product_id == product_id), None)
            if mine is not None:
                await self.repo.update(replace(mine, hits=mine.hits + 1, last_used_at=now))
            else:
                await self.repo.add(
                    ProductAlias(
                        id=new_id(),
                        store_id=store_id,
                        product_id=product_id,
                        text=text,
                        source=AliasSource.LEARNED,
                        hits=1,
                        last_used_at=now,
                    )
                )
                touched.add(product_id)
                dropped = await self.repo.learned_beyond(
                    store_id, product_id, MAX_LEARNED_PER_PRODUCT
                )
                if dropped:
                    await self.repo.delete(store_id, dropped)
            for other in existing:
                if other.product_id == product_id or other.source != AliasSource.LEARNED:
                    continue
                if other.hits <= 1:
                    await self.repo.delete(store_id, [other.id])
                    touched.add(other.product_id)
                else:
                    await self.repo.update(replace(other, hits=other.hits - 1))
            learned.append({"phrase": text, "product_id": product_id})
        await self.rebuild(store_id, touched)
        if learned:
            await self.audit.record(
                "alias.learned",
                "voice_request" if request_id else "product_alias",
                request_id,
                after={"aliases": learned},
                store_id=store_id,
                actor_id=actor_id,
            )
        return learned

    async def learn_safely(
        self,
        store_id: str,
        fixes: Any,
        actor_id: str | None,
        request_id: str | None = None,
        decrement: bool = True,
    ) -> list[dict[str, str]]:
        if not isinstance(fixes, list) or not fixes:
            return []
        await self.repo.lock(store_id)
        try:
            async with self.repo.savepoint():
                return await self.learn(store_id, fixes, actor_id, request_id, decrement)
        except AliasTaken:
            LOG.warning("alias learning skipped", extra={"request_id": request_id})
            return []


@dataclass
class AliasAdmin:
    repo: AliasRepo
    products: ProductRepo
    learning: AliasLearning
    audit: AuditService

    async def list(self, store_id: str, query: AliasQuery) -> tuple[list[AliasListing], int]:
        return await self.repo.page(store_id, query)

    async def found(self, store_id: str, alias_id: str) -> ProductAlias:
        alias = await self.repo.get(store_id, alias_id)
        if alias is None:
            raise AliasNotFound()
        return alias

    async def edit(
        self,
        store_id: str,
        alias_id: str,
        text: str | None = None,
        product_id: str | None = None,
        promote: bool = False,
    ) -> ProductAlias:
        await self.repo.lock(store_id)
        alias = await self.found(store_id, alias_id)
        edited = alias
        if text is not None:
            source = AliasSource.MANUAL if promote else alias.source
            cleaned = edited_text(text, source)
            limit = MAX_ALIAS if source == AliasSource.LEARNED else MAX_MANUAL_ALIAS
            if not MIN_ALIAS <= len(cleaned) <= limit or not has_letter(cleaned):
                raise AliasInvalid(fields={"text": "invalid"})
            edited = replace(edited, text=cleaned)
        if product_id is not None and product_id != alias.product_id:
            if await self.products.get(store_id, product_id) is None:
                raise AliasInvalid(fields={"product_id": "not_found"})
            edited = replace(edited, product_id=product_id)
        if promote:
            edited = replace(edited, source=AliasSource.MANUAL)
        if edited == alias:
            return alias
        clash = await self.repo.by_text(store_id, edited.text)
        if any(a.product_id == edited.product_id and a.id != alias.id for a in clash):
            raise AliasTaken(fields={"text": "taken"})
        await self.repo.update(edited)
        await self.learning.rebuild(store_id, {alias.product_id, edited.product_id})
        await self.audit.record(
            "alias.promoted"
            if promote and text is None and product_id is None
            else "alias.updated",
            "product_alias",
            alias.id,
            before=alias_snapshot(alias),
            after=alias_snapshot(edited),
            store_id=store_id,
        )
        return edited

    async def delete(self, store_id: str, alias_id: str) -> None:
        await self.repo.lock(store_id)
        alias = await self.found(store_id, alias_id)
        await self.repo.delete(store_id, [alias.id])
        await self.learning.rebuild(store_id, {alias.product_id})
        await self.audit.record(
            "alias.deleted",
            "product_alias",
            alias.id,
            before=alias_snapshot(alias),
            store_id=store_id,
        )
