from dataclasses import replace

import pytest
from sqlalchemy import select, text

from app.core.accounts.errors import TelegramLinkInvalid
from app.core.ids import new_id
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import TelegramLinkCodeRow, UserRow
from app.main import create_app
from app.settings import AppSettings
from tests.integration import test_f007_auth_api as f007
from tests.unit.test_f203_telegram_auth import TOKEN, init_data

clock = f007.clock
client = f007.client
store_id = f007.store_id
login = f007.login


application = f007.application


@pytest.fixture(autouse=True)
def bot_token_set(application):
    build = application.state.auth_service
    application.state.auth_service = lambda session, context=None: replace(
        build(session, context), bot_token=lambda: TOKEN
    )


async def test_mini_app_signin_creates_then_finds_the_customer_with_cookies(client, store_id):
    first = await client.post("/api/auth/telegram-webapp", json={"init_data": init_data()})
    assert first.status_code == 200
    body = first.json()
    assert body["roles"] == ["customer"]
    assert body["phone"] is None
    assert body["telegram_linked"] is True
    assert "access_token" in f007.set_cookie_headers(first)
    client.cookies.clear()
    second = await client.post("/api/auth/telegram-webapp", json={"init_data": init_data()})
    assert second.json()["id"] == body["id"]


async def test_tampered_mini_app_data_is_refused_with_401(client, store_id):
    raw = init_data().replace("Sam", "Ali")
    response = await client.post("/api/auth/telegram-webapp", json={"init_data": raw})
    assert response.status_code == 401
    assert response.json()["code"] == "telegram.init_data_invalid"


async def test_mini_app_signin_without_token_returns_503(client, store_id, application):
    build = application.state.auth_service
    application.state.auth_service = lambda s, c=None: replace(build(s, c), bot_token=str)
    response = await client.post("/api/auth/telegram-webapp", json={"init_data": init_data()})
    assert response.status_code == 503
    assert response.json()["code"] == "telegram.not_configured"


async def test_mini_app_valid_signins_beyond_the_sign_up_limit_succeed(client, store_id):
    for _ in range(12):
        response = await client.post("/api/auth/telegram-webapp", json={"init_data": init_data()})
        assert response.status_code == 200


async def test_mini_app_signin_is_throttled_with_429(client, store_id):
    for _ in range(30):
        await client.post("/api/auth/telegram-webapp", json={"init_data": "x=1"})
    response = await client.post("/api/auth/telegram-webapp", json={"init_data": init_data()})
    assert response.status_code == 429


async def test_staff_issues_a_link_code_links_and_unlinks(
    client, store_id, application, db_session
):
    await login(client)
    me = await client.get("/api/auth/me")
    assert me.json()["telegram_linked"] is False
    issued = await client.post("/api/auth/me/telegram/link-code")
    assert issued.status_code == 200
    code = issued.json()["code"]
    assert len(code) == 8
    stored = await db_session.scalar(select(TelegramLinkCodeRow.code_hash))
    assert stored != code
    links = application.state.telegram_link_service(db_session)
    await links.link_by_code(777, code)
    assert (await client.get("/api/auth/me")).json()["telegram_linked"] is True
    unlinked = await client.delete("/api/auth/me/telegram")
    assert unlinked.json()["telegram_linked"] is False


async def test_customers_cannot_issue_staff_link_codes(client, store_id):
    await client.post("/api/auth/telegram-webapp", json={"init_data": init_data()})
    response = await client.post("/api/auth/me/telegram/link-code")
    assert response.status_code == 403


async def test_public_telegram_info_needs_no_sign_in(client, store_id):
    response = await client.get("/api/public/telegram")
    assert response.status_code == 200
    assert response.json()["webapp_enabled"] is True


async def test_link_code_is_single_use_across_committed_transactions(db_engine):
    application = create_app(
        db_engine.url.render_as_string(hide_password=False),
        secret_key=f007.SECRET,
        settings=AppSettings(app_env="test", seed_on_startup=False),
    )
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    slug = f"f203-{new_id()}"
    async with unit_of_work() as session:
        auth = replace(application.state.auth_service(session), store_slug=slug)
        owner = await auth.ensure_store_and_owner("zara", f007.PASSWORD)
    try:
        async with unit_of_work() as session:
            issued = await application.state.telegram_link_service(session).issue_code(owner.id)
        async with unit_of_work() as session:
            await application.state.telegram_link_service(session).link_by_code(9001, issued.code)
        async with unit_of_work() as session:
            row = await session.get(UserRow, owner.id)
            assert row.telegram_id == 9001
            with pytest.raises(TelegramLinkInvalid):
                await application.state.telegram_link_service(session).link_by_code(
                    9002, issued.code
                )
    finally:
        async with unit_of_work() as session:
            await session.execute(text("SET LOCAL session_replication_role = replica"))
            for table in ("telegram_link_codes", "telegram_chats", "audit_log", "users"):
                await session.execute(
                    text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": owner.store_id}
                )
            await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": owner.store_id})
        await application.state.engine.dispose()
