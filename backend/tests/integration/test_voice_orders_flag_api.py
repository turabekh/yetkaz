from sqlalchemy import func, select

from app.core.clock import SystemClock
from app.infra.accounts import flags_service_factory
from app.infra.db.models import VoiceRequestRow
from tests.integration import test_f309_app_voice_api as f309
from tests.integration.test_f201_customer_accounts_api import register

clock = f309.clock
application = f309.application
client = f309.client
store_id = f309.store_id
storage = f309.storage

__all__ = ["application", "client", "clock", "storage", "store_id"]


async def set_voice_orders(db_session, store_id, enabled):
    await flags_service_factory(SystemClock())(db_session).set("voice.orders", enabled, store_id)


async def test_public_flags_show_voice_orders_off_by_default_to_signed_out_clients(
    client, store_id
):
    response = await client.get("/api/flags")
    assert response.status_code == 200
    assert response.json()["flags"]["voice.orders"] is False


async def test_public_flags_show_voice_orders_on_after_the_admin_switches_it_on(client, store_id):
    await f309.f007.login(client)
    changed = await client.put("/api/admin/flags/voice.orders", json={"enabled": True})
    assert changed.status_code == 200, changed.text
    client.cookies.clear()
    flags = (await client.get("/api/flags")).json()["flags"]
    assert flags["voice.orders"] is True
    assert flags["orders.enabled"] is True


async def test_upload_while_the_flag_is_off_is_refused_as_app_disabled(
    client, storage, store_id, db_session
):
    await register(client)
    response = await f309.upload(client)
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "voice.app_disabled"
    assert storage.files == {}
    assert await db_session.scalar(select(func.count()).select_from(VoiceRequestRow)) == 0


async def test_upload_is_accepted_once_the_flag_is_on(client, storage, store_id, db_session):
    await set_voice_orders(db_session, store_id, True)
    await register(client)
    response = await f309.upload(client)
    assert response.status_code == 201, response.text
    assert len(storage.files) == 1


async def test_an_existing_request_can_still_be_polled_after_the_flag_goes_off(
    client, storage, store_id, db_session
):
    await set_voice_orders(db_session, store_id, True)
    await register(client)
    request_id = (await f309.upload(client)).json()["id"]
    await set_voice_orders(db_session, store_id, False)
    shown = await client.get(f"/api/voice/requests/{request_id}")
    assert shown.status_code == 200, shown.text
    assert shown.json()["id"] == request_id
    current = await client.get("/api/voice/requests/current")
    assert current.status_code == 200, current.text
    assert current.json()["id"] == request_id
    refused = await f309.upload(client)
    assert refused.status_code == 409
    assert refused.json()["code"] == "voice.app_disabled"
