from sqlalchemy import select

from app.core.ids import new_id
from app.infra.db.models import AuditLogRow, ProductAliasRow, ProductRow, StoreRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f102_products_api import add_category
from tests.integration.test_f204_catalog_api import add_product
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import as_staff

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop
BASE = "/api/admin/aliases"


async def alias(db_session, store_id, product_id, text, source="learned", hits=1):
    alias_id = new_id()
    db_session.add(
        ProductAliasRow(
            id=alias_id,
            store_id=store_id,
            product_id=product_id,
            text=text,
            source=source,
            hits=hits,
        )
    )
    await db_session.flush()
    return alias_id


async def search_text(db_session, product_id):
    return (await db_session.get(ProductRow, product_id, populate_existing=True)).search_text


async def test_operator_gets_403_and_anonymous_401_on_every_alias_endpoint(
    client, shop, store_id, db_session
):
    alias_id = await alias(db_session, store_id, shop["olma"], "qizil meva")
    calls = [
        ("get", BASE, None),
        ("patch", f"{BASE}/{alias_id}", {"promote": True}),
        ("delete", f"{BASE}/{alias_id}", None),
    ]
    await as_staff(client, db_session, store_id, "oper7", ["operator"])
    for method, url, payload in calls:
        kwargs = {"json": payload} if payload is not None else {}
        assert (await getattr(client, method)(url, **kwargs)).status_code == 403, url
    client.cookies.clear()
    for method, url, payload in calls:
        kwargs = {"json": payload} if payload is not None else {}
        assert (await getattr(client, method)(url, **kwargs)).status_code == 401, url


async def test_admin_lists_aliases_with_product_names_filters_and_paging(
    client, shop, store_id, db_session
):
    await alias(db_session, store_id, shop["olma"], "qizil meva", hits=3)
    await alias(db_session, store_id, shop["anor"], "dona anor", source="manual", hits=0)
    await as_staff(client, db_session, store_id, "adm7", ["admin"])
    listed = await client.get(BASE)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 2
    row = next(i for i in body["items"] if i["text"] == "qizil meva")
    assert row["product_name_uz"] == "Olma"
    assert row["source"] == "learned"
    assert row["hits"] == 3
    assert {"last_used_at", "created_at", "product_name_ru", "product_id"} <= set(row)
    learned = (await client.get(BASE, params={"source": "learned"})).json()
    assert [i["text"] for i in learned["items"]] == ["qizil meva"]
    by_product = (await client.get(BASE, params={"product_id": shop["anor"]})).json()
    assert [i["text"] for i in by_product["items"]] == ["dona anor"]
    by_name = (await client.get(BASE, params={"q": "olm"})).json()
    assert [i["text"] for i in by_name["items"]] == ["qizil meva"]
    paged = (await client.get(BASE, params={"limit": 1, "page": 2})).json()
    assert len(paged["items"]) == 1
    assert (paged["page"], paged["total"]) == (2, 2)
    assert (await client.get(BASE, params={"product_id": "nope"})).status_code == 422
    assert (await client.get(BASE, params={"limit": 0})).status_code == 422
    assert (await client.get(BASE, params={"source": "other"})).status_code == 422


async def test_owner_edits_moves_promotes_and_deletes_with_audit_and_search_text_rebuilt(
    client, shop, store_id, db_session
):
    alias_id = await alias(db_session, store_id, shop["olma"], "qizil meva")
    await f007.login(client)
    edited = await client.patch(f"{BASE}/{alias_id}", json={"text": "qizil  olma"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["text"] == "qizil olma"
    assert "qizil olma" in await search_text(db_session, shop["olma"])
    moved = await client.patch(f"{BASE}/{alias_id}", json={"product_id": shop["anor"]})
    assert moved.json()["product_id"] == shop["anor"]
    assert "qizil olma" not in await search_text(db_session, shop["olma"])
    assert "qizil olma" in await search_text(db_session, shop["anor"])
    promoted = await client.patch(f"{BASE}/{alias_id}", json={"promote": True})
    assert promoted.json()["source"] == "manual"
    deleted = await client.delete(f"{BASE}/{alias_id}")
    assert deleted.status_code == 204
    assert "qizil olma" not in await search_text(db_session, shop["anor"])
    assert (await client.delete(f"{BASE}/{alias_id}")).status_code == 404
    actions = list(
        await db_session.scalars(
            select(AuditLogRow.action).where(AuditLogRow.entity_id == alias_id)
        )
    )
    assert sorted(actions) == ["alias.deleted", "alias.promoted", "alias.updated", "alias.updated"]


async def test_edit_refuses_duplicate_short_text_unknown_product_and_bad_ids(
    client, shop, store_id, db_session
):
    alias_id = await alias(db_session, store_id, shop["olma"], "qizil meva")
    await alias(db_session, store_id, shop["olma"], "sariq meva")
    await f007.login(client)
    taken = await client.patch(f"{BASE}/{alias_id}", json={"text": "Sariq Meva"})
    assert taken.status_code == 409
    assert taken.json()["code"] == "alias.taken"
    short = await client.patch(f"{BASE}/{alias_id}", json={"text": "q"})
    assert short.status_code == 422
    assert (await client.patch(f"{BASE}/{alias_id}", json={"text": "x" * 61})).status_code == 422
    missing = await client.patch(f"{BASE}/{alias_id}", json={"product_id": new_id()})
    assert missing.status_code == 422
    assert (await client.patch(f"{BASE}/bad", json={"promote": True})).status_code == 422
    assert (await client.patch(f"{BASE}/{alias_id}", json={"extra": 1})).status_code == 422
    assert (await client.patch(f"{BASE}/{new_id()}", json={"promote": True})).status_code == 404


async def test_another_stores_alias_is_invisible_and_patch_delete_give_404(
    client, shop, store_id, db_session
):
    other = StoreRow(name="Sam", slug=f"sam-{new_id()[-8:]}")
    db_session.add(other)
    await db_session.flush()
    food = await add_category(db_session, other.id, "Oziq")
    theirs = await add_product(db_session, other.id, "Olma", food)
    alias_id = await alias(db_session, other.id, theirs, "qizil meva")
    await f007.login(client)
    listed = (await client.get(BASE, params={"q": "qizil"})).json()
    assert listed["total"] == 0
    assert (await client.get(BASE, params={"product_id": theirs})).json()["total"] == 0
    patched = await client.patch(f"{BASE}/{alias_id}", json={"promote": True})
    assert patched.status_code == 404
    assert (await client.delete(f"{BASE}/{alias_id}")).status_code == 404
    row = await db_session.get(ProductAliasRow, alias_id, populate_existing=True)
    assert (row.source, row.store_id) == ("learned", other.id)


async def test_manual_alias_text_allows_the_product_form_length_and_apostrophe_search(
    client, shop, store_id, db_session
):
    alias_id = await alias(db_session, store_id, shop["olma"], "Qizil", source="manual")
    await f007.login(client)
    long = await client.patch(f"{BASE}/{alias_id}", json={"text": "Go'sht " + "x" * 190})
    assert long.status_code == 200, long.text
    assert long.json()["text"].startswith("Go" + chr(0x02BB) + "sht")
    assert (await client.patch(f"{BASE}/{alias_id}", json={"text": "x" * 201})).status_code == 422
    found = (await client.get(BASE, params={"q": "GO" + chr(0x2019) + "SHT"})).json()
    assert [i["id"] for i in found["items"]] == [alias_id]
