import pytest
from sqlalchemy import select

from app.core.jobs.registry import DISPATCH_SWEEP
from app.infra.db.models import AuditLogRow, JobRow, UserRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import ADMIN, as_staff
from tests.integration.test_f215_packing_api import relogin
from tests.integration.test_f216_courier_api import assigned

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

SHIFT = "/api/staff/courier/shift"
COURIER = "/api/staff/courier/deliveries"


async def courier_id(db_session, store_id, username):
    return await db_session.scalar(
        select(UserRow.id).where(UserRow.store_id == store_id, UserRow.username == username)
    )


async def test_courier_goes_on_shift_audits_and_queues_a_sweep_and_repeat_is_idempotent(
    client, store_id, db_session
):
    await as_staff(client, db_session, store_id, "kur1", ["courier"])
    assert (await client.get(COURIER)).json()["on_shift"] is False
    response = await client.post(SHIFT, json={"on_shift": True})
    assert response.status_code == 200, response.text
    assert response.json() == {"on_shift": True}
    again = await client.post(SHIFT, json={"on_shift": True})
    assert again.json() == {"on_shift": True}
    assert (await client.get(COURIER)).json()["on_shift"] is True
    user_id = await courier_id(db_session, store_id, "kur1")
    audits = list(
        await db_session.scalars(
            select(AuditLogRow.after).where(
                AuditLogRow.store_id == store_id,
                AuditLogRow.entity_id == user_id,
                AuditLogRow.action == "courier.shift",
            )
        )
    )
    assert audits == [{"on_shift": True}]
    sweeps = list(
        await db_session.scalars(
            select(JobRow.id).where(JobRow.store_id == store_id, JobRow.kind == DISPATCH_SWEEP)
        )
    )
    assert len(sweeps) == 1
    off = await client.post(SHIFT, json={"on_shift": False})
    assert off.json() == {"on_shift": False}
    assert (await client.get(COURIER)).json()["on_shift"] is False


@pytest.mark.parametrize("roles", [["operator"], ["owner"], ["picker"]])
async def test_shift_is_forbidden_for_non_courier_roles(client, store_id, db_session, roles):
    await as_staff(client, db_session, store_id, "nobody", roles)
    response = await client.post(SHIFT, json={"on_shift": True})
    assert response.status_code == 403


async def test_shift_without_session_is_401(client, store_id):
    response = await client.post(SHIFT, json={"on_shift": True})
    assert response.status_code == 401


async def test_shift_with_an_invalid_session_cookie_is_401_session_expired(client, store_id):
    client.cookies.set("access_token", "not-a-token")
    response = await client.post(SHIFT, json={"on_shift": True})
    assert response.status_code == 401
    assert response.json()["code"] == "auth.session_expired"


@pytest.mark.parametrize(
    "body", [{"on_shift": True, "courier_id": "x"}, {"on_shift": "true"}, {"on_shift": 1}, {}]
)
async def test_shift_rejects_extra_fields_and_non_boolean_values(
    client, store_id, db_session, body
):
    await as_staff(client, db_session, store_id, "kur1", ["courier"])
    response = await client.post(SHIFT, json=body)
    assert response.status_code == 422


async def test_courier_picker_and_delivery_show_on_shift_and_auto(
    client, shop, store_id, db_session
):
    order, delivery = await assigned(client, shop, store_id, db_session)
    assert delivery["auto"] is False
    await relogin(client, "kur1")
    assert (await client.post(SHIFT, json={"on_shift": True})).status_code == 200
    mine = (await client.get(COURIER)).json()
    assert mine["on_shift"] is True
    assert mine["items"][0]["auto"] is False
    await relogin(client)
    couriers = (await client.get("/api/admin/couriers")).json()["items"]
    assert next(c for c in couriers if c["name"] == "kur1")["on_shift"] is True
    detail = (await client.get(f"{ADMIN}/{order['id']}")).json()
    assert detail["delivery"]["auto"] is False


async def test_shift_is_forbidden_for_a_customer(client, store_id):
    await register(client)
    response = await client.post(SHIFT, json={"on_shift": True})
    assert response.status_code == 403
