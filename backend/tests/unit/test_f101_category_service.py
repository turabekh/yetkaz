import pytest

from app.core.audit.fakes import InMemoryAuditRepo
from app.core.audit.service import AuditService
from app.core.catalog.categories import CategoryService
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
from app.core.catalog.fakes import InMemoryCategoryRepo
from app.core.clock import FixedClock
from app.core.ids import new_id

STORE = new_id()


class World:
    def __init__(self) -> None:
        self.repo = InMemoryCategoryRepo()
        self.audit_repo = InMemoryAuditRepo()
        self.service = CategoryService(self.repo, AuditService(self.audit_repo, FixedClock()))

    async def add(self, name: str, parent_id: str | None = None):
        return await self.service.create(STORE, name, f"{name}-ru", parent_id)

    def actions(self) -> list[str]:
        return [entry.action for entry in self.audit_repo.rows]


@pytest.fixture
def world() -> World:
    return World()


async def test_create_trims_names_and_appends_after_siblings(world):
    first = await world.add("Ichimliklar")
    second = await world.service.create(STORE, "  Sut   mahsulotlari ", " Молочные ")
    assert (first.sort, second.sort) == (0, 1)
    assert (second.name_uz, second.name_ru) == ("Sut mahsulotlari", "Молочные")
    assert world.actions() == ["category.create", "category.create"]
    assert world.audit_repo.rows[1].after == {
        "name_uz": "Sut mahsulotlari",
        "name_ru": "Молочные",
        "parent_id": None,
        "sort": 1,
    }


@pytest.mark.parametrize(
    ("uz", "ru"), [("", "Ок"), ("Ok", "   "), ("x" * 201, "Ок"), ("Ok", "x" * 201)]
)
async def test_create_requires_both_names_of_1_to_200_chars(world, uz, ru):
    with pytest.raises(CategoryNameInvalid):
        await world.service.create(STORE, uz, ru)
    assert world.actions() == []


async def test_sibling_name_uz_must_be_unique_ignoring_case(world):
    await world.add("Non")
    with pytest.raises(CategoryNameTaken):
        await world.add("non")


async def test_same_name_is_allowed_under_a_different_parent(world):
    a = await world.add("A")
    b = await world.add("B")
    await world.add("Boshqa", a.id)
    assert (await world.add("Boshqa", b.id)).parent_id == b.id


async def test_create_under_unknown_parent_is_not_found(world):
    with pytest.raises(CategoryNotFound):
        await world.add("X", new_id())


async def test_tree_is_at_most_three_levels_deep(world):
    one = await world.add("1")
    two = await world.add("2", one.id)
    three = await world.add("3", two.id)
    with pytest.raises(CategoryTooDeep):
        await world.add("4", three.id)


async def test_list_tree_returns_depth_first_sorted_with_product_counts(world):
    b = await world.add("B")
    a = await world.add("A")
    child = await world.add("C", b.id)
    world.repo.products[child.id] = 4
    await world.service.reorder(STORE, None, [a.id, b.id])
    listing = await world.service.list_tree(STORE)
    assert [(x.category.name_uz, x.product_count) for x in listing] == [
        ("A", 0),
        ("B", 0),
        ("C", 4),
    ]


async def test_rename_changes_names_and_writes_before_and_after(world):
    cat = await world.add("Non")
    renamed = await world.service.update(STORE, cat.id, "Non mahsulotlari", "Хлеб")
    assert renamed.name_uz == "Non mahsulotlari"
    entry = world.audit_repo.rows[-1]
    assert entry.action == "category.update"
    assert entry.before["name_uz"] == "Non"
    assert entry.after["name_ru"] == "Хлеб"


async def test_rename_with_same_names_writes_no_audit_row(world):
    cat = await world.add("Non")
    await world.service.update(STORE, cat.id, "Non", "Non-ru")
    assert world.actions() == ["category.create"]


async def test_rename_to_a_sibling_name_is_taken(world):
    await world.add("Non")
    other = await world.add("Sut")
    with pytest.raises(CategoryNameTaken):
        await world.service.update(STORE, other.id, "NON", "x")


async def test_unknown_category_is_not_found_for_every_mutation(world):
    missing = new_id()
    with pytest.raises(CategoryNotFound):
        await world.service.update(STORE, missing, "a", "b")
    with pytest.raises(CategoryNotFound):
        await world.service.move(STORE, missing, None)
    with pytest.raises(CategoryNotFound):
        await world.service.delete(STORE, missing)


async def test_move_appends_at_end_of_new_parent_and_audits(world):
    a = await world.add("A")
    await world.add("A1", a.id)
    b = await world.add("B")
    moved = await world.service.move(STORE, b.id, a.id)
    assert (moved.parent_id, moved.sort) == (a.id, 1)
    entry = world.audit_repo.rows[-1]
    assert (entry.action, entry.before["parent_id"], entry.after["parent_id"]) == (
        "category.move",
        None,
        a.id,
    )


async def test_move_to_current_parent_is_a_no_op(world):
    a = await world.add("A")
    await world.service.move(STORE, a.id, None)
    assert world.actions() == ["category.create"]


async def test_move_under_itself_or_a_descendant_is_a_cycle(world):
    a = await world.add("A")
    child = await world.add("A1", a.id)
    with pytest.raises(CategoryCycle):
        await world.service.move(STORE, a.id, a.id)
    with pytest.raises(CategoryCycle):
        await world.service.move(STORE, a.id, child.id)


async def test_move_counts_the_moved_subtree_against_max_depth(world):
    a = await world.add("A")
    a1 = await world.add("A1", a.id)
    b = await world.add("B")
    await world.add("B1", b.id)
    with pytest.raises(CategoryTooDeep):
        await world.service.move(STORE, b.id, a1.id)
    assert (await world.service.move(STORE, b.id, a.id)).parent_id == a.id


async def test_move_into_parent_with_same_named_child_is_taken(world):
    a = await world.add("A")
    await world.add("Non", a.id)
    loose = await world.add("Non")
    with pytest.raises(CategoryNameTaken):
        await world.service.move(STORE, loose.id, a.id)


async def test_reorder_rewrites_sort_and_audits_the_id_lists(world):
    a, b, c = [await world.add(n) for n in "ABC"]
    result = await world.service.reorder(STORE, None, [c.id, a.id, b.id])
    assert [(x.id, x.sort) for x in result] == [(c.id, 0), (a.id, 1), (b.id, 2)]
    assert world.repo.rows[c.id].sort == 0
    entry = world.audit_repo.rows[-1]
    assert entry.action == "category.reorder"
    assert entry.before["ids"] == [a.id, b.id, c.id]
    assert entry.after["ids"] == [c.id, a.id, b.id]


async def test_reorder_with_unchanged_order_writes_no_audit_row(world):
    a, b = [await world.add(n) for n in "AB"]
    await world.service.reorder(STORE, None, [a.id, b.id])
    assert world.actions().count("category.reorder") == 0


async def test_reorder_must_list_exactly_the_current_siblings(world):
    a, b = [await world.add(n) for n in "AB"]
    child = await world.add("A1", a.id)
    for ids in ([a.id], [a.id, b.id, child.id], [a.id, a.id], [a.id, new_id()]):
        with pytest.raises(CategoryReorderMismatch):
            await world.service.reorder(STORE, None, ids)


async def test_cannot_delete_a_category_that_has_products(world):
    cat = await world.add("Non")
    world.repo.products[cat.id] = 1
    with pytest.raises(CategoryHasProducts):
        await world.service.delete(STORE, cat.id)
    assert cat.id in world.repo.rows


async def test_cannot_delete_a_category_that_has_children(world):
    cat = await world.add("Non")
    await world.add("Lavash", cat.id)
    with pytest.raises(CategoryHasChildren):
        await world.service.delete(STORE, cat.id)


async def test_delete_empty_category_removes_it_and_audits_before(world):
    cat = await world.add("Non")
    await world.service.delete(STORE, cat.id)
    assert cat.id not in world.repo.rows
    entry = world.audit_repo.rows[-1]
    assert (entry.action, entry.before["name_uz"], entry.after) == ("category.delete", "Non", None)
