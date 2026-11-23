from datetime import UTC, datetime

from app.core.ids import new_id
from app.core.voice.intake import audio_key
from app.infra.db.repos.voice import SqlRetentionRepo
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import as_staff
from tests.integration.test_f306_operator_api import BASE, customer, waiting

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

PURGED_AT = datetime(2026, 11, 20, 6, 0, tzinfo=UTC)


async def test_after_a_purge_detail_has_no_audio_url_and_audio_is_404(
    client, application, shop, store_id, db_session
):
    ali = await customer(db_session, store_id)
    key = audio_key(store_id, new_id())
    storage = application.state.file_storage
    await storage.put(key, b"OggS-voice", "audio/ogg")
    request_id = await waiting(db_session, store_id, ali, audio=key)
    await storage.delete(key)
    assert (
        await SqlRetentionRepo(db_session).mark_audio_deleted(store_id, [request_id], PURGED_AT)
        == 1
    )
    await as_staff(client, db_session, store_id, "oper311", ["operator"])

    detail = (await client.get(f"{BASE}/requests/{request_id}")).json()

    assert detail["audio_url"] is None
    assert detail["audio_deleted_at"] is not None
    assert datetime.fromisoformat(detail["audio_deleted_at"].replace("Z", "+00:00")) == PURGED_AT
    missing = await client.get(f"{BASE}/requests/{request_id}/audio")
    assert missing.status_code == 404
    assert missing.json()["code"] == "voice.audio_missing"
