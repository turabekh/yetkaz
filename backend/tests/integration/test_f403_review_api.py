from sqlalchemy import select

from app.infra.db.models import JobRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f007_auth_api import login
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f215_packing_api import packed_order

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop


async def queued(db_session, store_id, kind):
    rows = await db_session.scalars(
        select(JobRow).where(
            JobRow.store_id == store_id, JobRow.kind == kind, JobRow.status == "queued"
        )
    )
    return list(rows.all())


async def test_turning_auto_dispatch_on_kicks_the_sweep(client, db_session, store_id):
    await login(client)
    off = await client.put("/api/admin/settings/dispatch.auto_enabled", json={"value": False})
    assert off.status_code == 200
    assert await queued(db_session, store_id, "dispatch.sweep") == []
    on = await client.put("/api/admin/settings/dispatch.auto_enabled", json={"value": True})
    assert on.status_code == 200
    [job] = await queued(db_session, store_id, "dispatch.sweep")
    assert job.dedupe_key == "dispatch.sweep:kick"


async def test_real_pack_enqueues_dispatch_auto_for_the_order(client, shop, store_id, db_session):
    await login(client)
    on = await client.put("/api/admin/settings/dispatch.auto_enabled", json={"value": True})
    assert on.status_code == 200
    order = await packed_order(client, shop, store_id, db_session)
    jobs = await queued(db_session, store_id, "dispatch.auto")
    assert [j.payload["order_id"] for j in jobs] == [order["id"]]
    assert jobs[0].dedupe_key == f"dispatch.auto:{order['id']}"
