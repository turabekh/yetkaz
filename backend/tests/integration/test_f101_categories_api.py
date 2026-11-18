import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role
from app.core.catalog.entities import Category, Product, Unit
from app.core.catalog.errors import CategoryHasChildren, CategoryHasProducts, CategoryNameTaken
from app.core.ids import new_id
from app.infra.db.models import AuditLogRow, CategoryRow, StoreRow
from app.infra.db.repos.catalog import SqlCategoryRepo, SqlProductRepo
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import add_user, login

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

URL = "/api/admin/categories"


async def audit_actions(db_session: AsyncSession) -> list[str]:
    rows = await db_session.scalars(
        select(AuditLogRow.action).where(AuditLogRow.action.like("category.%"))
    )
    return list(rows)


async def create(client, name: str, parent_id: str | None = None):
    body = {"name_uz": name, "name_ru": f"{name}-ru", "parent_id": parent_id}
    response = await client.post(URL, json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def add_product(db_session: AsyncSession, store_id: str, category_id: str) -> None:
    await SqlProductRepo(db_session).add(
        Product(
            id=new_id(),
            store_id=store_id,
            category_id=category_id,
            name_uz="Non",
            name_ru="Хлеб",
            unit=Unit.PIECE,
            step=Decimal("1.000"),
            is_weighed=False,
            price=4000,
            search_text="non хлеб",
        )
    )


async def test_create_returns_201_and_list_shows_tree_with_product_counts(
    client, store_id, db_session
):
    await login(client)
    parent = await create(client, "Ichimliklar")
    child = await create(client, "Suv", parent["id"])
    await add_product(db_session, store_id, child["id"])
    response = await client.get(URL)
    assert response.status_code == 200
    assert [
        (i["name_uz"], i["parent_id"], i["sort"], i["product_count"])
        for i in response.json()["items"]
    ] == [("Ichimliklar", None, 0, 0), ("Suv", parent["id"], 0, 1)]
    assert set(response.json()["items"][0]) == {
        "id",
        "parent_id",
        "name_uz",
        "name_ru",
        "sort",
        "product_count",
    }
    assert await audit_actions(db_session) == ["category.create", "category.create"]


async def test_rename_move_reorder_and_delete_write_audit_rows(client, store_id, db_session):
    await login(client)
    a = await create(client, "A")
    b = await create(client, "B")
    c = await create(client, "C")
    renamed = await client.patch(f"{URL}/{a['id']}", json={"name_uz": "AA", "name_ru": "Напитки"})
    assert (renamed.status_code, renamed.json()["name_uz"]) == (200, "AA")
    moved = await client.post(f"{URL}/{c['id']}/move", json={"parent_id": a["id"]})
    assert (moved.json()["parent_id"], moved.json()["sort"]) == (a["id"], 0)
    order = await client.put(f"{URL}/order", json={"parent_id": None, "ids": [b["id"], a["id"]]})
    assert [(i["id"], i["sort"]) for i in order.json()["items"]] == [(b["id"], 0), (a["id"], 1)]
    assert (await client.delete(f"{URL}/{c['id']}")).status_code == 204
    rows = await db_session.scalars(select(CategoryRow.id).where(CategoryRow.store_id == store_id))
    assert set(rows) == {a["id"], b["id"]}
    assert (await audit_actions(db_session))[3:] == [
        "category.update",
        "category.move",
        "category.reorder",
        "category.delete",
    ]


async def test_delete_category_with_products_is_409_has_products(client, store_id, db_session):
    await login(client)
    cat = await create(client, "Non")
    await add_product(db_session, store_id, cat["id"])
    response = await client.delete(f"{URL}/{cat['id']}")
    assert response.status_code == 409
    assert response.json()["code"] == "category.has_products"


async def test_delete_category_with_children_is_409_has_children(client, store_id):
    await login(client)
    cat = await create(client, "Non")
    await create(client, "Lavash", cat["id"])
    response = await client.delete(f"{URL}/{cat['id']}")
    assert (response.status_code, response.json()["code"]) == (409, "category.has_children")


async def test_rule_errors_map_to_codes(client, store_id):
    await login(client)
    a = await create(client, "A")
    child = await create(client, "A1", a["id"])
    taken = await client.post(URL, json={"name_uz": "a", "name_ru": "x"})
    assert (taken.status_code, taken.json()["code"]) == (409, "category.name_taken")
    cycle = await client.post(f"{URL}/{a['id']}/move", json={"parent_id": child["id"]})
    assert (cycle.status_code, cycle.json()["code"]) == (422, "category.cycle")
    mismatch = await client.put(f"{URL}/order", json={"parent_id": None, "ids": []})
    assert (mismatch.status_code, mismatch.json()["code"]) == (422, "category.reorder_mismatch")
    missing = await client.patch(f"{URL}/{new_id()}", json={"name_uz": "x", "name_ru": "y"})
    assert (missing.status_code, missing.json()["code"]) == (404, "category.not_found")
    blank = await client.post(URL, json={"name_uz": "  ", "name_ru": "y"})
    assert (blank.status_code, blank.json()["code"]) == (422, "category.name_invalid")


async def test_bad_uuid_in_path_is_rejected_before_the_query(client, store_id):
    await login(client)
    response = await client.delete(f"{URL}/not-a-uuid")
    assert response.status_code == 422


async def test_picker_gets_403_on_categories(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    assert (await client.get(URL)).status_code == 403
    assert (await client.post(URL, json={"name_uz": "x", "name_ru": "y"})).status_code == 403


async def test_other_store_categories_are_invisible_and_404(client, store_id, db_session):
    other = StoreRow(id=new_id(), name="Boshqa", slug=f"other-{uuid.uuid4().hex[:8]}")
    db_session.add(other)
    await db_session.flush()
    foreign = Category(id=new_id(), store_id=other.id, name_uz="Begona", name_ru="Чужая")
    await SqlCategoryRepo(db_session).add(foreign)
    await login(client)
    listed = await client.get(URL)
    assert foreign.id not in [item["id"] for item in listed.json()["items"]]
    rename = await client.patch(f"{URL}/{foreign.id}", json={"name_uz": "x", "name_ru": "y"})
    move = await client.post(f"{URL}/{foreign.id}/move", json={"parent_id": None})
    remove = await client.delete(f"{URL}/{foreign.id}")
    assert [r.status_code for r in (rename, move, remove)] == [404, 404, 404]
    assert await SqlCategoryRepo(db_session).get(other.id, foreign.id) == foreign


async def test_database_refuses_deleting_a_category_that_has_products(store_id, db_session):
    repo = SqlCategoryRepo(db_session)
    category = Category(id=new_id(), store_id=store_id, name_uz="Non", name_ru="Хлеб")
    await repo.add(category)
    await add_product(db_session, store_id, category.id)
    with pytest.raises(CategoryHasProducts):
        async with db_session.begin_nested():
            await repo.delete(store_id, category.id)


async def test_database_refuses_deleting_a_category_that_has_children(store_id, db_session):
    repo = SqlCategoryRepo(db_session)
    parent = Category(id=new_id(), store_id=store_id, name_uz="Non", name_ru="Хлеб")
    await repo.add(parent)
    await repo.add(Category(new_id(), store_id, "Lavash", "Лаваш", parent_id=parent.id))
    with pytest.raises(CategoryHasChildren):
        async with db_session.begin_nested():
            await repo.delete(store_id, parent.id)


async def test_concurrent_duplicate_name_maps_to_name_taken(store_id, db_session):
    repo = SqlCategoryRepo(db_session)
    await repo.add(Category(new_id(), store_id, "Non", "Хлеб"))
    async with db_session.begin_nested():
        with pytest.raises(CategoryNameTaken) as raised:
            await repo.add(Category(new_id(), store_id, "Non", "Хлеб 2"))
    assert raised.value.fields == {"name_uz": "taken"}
