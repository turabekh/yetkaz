import httpx
import pytest

from app.infra.couriers import yandex_estimator_factory
from app.infra.yandex.fake_server import FakeYandexServer
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f204_catalog_api import set_setting
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f215_packing_api import claimed_order, relogin
from tests.integration.test_f401_yandex_api import MISSING, packed_with_customer

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop


@pytest.fixture
def server(application, monkeypatch):
    monkeypatch.setenv("YANDEX_DELIVERY_TOKEN", "test-token")
    fake = FakeYandexServer()
    application.state.yandex_estimator = yandex_estimator_factory(
        clock, lambda: httpx.AsyncClient(transport=httpx.ASGITransport(app=fake.app()))
    )
    return fake


async def api_mode(application, db_session, store_id):
    for key, value in (
        ("delivery.yandex_enabled", True),
        ("delivery.yandex_mode", "api"),
    ):
        await set_setting(application, db_session, store_id, key, value)


def url(order_id):
    return f"{ADMIN}/{order_id}/delivery/yandex/estimate"


async def packed(client, shop, store_id, db_session, application):
    order, _customer = await packed_with_customer(client, shop, store_id, db_session)
    await relogin(client)
    await api_mode(application, db_session, store_id)
    return order


async def test_estimate_returns_price_in_whole_som_eta_and_distance(
    client, shop, store_id, db_session, application, server
):
    order = await packed(client, shop, store_id, db_session, application)
    response = await client.post(url(order["id"]))
    assert response.status_code == 200, response.text
    assert response.json() == {"price": 15001, "eta_minutes": 25, "distance_meters": 3200}
    op, _params, body, _headers = server.requests[-1]
    assert op == "check-price"
    assert len(body["route_points"]) == 2


async def test_estimate_in_manual_mode_is_409_api_unavailable(
    client, shop, store_id, db_session, application, server
):
    order, _customer = await packed_with_customer(client, shop, store_id, db_session)
    await relogin(client)
    await set_setting(application, db_session, store_id, "delivery.yandex_enabled", True)
    response = await client.post(url(order["id"]))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "delivery.yandex_api_unavailable"
    assert server.requests == []


async def test_estimate_without_token_is_409_api_unavailable(
    client, shop, store_id, db_session, application, server, monkeypatch
):
    order = await packed(client, shop, store_id, db_session, application)
    monkeypatch.delenv("YANDEX_DELIVERY_TOKEN")
    response = await client.post(url(order["id"]))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "delivery.yandex_api_unavailable"


async def test_estimate_for_an_order_not_packed_is_409_not_ready(
    client, shop, store_id, db_session, application, server
):
    order, _customer, _item = await claimed_order(client, shop, store_id, db_session)
    await relogin(client)
    await api_mode(application, db_session, store_id)
    response = await client.post(url(order["id"]))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "delivery.order_not_ready"


async def test_estimate_when_yandex_is_down_is_503(
    client, shop, store_id, db_session, application, server
):
    order = await packed(client, shop, store_id, db_session, application)
    server.fail_next.append((500, {"code": "internal", "message": "down"}))
    response = await client.post(url(order["id"]))
    assert response.status_code == 503, response.text
    assert response.json()["code"] == "delivery.yandex_unavailable"


async def test_estimate_rejected_by_yandex_is_409_with_yandex_code(
    client, shop, store_id, db_session, application, server
):
    order = await packed(client, shop, store_id, db_session, application)
    server.fail_next.append((400, {"code": "no_delivery_in_zone", "message": "far"}))
    response = await client.post(url(order["id"]))
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "delivery.yandex_rejected"
    assert response.json()["fields"]["yandex_code"] == "no_delivery_in_zone"


async def test_estimate_is_401_without_a_session(client, store_id):
    assert (await client.post(url(MISSING))).status_code == 401


async def test_estimate_is_403_for_a_courier(client, store_id, db_session):
    await as_staff(client, db_session, store_id, "kur1", ["courier"])
    assert (await client.post(url(MISSING))).status_code == 403


async def test_estimate_is_403_for_a_customer(client, store_id):
    assert (await register(client)).status_code == 201
    assert (await client.post(url(MISSING))).status_code == 403
