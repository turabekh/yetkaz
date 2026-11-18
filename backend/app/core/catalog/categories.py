from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.core.audit.service import AuditService
from app.core.catalog.entities import Category
from app.core.catalog.errors import (
    CategoryCycle,
    CategoryHasChildren,
    CategoryHasProducts,
    CategoryNameInvalid,
    CategoryNameTaken,
    CategoryNotFound,
    CategoryReorderMismatch,
    CategoryTooDeep,
)
from app.core.catalog.ports import CategoryRepo
from app.core.ids import new_id

MAX_CATEGORY_DEPTH = 3
MAX_CATEGORY_NAME = 200


@dataclass(frozen=True)
class CategoryListing:
    category: Category
    product_count: int


def clean_name(value: str, field: str) -> str:
    name = " ".join(value.split())
    if not 1 <= len(name) <= MAX_CATEGORY_NAME:
        raise CategoryNameInvalid(fields={field: "invalid"})
    return name


def category_snapshot(category: Category) -> dict:
    return {
        "name_uz": category.name_uz,
        "name_ru": category.name_ru,
        "parent_id": category.parent_id,
        "sort": category.sort,
    }


class Tree:
    def __init__(self, categories: Sequence[Category]) -> None:
        self.by_id = {c.id: c for c in categories}

    def get(self, category_id: str) -> Category:
        found = self.by_id.get(category_id)
        if found is None:
            raise CategoryNotFound()
        return found

    def children(self, parent_id: str | None) -> list[Category]:
        found = [c for c in self.by_id.values() if c.parent_id == parent_id]
        return sorted(found, key=lambda c: (c.sort, c.id))

    def depth(self, category_id: str | None) -> int:
        level = 0
        while category_id is not None:
            level += 1
            category_id = self.by_id[category_id].parent_id
        return level

    def height(self, category_id: str) -> int:
        below = [self.height(c.id) for c in self.children(category_id)]
        return 1 + max(below, default=0)

    def is_within(self, category_id: str | None, root_id: str) -> bool:
        while category_id is not None:
            if category_id == root_id:
                return True
            category_id = self.by_id[category_id].parent_id
        return False

    def next_sort(self, parent_id: str | None) -> int:
        return max((c.sort for c in self.children(parent_id)), default=-1) + 1

    def name_taken(self, parent_id: str | None, name_uz: str, except_id: str | None) -> bool:
        wanted = name_uz.casefold()
        return any(
            c.name_uz.casefold() == wanted and c.id != except_id for c in self.children(parent_id)
        )


@dataclass
class CategoryService:
    categories: CategoryRepo
    audit: AuditService

    async def tree(self, store_id: str) -> Tree:
        return Tree(await self.categories.list_for_store(store_id))

    async def list_tree(self, store_id: str) -> list[CategoryListing]:
        tree = await self.tree(store_id)
        counts = await self.categories.product_counts(store_id)
        ordered: list[CategoryListing] = []

        def walk(parent_id: str | None) -> None:
            for child in tree.children(parent_id):
                ordered.append(CategoryListing(child, counts.get(child.id, 0)))
                walk(child.id)

        walk(None)
        return ordered

    async def create(
        self, store_id: str, name_uz: str, name_ru: str, parent_id: str | None = None
    ) -> Category:
        uz = clean_name(name_uz, "name_uz")
        ru = clean_name(name_ru, "name_ru")
        tree = await self.tree(store_id)
        if parent_id is not None:
            tree.get(parent_id)
        if tree.depth(parent_id) + 1 > MAX_CATEGORY_DEPTH:
            raise CategoryTooDeep()
        if tree.name_taken(parent_id, uz, None):
            raise CategoryNameTaken(fields={"name_uz": "taken"})
        category = Category(
            id=new_id(),
            store_id=store_id,
            name_uz=uz,
            name_ru=ru,
            parent_id=parent_id,
            sort=tree.next_sort(parent_id),
        )
        await self.categories.add(category)
        await self.audit.record(
            "category.create",
            "category",
            category.id,
            after=category_snapshot(category),
            store_id=store_id,
        )
        return category

    async def update(self, store_id: str, category_id: str, name_uz: str, name_ru: str) -> Category:
        uz = clean_name(name_uz, "name_uz")
        ru = clean_name(name_ru, "name_ru")
        tree = await self.tree(store_id)
        current = tree.get(category_id)
        if (current.name_uz, current.name_ru) == (uz, ru):
            return current
        if tree.name_taken(current.parent_id, uz, current.id):
            raise CategoryNameTaken(fields={"name_uz": "taken"})
        renamed = replace(current, name_uz=uz, name_ru=ru)
        await self.categories.update(renamed)
        await self.record("category.update", current, renamed)
        return renamed

    async def move(self, store_id: str, category_id: str, parent_id: str | None) -> Category:
        tree = await self.tree(store_id)
        current = tree.get(category_id)
        if parent_id is not None:
            tree.get(parent_id)
        if current.parent_id == parent_id:
            return current
        if tree.is_within(parent_id, current.id):
            raise CategoryCycle()
        if tree.depth(parent_id) + tree.height(current.id) > MAX_CATEGORY_DEPTH:
            raise CategoryTooDeep()
        if tree.name_taken(parent_id, current.name_uz, current.id):
            raise CategoryNameTaken(fields={"name_uz": "taken"})
        moved = replace(current, parent_id=parent_id, sort=tree.next_sort(parent_id))
        await self.categories.update(moved)
        await self.record("category.move", current, moved)
        return moved

    async def reorder(
        self, store_id: str, parent_id: str | None, ids: Sequence[str]
    ) -> list[Category]:
        tree = await self.tree(store_id)
        if parent_id is not None:
            tree.get(parent_id)
        siblings = tree.children(parent_id)
        if len(ids) != len(set(ids)) or set(ids) != {c.id for c in siblings}:
            raise CategoryReorderMismatch()
        before = [c.id for c in siblings]
        reordered: list[Category] = []
        for sort, category_id in enumerate(ids):
            current = tree.by_id[category_id]
            wanted = replace(current, sort=sort)
            if wanted != current:
                await self.categories.update(wanted)
            reordered.append(wanted)
        if before != list(ids):
            await self.audit.record(
                "category.reorder",
                "category",
                parent_id,
                before={"parent_id": parent_id, "ids": before},
                after={"parent_id": parent_id, "ids": list(ids)},
                store_id=store_id,
            )
        return reordered

    async def delete(self, store_id: str, category_id: str) -> None:
        current = await self.categories.get(store_id, category_id)
        if current is None:
            raise CategoryNotFound()
        if await self.categories.count_products(store_id, category_id) > 0:
            raise CategoryHasProducts()
        if await self.categories.count_children(store_id, category_id) > 0:
            raise CategoryHasChildren()
        await self.categories.delete(store_id, category_id)
        await self.audit.record(
            "category.delete",
            "category",
            category_id,
            before=category_snapshot(current),
            store_id=store_id,
        )

    async def record(self, action: str, before: Category, after: Category) -> None:
        await self.audit.record(
            action,
            "category",
            after.id,
            before=category_snapshot(before),
            after=category_snapshot(after),
            store_id=after.store_id,
        )
