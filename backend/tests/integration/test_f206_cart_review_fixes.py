from contextlib import asynccontextmanager
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.core.jobs.entities import JobContext
from app.core.jobs.registry import PRUNE_GUEST_CARTS
from app.core.messaging.fakes import FakeMessenger
from app.core.orders.cart_jobs import PRUNE_SCHEDULED_KEY
from app.infra.db.models import AuditLogRow, CartRow, JobRow, ProductRow
from app.infra.orders import cart_prune_handler, cart_prune_scheduler_factory
from app.infra.worker import schedule_on_start, worker_handlers
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f204_catalog_api import set_setting
from tests.integration.test_f206_cart_api import item, shop

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop


async def test_expired_customer_access_cookie_is_401_not_a_guest_cart(client, shop, clock):
    await register(client)
    clock.advance(timedelta(minutes=16))
    response = await client.put(item(shop["olma"]), json={"qty": 1})
    assert response.status_code == 401
    assert response.json()["code"] == "auth.session_expired"
    assert "cart_guest" not in client.cookies


async def test_missing_access_cookie_with_customer_owner_header_is_401(client, shop):
    response = await client.get("/api/cart", headers={"X-Cart-Owner": "customer"})
    assert response.status_code == 401
    assert response.json()["code"] == "auth.session_expired"


async def test_plain_guest_without_cookie_or_header_gets_a_guest_cart(client, shop):
    response = await client.put(item(shop["olma"]), json={"qty": 1})
    assert response.status_code == 200
    assert client.cookies.get("cart_guest")


async def test_lines_carry_a_step_aligned_max_qty(application, client, shop, db_session, store_id):
    await set_setting(application, db_session, store_id, "cart.max_line_qty", "10.1")
    body = (await client.put(item(shop["olma"]), json={"qty": "0.5"})).json()
    assert body["lines"][0]["max_qty"] == "10.000"


async def test_impersonated_cart_writes_are_audited_and_own_writes_are_not(
    client, shop, db_session
):
    customer_id = (await register(client)).json()["id"]
    await client.put(item(shop["olma"]), json={"qty": 1})
    client.cookies.clear()
    await f007.login(client)
    assert (await client.post(f"/api/admin/impersonate/{customer_id}")).status_code == 200
    await client.put(item(shop["anor"]), json={"qty": "0.5"})
    await client.delete(item(shop["olma"]))
    rows = (
        await db_session.scalars(
            select(AuditLogRow)
            .where(AuditLogRow.action == "cart.update")
            .order_by(AuditLogRow.created_at, AuditLogRow.id)
        )
    ).all()
    assert len(rows) == 2
    afters = sorted((r.after["product_id"], r.after["qty"]) for r in rows)
    assert afters == sorted([(shop["anor"], "0.500"), (shop["olma"], "0.000")])
    assert all(r.after["impersonator"] and r.impersonator_id for r in rows)


async def test_merge_rounds_guest_qty_down_to_the_current_step_and_drops_zero(
    client, shop, db_session
):
    await client.put(item(shop["olma"]), json={"qty": "0.75"})
    await client.put(item(shop["anor"]), json={"qty": "0.25"})
    await db_session.execute(
        update(ProductRow).where(ProductRow.id.in_([shop["olma"], shop["anor"]])).values(step=1)
    )
    await register(client)
    body = (await client.get("/api/cart")).json()
    assert body["lines"] == []
    client.cookies.clear()


async def test_merge_keeps_step_multiples_after_a_step_change(client, shop, db_session):
    await client.put(item(shop["olma"]), json={"qty": "1.75"})
    await db_session.execute(
        update(ProductRow).where(ProductRow.id == shop["olma"]).values(step=Decimal("0.5"))
    )
    await register(client)
    body = (await client.get("/api/cart")).json()
    assert [(line["product_id"], line["qty"]) for line in body["lines"]] == [
        (shop["olma"], "1.500")
    ]


async def run_prune(db_session, store_id, clock):
    @asynccontextmanager
    async def uow():
        yield db_session

    handler = cart_prune_handler(clock)
    await handler({"scheduled": True}, JobContext("j", store_id, 1, clock.now(), uow))


async def test_prune_job_deletes_idle_guest_carts_only_and_books_the_next_run(
    client, shop, db_session, store_id, clock
):
    await client.put(item(shop["olma"]), json={"qty": 1})
    client.cookies.clear()
    clock.advance(timedelta(days=29))
    await client.put(item(shop["anor"]), json={"qty": 1})
    client.cookies.clear()
    await register(client)
    await client.put(item(shop["olma"]), json={"qty": 1})
    clock.advance(timedelta(days=2))
    await run_prune(db_session, store_id, clock)
    carts = (await db_session.scalars(select(CartRow).where(CartRow.store_id == store_id))).all()
    assert len(carts) == 2
    assert sum(1 for c in carts if c.guest_token_hash is not None) == 1
    queued = (
        await db_session.scalars(select(JobRow).where(JobRow.kind == PRUNE_GUEST_CARTS))
    ).all()
    assert [j.dedupe_key for j in queued] == [PRUNE_SCHEDULED_KEY]
    assert queued[0].run_at > clock.now()


async def test_prune_schedule_is_booked_once_on_worker_start(db_session, store_id, clock):
    scheduler = cart_prune_scheduler_factory(clock)
    await scheduler(db_session).ensure_daily(store_id)
    await schedule_on_start(clock)(db_session, store_id)
    rows = (await db_session.scalars(select(JobRow).where(JobRow.kind == PRUNE_GUEST_CARTS))).all()
    assert len(rows) == 1
    assert PRUNE_GUEST_CARTS in worker_handlers(clock, FakeMessenger())


@pytest.mark.parametrize("header", ["guest", ""])
async def test_other_owner_header_values_stay_guest(client, shop, header):
    response = await client.get("/api/cart", headers={"X-Cart-Owner": header})
    assert response.status_code == 200
