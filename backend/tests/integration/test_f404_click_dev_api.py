from sqlalchemy import select

from app.core.clock import SystemClock
from app.infra.accounts import flags_service_factory
from app.infra.db.models import AuditLogRow, OrderRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import as_staff
from tests.integration.test_f404_click_checkout_api import click_keys, click_order

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop
click_keys = click_keys

SIMULATE = "/api/admin/dev/click/simulate"


async def dev_page_on(db_session, store_id):
    await flags_service_factory(SystemClock())(db_session).set("admin.dev_page", True, store_id)


async def owner_with_click_order(client, shop, db_session, store_id):
    await dev_page_on(db_session, store_id)
    order = await click_order(client, shop, db_session, store_id)
    client.cookies.clear()
    await f007.login(client)
    return order


async def test_simulated_click_payment_runs_the_real_callbacks_and_pays_the_order(
    client, shop, store_id, db_session, click_keys
):
    order = await owner_with_click_order(client, shop, db_session, store_id)
    response = await client.post(SIMULATE, json={"order_id": order["id"]})
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["prepare"]["error"], result["complete"]["error"]) == (0, 0)
    row = await db_session.scalar(
        select(OrderRow).where(OrderRow.id == order["id"]).execution_options(populate_existing=True)
    )
    assert (row.amount_paid, row.payment_status) == (order["total"], "paid")
    audit = await db_session.scalar(
        select(AuditLogRow).where(
            AuditLogRow.action == "dev.click_simulated", AuditLogRow.entity_id == order["id"]
        )
    )
    assert audit is not None
    again = await client.post(SIMULATE, json={"order_id": order["id"]})
    assert again.status_code == 409, again.text
    assert again.json()["code"] == "payment.click_unavailable"


async def test_simulation_is_refused_outside_dev_and_test(
    client, shop, store_id, db_session, click_keys, application, monkeypatch
):
    order = await owner_with_click_order(client, shop, db_session, store_id)
    monkeypatch.setattr(application.state, "app_env", "production")
    response = await client.post(SIMULATE, json={"order_id": order["id"]})
    assert response.status_code == 404
    assert response.json()["code"] == "dev.unavailable"


async def test_simulation_without_click_keys_is_409(
    client, shop, store_id, db_session, monkeypatch
):
    await dev_page_on(db_session, store_id)
    await f007.login(client)
    monkeypatch.delenv("CLICK_SECRET_KEY", raising=False)
    response = await client.post(
        SIMULATE, json={"order_id": "00000000-0000-0000-0000-000000000001"}
    )
    assert response.status_code == 409
    assert response.json()["code"] == "payment.click_unavailable"


async def test_operator_cannot_simulate(client, store_id, db_session):
    await as_staff(client, db_session, store_id, "oper1", ["operator"])
    response = await client.post(
        SIMULATE, json={"order_id": "00000000-0000-0000-0000-000000000001"}
    )
    assert response.status_code == 403
