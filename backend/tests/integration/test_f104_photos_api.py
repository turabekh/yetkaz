import uuid
from contextlib import asynccontextmanager

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api.upload_limit import PHOTO_UPLOAD_LIMIT
from app.core.accounts.entities import Role
from app.core.catalog.photos import MAX_PHOTOS
from app.core.ids import new_id
from app.core.storage.memory import MemoryFileStorage
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import AuditLogRow, ProductPhotoRow, ProductRow, StoreRow
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import SECRET, add_user, login
from tests.integration.test_f102_products_api import URL, audit_rows, create
from tests.unit.test_f104_photos import decode, image_bytes

clock = f007.clock
store_id = f007.store_id


@pytest.fixture
def application(migrated_database, db_session, clock):
    settings = AppSettings(app_env="test", seed_on_startup=False, file_storage="memory")
    app = create_app(migrated_database, secret_key=SECRET, clock=clock, settings=settings)

    @asynccontextmanager
    async def test_unit_of_work():
        yield db_session
        await db_session.flush()

    app.state.unit_of_work = test_unit_of_work
    return app


@pytest.fixture
async def client(application):
    transport = ASGITransport(app=application, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            yield http
    finally:
        await application.state.engine.dispose()


async def upload(client, product_id: str, data: bytes | None = None, name: str = "p.jpg"):
    payload = image_bytes() if data is None else data
    files = {"file": (name, payload, "image/jpeg")}
    return await client.post(f"{URL}/{product_id}/photos", files=files)


async def test_upload_returns_detail_with_photo_urls_and_stores_files(
    client, store_id, application
):
    await login(client)
    product = await create(client)
    response = await upload(client, product["id"], image_bytes((200, 100), orientation=6))
    assert response.status_code == 201, response.text
    detail = response.json()
    photo = detail["photo"]
    assert detail["photos"] == [photo]
    assert photo["thumb_url"] == f"/api/files/products/{photo['id']}/thumb"
    assert photo["full_url"] == f"/api/files/products/{photo['id']}/full"
    assert (photo["width"], photo["height"]) == (100, 200)
    storage = application.state.file_storage
    assert isinstance(storage, MemoryFileStorage)
    assert set(storage.files) == {
        f"products/{store_id}/{photo['id']}-full.webp",
        f"products/{store_id}/{photo['id']}-thumb.webp",
    }


async def test_files_are_served_publicly_with_immutable_cache(client, store_id):
    await login(client)
    product = await create(client)
    photo = (await upload(client, product["id"])).json()["photo"]
    client.cookies.clear()
    thumb = await client.get(photo["thumb_url"])
    assert thumb.status_code == 200
    assert thumb.headers["content-type"] == "image/webp"
    assert thumb.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert thumb.headers["x-content-type-options"] == "nosniff"
    assert decode(thumb.content).size == (100, 100)
    assert (await client.get(f"/api/files/products/{new_id()}/thumb")).status_code == 404
    assert (await client.get(f"/api/files/products/{photo['id']}/huge")).status_code == 422
    assert (await client.get("/api/files/products/not-a-uuid/thumb")).status_code == 422


async def test_product_without_photo_has_null_photo_in_detail_and_list(client, store_id):
    await login(client)
    product = await create(client)
    assert product["photo"] is None
    assert product["photos"] == []
    items = (await client.get(URL)).json()["items"]
    assert items[0]["photo"] is None


async def test_list_items_carry_the_primary_thumb(client, store_id):
    await login(client)
    product = await create(client)
    first = (await upload(client, product["id"])).json()["photo"]
    await upload(client, product["id"])
    items = (await client.get(URL)).json()["items"]
    assert items[0]["photo"]["id"] == first["id"]


async def test_garbage_upload_is_photo_invalid(client, store_id):
    await login(client)
    product = await create(client)
    response = await upload(client, product["id"], b"definitely not a picture")
    assert (response.status_code, response.json()["code"]) == (422, "product.photo_invalid")


async def test_missing_file_field_is_rejected(client, store_id):
    await login(client)
    product = await create(client)
    response = await client.post(f"{URL}/{product['id']}/photos", data={"other": "x"})
    assert response.status_code == 422


async def test_oversized_upload_is_413(client, store_id):
    await login(client)
    product = await create(client)
    response = await upload(client, product["id"], b"0" * (10 * 1024 * 1024 + 1))
    assert (response.status_code, response.json()["code"]) == (413, "product.photo_too_large")


async def test_ninth_photo_is_photo_limit(client, store_id):
    await login(client)
    product = await create(client)
    small = image_bytes((20, 20))
    for _ in range(MAX_PHOTOS):
        assert (await upload(client, product["id"], small)).status_code == 201
    response = await upload(client, product["id"], small)
    assert (response.status_code, response.json()["code"]) == (409, "product.photo_limit")


async def test_delete_and_reorder_return_detail_and_audit(
    client, store_id, db_session, application
):
    await login(client)
    product = await create(client)
    a = (await upload(client, product["id"])).json()["photo"]
    b = (await upload(client, product["id"])).json()["photos"][-1]
    reordered = await client.put(
        f"{URL}/{product['id']}/photos/order", json={"ids": [b["id"], a["id"]]}
    )
    assert reordered.status_code == 200, reordered.text
    assert reordered.json()["photo"]["id"] == b["id"]
    bad = await client.put(f"{URL}/{product['id']}/photos/order", json={"ids": [b["id"]]})
    assert (bad.status_code, bad.json()["code"]) == (422, "product.photo_reorder_mismatch")
    removed = await client.delete(f"{URL}/{product['id']}/photos/{b['id']}")
    assert removed.status_code == 200
    assert [p["id"] for p in removed.json()["photos"]] == [a["id"]]
    assert (await client.get(b["thumb_url"])).status_code == 404
    again = await client.delete(f"{URL}/{product['id']}/photos/{b['id']}")
    assert (again.status_code, again.json()["code"]) == (404, "product.photo_not_found")
    assert len(await audit_rows(db_session, "product.photo_add")) == 2
    assert len(await audit_rows(db_session, "product.photo_reorder")) == 1
    assert len(await audit_rows(db_session, "product.photo_remove")) == 1


async def test_picker_cannot_manage_photos(client, store_id, db_session):
    await login(client)
    product = await create(client)
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    assert (await upload(client, product["id"])).status_code == 403


async def test_other_store_product_is_404(client, store_id, db_session):
    other = StoreRow(id=new_id(), name="Boshqa", slug=f"other-{uuid.uuid4().hex[:8]}")
    db_session.add(other)
    await db_session.flush()
    foreign = ProductRow(
        id=new_id(),
        store_id=other.id,
        name_uz="Begona",
        name_ru="Chuzhoy",
        unit="piece",
        step=1,
        is_weighed=False,
        price=1,
        search_text="begona",
    )
    db_session.add(foreign)
    await db_session.flush()
    await login(client)
    response = await upload(client, foreign.id)
    assert (response.status_code, response.json()["code"]) == (404, "product.not_found")


async def test_photo_row_commits_through_the_real_unit_of_work(application, migrated_database):
    uow = unit_of_work_factory(build_session_factory(application.state.engine))
    async with uow() as session:
        store = StoreRow(id=new_id(), name="Uow", slug=f"uow-{uuid.uuid4().hex[:8]}")
        session.add(store)
        await session.flush()
        product = ProductRow(
            id=new_id(),
            store_id=store.id,
            name_uz="Non",
            name_ru="Hleb",
            unit="piece",
            step=1,
            is_weighed=False,
            price=1,
            search_text="non",
        )
        session.add(product)
        await session.flush()
        service = application.state.photo_service(session)
        photo = await service.add(store.id, product.id, image_bytes((30, 30)))
    try:
        async with uow() as session:
            row = await session.scalar(
                select(ProductPhotoRow).where(ProductPhotoRow.id == photo.id)
            )
            assert row is not None
            assert row.product_id == product.id
    finally:
        async with uow() as session:
            await session.delete(await session.get(ProductRow, product.id))
            await session.flush()
            await session.execute(
                AuditLogRow.__table__.delete().where(AuditLogRow.__table__.c.store_id == store.id)
            )
            await session.execute(
                StoreRow.__table__.delete().where(StoreRow.__table__.c.id == store.id)
            )


async def test_declared_content_length_over_cap_is_413_before_the_handler_runs(
    client, store_id, application
):
    await login(client)
    product = await create(client)
    calls = []
    application.state.photo_service = lambda session: calls.append(session)
    response = await client.post(
        f"{URL}/{product['id']}/photos",
        content=b"x",
        headers={
            "content-type": "multipart/form-data; boundary=b",
            "content-length": str(PHOTO_UPLOAD_LIMIT + 1),
        },
    )
    assert (response.status_code, response.json()["code"]) == (413, "product.photo_too_large")
    assert response.json()["fields"] is None
    assert calls == []


async def test_chunked_body_over_cap_is_413(client, store_id, application):
    await login(client)
    product = await create(client)
    calls = []
    application.state.photo_service = lambda session: calls.append(session)
    chunk = b"0" * (1024 * 1024)

    async def body():
        yield b'--b\r\nContent-Disposition: form-data; name="file"; filename="p.jpg"\r\n'
        yield b"Content-Type: image/jpeg\r\n\r\n"
        for _ in range(12):
            yield chunk
        yield b"\r\n--b--\r\n"

    response = await client.post(
        f"{URL}/{product['id']}/photos",
        content=body(),
        headers={"content-type": "multipart/form-data; boundary=b"},
    )
    assert "content-length" not in response.request.headers
    assert (response.status_code, response.json()["code"]) == (413, "product.photo_too_large")
    assert calls == []
