from contextlib import asynccontextmanager
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.accounts.entities import Role
from app.core.catalog.csv_import import template_csv
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import (
    AuditLogRow,
    CategoryRow,
    ProductBarcodeRow,
    ProductImportRow,
    ProductRow,
    RefreshTokenRow,
    StockLevelRow,
    StockMovementRow,
    StoreRow,
    UserRow,
)
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import SECRET, add_user, login
from tests.integration.test_f102_products_api import add_category, create

clock = f007.clock
store_id = f007.store_id
URL = "/api/admin/products/import"
HEADER = "name_uz,name_ru,category,unit,price,cost,barcode,opening_qty"
GOOD = (
    f"{HEADER}\n"
    "Non,Hleb,Non / Oq non,piece,4 000,3000,4780000000017,20\n"
    "Olma,Yabloko,Meva,kg,18000,,,12.5\n"
)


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


async def send(client, text: str, commit: bool, data: bytes | None = None):
    files = {"file": ("p.csv", data if data is not None else text.encode(), "text/csv")}
    return await client.post(URL, params={"commit": str(commit).lower()}, files=files)


async def count(session, model, store) -> int:
    return await session.scalar(
        select(func.count()).select_from(model).where(model.store_id == store)
    )


async def test_template_download_is_an_attachment_csv(client, store_id):
    await login(client)
    response = await client.get(f"{URL}/template")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    assert response.content == template_csv()


async def test_dry_run_reports_summary(client, store_id):
    await login(client)
    response = await send(client, GOOD, commit=False)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "commit": False,
        "rows": 2,
        "create": 2,
        "update": 0,
        "opening_lines": 2,
        "categories_created": 3,
        "errors": [],
    }


async def test_commit_creates_products_categories_receipts_levels_and_last_cost(
    client, db_session, store_id
):
    await login(client)
    response = await send(client, GOOD, commit=True)
    assert response.status_code == 200, response.text
    assert response.json()["commit"] is True
    non = await db_session.scalar(select(ProductRow).where(ProductRow.name_uz == "Non"))
    assert non.price == 4000
    assert non.last_cost == 3000
    category = await db_session.get(CategoryRow, non.category_id)
    assert category.name_uz == "Oq non"
    record = await db_session.scalar(
        select(ProductImportRow).where(ProductImportRow.store_id == store_id)
    )
    movements = (await db_session.scalars(select(StockMovementRow))).all()
    assert {(m.type, m.ref_type, m.ref_id) for m in movements} == {
        ("receipt", "product_import", record.id)
    }
    level = await db_session.scalar(select(StockLevelRow).where(StockLevelRow.product_id == non.id))
    assert level.on_hand == Decimal("20.000")
    barcode = await db_session.scalar(
        select(ProductBarcodeRow).where(ProductBarcodeRow.product_id == non.id)
    )
    assert barcode.code == "4780000000017"
    actions = (await db_session.scalars(select(AuditLogRow.action))).all()
    assert "product.import" in actions
    assert actions.count("product.create") == 2


async def test_rows_match_existing_by_barcode_or_name_and_opening_qty_on_existing_is_an_error(
    client, db_session, store_id
):
    await login(client)
    await create(client)
    existing = await db_session.scalar(select(ProductRow))
    text = f"name_uz,name_ru,unit,price,opening_qty\n{existing.name_uz.upper()},Hleb,piece,7000,\n"
    body = (await send(client, text, commit=False)).json()
    assert (body["create"], body["update"], body["errors"]) == (0, 1, [])
    text = f"name_uz,name_ru,unit,price,opening_qty\n{existing.name_uz},Hleb,piece,7000,5\n"
    body = (await send(client, text, commit=False)).json()
    assert body["errors"] == [
        {"row": 2, "column": "opening_qty", "code": "import.opening_qty_existing"}
    ]


async def test_commit_with_a_bad_row_is_422_with_row_errors(client, store_id):
    await login(client)
    text = GOOD + "Sut,Moloko,Sut,box,9000,,,\n"
    response = await send(client, text, commit=True)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "import.has_errors"
    assert body["errors"] == [{"row": 4, "column": "unit", "code": "product.unit_invalid"}]


async def test_oversized_import_is_rejected_with_413(client, store_id):
    await login(client)
    response = await send(client, "", commit=False, data=b"a" * (3 * 1024 * 1024))
    assert response.status_code == 413
    assert response.json()["code"] == "import.too_large"


async def test_picker_cannot_import(client, store_id, db_session):
    await add_user(db_session, store_id, "sam", [Role.PICKER])
    await login(client, "sam")
    assert (await send(client, GOOD, commit=False)).status_code == 403
    assert (await client.get(f"{URL}/template")).status_code == 403


async def test_failed_commit_through_real_unit_of_work_writes_nothing(
    migrated_database, clock, db_engine
):
    settings = AppSettings(app_env="test", seed_on_startup=False, file_storage="memory")
    app = create_app(migrated_database, secret_key=SECRET, clock=clock, settings=settings)
    engine = app.state.engine
    uow = unit_of_work_factory(build_session_factory(engine))
    try:
        async with uow() as session:
            owner = await app.state.auth_service(session).ensure_store_and_owner(
                "zara", f007.PASSWORD
            )
        store_id = owner.store_id
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://t") as http:
            assert (await login(http)).status_code == 200
            bad = (await send(http, GOOD + "Sut,Moloko,,box,1,,,\n", commit=True)).status_code
            dry = (await send(http, GOOD, commit=False)).status_code
        assert (bad, dry) == (422, 200)
        async with uow() as session:
            for model in (ProductRow, CategoryRow, ProductImportRow, StockMovementRow):
                assert await count(session, model, store_id) == 0
            actions = (
                await session.scalars(
                    select(AuditLogRow.action).where(
                        AuditLogRow.action.in_(["product.import", "product.create"])
                    )
                )
            ).all()
            assert actions == []
    finally:
        async with AsyncSession(engine) as cleanup:
            for model in (
                StockMovementRow,
                StockLevelRow,
                ProductBarcodeRow,
                ProductImportRow,
                ProductRow,
                CategoryRow,
                AuditLogRow,
                RefreshTokenRow,
                UserRow,
                StoreRow,
            ):
                await cleanup.execute(delete(model))
            await cleanup.commit()
        await engine.dispose()


async def test_row_matches_existing_product_by_barcode_before_name(client, db_session, store_id):
    await login(client)
    created = await create(client, "Non", barcodes=["111"])
    text = "name_uz,name_ru,unit,price,barcode\nNon qora,Hleb,piece,7000,111|222\n"
    response = await send(client, text, commit=True)
    assert response.status_code == 200, response.text
    assert (response.json()["create"], response.json()["update"]) == (0, 1)
    non = await db_session.get(ProductRow, created["id"])
    await db_session.refresh(non)
    assert (non.name_uz, non.price) == ("Non qora", 7000)
    codes = (
        await db_session.scalars(
            select(ProductBarcodeRow.code).where(ProductBarcodeRow.product_id == non.id)
        )
    ).all()
    assert sorted(codes) == ["111", "222"]


async def test_barcodes_of_two_different_products_in_one_row_is_barcode_conflict(client, store_id):
    await login(client)
    await create(client, "Non", barcodes=["111"])
    await create(client, "Sut", barcodes=["222"])
    text = "name_uz,name_ru,unit,price,barcode\nNon,Hleb,piece,7000,111|222\n"
    body = (await send(client, text, commit=False)).json()
    assert body["errors"] == [{"row": 2, "column": "barcode", "code": "import.barcode_conflict"}]


async def test_import_only_adds_barcodes_and_never_removes_existing_ones(
    client, db_session, store_id
):
    await login(client)
    created = await create(client, "Non", barcodes=["111", "222"])
    text = "name_uz,name_ru,unit,price,barcode\nNon,Hleb,piece,7000,333\n"
    assert (await send(client, text, commit=True)).status_code == 200
    codes = (
        await db_session.scalars(
            select(ProductBarcodeRow.code).where(ProductBarcodeRow.product_id == created["id"])
        )
    ).all()
    assert sorted(codes) == ["111", "222", "333"]


async def test_existing_category_is_reused_case_insensitively_without_duplicates(
    client, db_session, store_id
):
    await login(client)
    parent = await add_category(db_session, store_id, "Meva")
    await add_category(db_session, store_id, "Olma", parent)
    text = (
        "name_uz,name_ru,unit,price,category\n"
        "Olma qizil,Yabloko,kg,1,MEVA / olma\n"
        "Nok,Grusha,kg,1,meva\n"
    )
    response = await send(client, text, commit=True)
    assert response.status_code == 200, response.text
    assert response.json()["categories_created"] == 0
    assert await count(db_session, CategoryRow, store_id) == 2
