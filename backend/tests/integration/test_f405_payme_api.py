from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.api.click import ClickThrottle
from app.core.payments.payme import PaymeCallbacks
from app.main import create_app
from app.settings import AppSettings
from tests.integration.test_f209_orders_db import committed
from tests.integration.test_f405_payme_db import payme, payme_payments, pclock

committed = committed
payme = payme
URL = "/api/payme"


@pytest.fixture
async def http(migrated_database) -> AsyncIterator[AsyncClient]:
    app = create_app(
        migrated_database,
        secret_key="integration-secret-key-for-f405-payme",
        clock=pclock,
        settings=AppSettings(app_env="test", seed_on_startup=False),
    )
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    try:
        async with AsyncClient(transport=transport, base_url="http://t") as client:
            client.app = app
            yield client
    finally:
        await app.state.engine.dispose()


async def rpc(http, sim, body, auth=True):
    headers = {"Authorization": sim.authorization()} if auth else {}
    return await http.post(URL, json=body, headers=headers)


async def test_full_check_create_perform_flow_over_http_pays_once(payme, http):
    unit_of_work, store_id, order_id, total, sim = payme
    check = await rpc(http, sim, sim.check_perform(order_id, total * 100))
    assert (check.status_code, check.json()["result"]) == (200, {"allow": True})
    pid = sim.next_payme_id()
    created = await rpc(http, sim, sim.create(pid, order_id, total * 100))
    assert created.json()["result"]["state"] == 1
    for _ in range(2):
        performed = await rpc(http, sim, sim.perform(pid))
        assert (performed.status_code, performed.json()["result"]["state"]) == (200, 2)
    checked = await rpc(http, sim, sim.check(pid))
    assert checked.json()["result"]["state"] == 2
    payments = await payme_payments(unit_of_work, store_id, order_id)
    assert [p.amount for p in payments] == [total]


async def test_bad_json_answers_200_with_32700(payme, http):
    _u, _s, _o, _t, sim = payme
    answer = await http.post(
        URL, content=b"{not json", headers={"Authorization": sim.authorization()}
    )
    assert (answer.status_code, answer.json()["error"]["code"]) == (200, -32700)


async def test_non_object_body_answers_200_with_32600(payme, http):
    _u, _s, _o, _t, sim = payme
    answer = await rpc(http, sim, [1, 2])
    assert (answer.status_code, answer.json()["error"]["code"]) == (200, -32600)


async def test_non_string_method_with_valid_auth_answers_32600(payme, http):
    _u, _s, order_id, total, sim = payme
    body = sim.check_perform(order_id, total * 100)
    body["method"] = 5
    answer = await rpc(http, sim, body)
    assert (answer.status_code, answer.json()["error"]["code"]) == (200, -32600)


@pytest.mark.parametrize("method", ["SetFiscalData", "ChangePassword", "Nope"])
async def test_unknown_methods_answer_200_with_32601(payme, http, method):
    _u, _s, order_id, total, sim = payme
    body = sim.check_perform(order_id, total * 100)
    body["method"] = method
    answer = await rpc(http, sim, body)
    assert (answer.status_code, answer.json()["error"]["code"]) == (200, -32601)


async def test_missing_or_wrong_authorization_answers_200_with_32504(payme, http):
    _u, _s, order_id, total, sim = payme
    body = sim.check_perform(order_id, total * 100)
    missing = await rpc(http, sim, body, auth=False)
    assert (missing.status_code, missing.json()["error"]["code"]) == (200, -32504)
    wrong = await http.post(URL, json=body, headers={"Authorization": sim.authorization("bad")})
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (200, -32504)
    garbage = await http.post(URL, json=body, headers={"Authorization": "Basic !!!"})
    assert garbage.json()["error"]["code"] == -32504


async def test_non_payme_order_answers_31050_over_http(payme, http):
    unit_of_work, _s, order_id, total, sim = payme
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE orders SET payment_method = 'cash' WHERE id = :i"), {"i": order_id}
        )
    cash_order = order_id
    answer = await rpc(http, sim, sim.check_perform(cash_order, total * 100))
    assert (answer.status_code, answer.json()["error"]["code"]) == (200, -31050)


async def test_payme_callbacks_over_the_limit_get_429(payme, http, monkeypatch):
    _u, _s, order_id, _total, sim = payme

    async def ten(self, store_id=None):
        return 10

    monkeypatch.setattr(PaymeCallbacks, "callbacks_per_minute", ten)
    http.app.state.payme_throttle = ClickThrottle()
    body = sim.check_perform(order_id, 100)
    codes = [(await rpc(http, sim, body)).status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]


async def test_oversized_payme_body_is_refused_with_413(http):
    answer = await http.post(URL, content=b"{" + b" " * 20_000 + b"}")
    assert answer.status_code == 413
