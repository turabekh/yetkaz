from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.api.click import ClickThrottle
from app.infra.accounts import settings_service_factory
from app.main import create_app
from app.settings import AppSettings
from tests.integration.test_f209_orders_db import committed
from tests.integration.test_f404_click_db import (
    cclock,
    click,
    click_payments,
    click_rows,
    order_paid,
)

committed = committed
click = click


@pytest.fixture
async def http(migrated_database) -> AsyncIterator[AsyncClient]:
    app = create_app(
        migrated_database,
        secret_key="integration-secret-key-for-f404-click",
        clock=cclock,
        settings=AppSettings(app_env="test", seed_on_startup=False),
    )
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://t") as client:
            client.app = app
            yield client
    finally:
        await app.state.engine.dispose()


async def test_http_prepare_and_complete_commit_one_payment_through_the_real_unit_of_work(
    click, http
):
    unit_of_work, store_id, order_id, total, sim = click
    click_id = sim.next_click_id()
    prepared = await http.post(
        "/api/click/prepare", data=sim.prepare(click_id, order_id, str(total))
    )
    assert prepared.status_code == 200
    body = prepared.json()
    assert body["error"] == 0
    assert isinstance(body["merchant_prepare_id"], int)
    form = sim.complete(click_id, order_id, str(total), body["merchant_prepare_id"])
    for _ in range(2):
        done = await http.post("/api/click/complete", data=form)
        assert done.status_code == 200
        assert done.json()["error"] == 0
    assert await order_paid(unit_of_work, order_id) == ("paid", total)
    assert len(await click_payments(unit_of_work, store_id, order_id)) == 1


async def test_bad_callbacks_still_answer_http_200_with_click_error_codes(click, http):
    _unit_of_work, _store_id, order_id, total, sim = click
    bad = sim.prepare(sim.next_click_id(), order_id, str(total), secret_key="nope")
    answer = await http.post("/api/click/prepare", data=bad)
    assert (answer.status_code, answer.json()["error"]) == (200, -1)
    empty = await http.post("/api/click/complete", data={})
    assert (empty.status_code, empty.json()["error"]) == (200, -8)


async def test_click_callbacks_are_throttled_per_endpoint_by_the_registered_setting(click, http):
    unit_of_work, store_id, order_id, _total, sim = click
    async with unit_of_work() as session:
        await settings_service_factory(cclock)(session).set(
            "payments.click_callbacks_per_minute", 10, store_id
        )
    try:
        http.app.state.click_throttle = ClickThrottle()
        form = sim.prepare(sim.next_click_id(), order_id, "1")
        codes = [(await http.post("/api/click/prepare", data=form)).status_code for _ in range(11)]
        assert codes == [200] * 10 + [429]
        assert (await http.post("/api/click/complete", data={})).status_code == 200
    finally:
        async with unit_of_work() as session:
            await session.execute(
                text("DELETE FROM config_values WHERE store_id = :s"), {"s": store_id}
            )


def test_click_throttle_forgets_keys_whose_hits_have_expired():
    throttle = ClickThrottle()
    start = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    assert throttle.allow("click:prepare:a", start, 1)
    assert not throttle.allow("click:prepare:a", start, 1)
    assert throttle.allow("click:prepare:b", start + timedelta(minutes=2), 1)
    assert list(throttle.hits) == ["click:prepare:b"]


async def test_oversized_click_body_is_refused_before_parsing(http):
    answer = await http.post("/api/click/prepare", data={"x": "a" * 10_000})
    assert answer.status_code == 413


async def test_non_ascii_sign_string_answers_minus_one_and_writes_nothing(click, http):
    unit_of_work, store_id, order_id, total, sim = click
    form = sim.prepare(sim.next_click_id(), order_id, str(total))
    form["sign_string"] = "ё" * 32
    answer = await http.post("/api/click/prepare", data=form)
    assert (answer.status_code, answer.json()["error"]) == (200, -1)
    assert await click_rows(unit_of_work, store_id) == []
    assert await click_payments(unit_of_work, store_id, order_id) == []
