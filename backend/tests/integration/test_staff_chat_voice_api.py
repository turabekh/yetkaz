import pytest
from sqlalchemy import select

from app.api.upload_limit import VOICE_UPLOAD_LIMIT
from app.core.ids import new_id
from app.core.jobs.registry import ORDER_CHAT_ALERT
from app.infra.db.models import JobRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import as_staff
from tests.integration.test_f215_packing_api import relogin
from tests.integration.test_f216_courier_api import assigned
from tests.integration.test_f220_operations_api import orders_placed
from tests.integration.test_order_chat_alerts import CUSTOMER, scene
from tests.integration.test_order_chat_api import OGG, as_customer, mine, setting, staff, stored

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop


async def speak(client, order, data=OGG, duration_ms=2000, client_id=None, mime="audio/ogg"):
    return await client.post(
        staff(order) + "/voice",
        files={"audio": ("voice.ogg", data, mime)},
        data={"duration_ms": str(duration_ms), "client_id": client_id or new_id()},
    )


async def test_staff_voice_message_appears_in_both_threads_as_voice_from_the_store(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    await relogin(client)
    sent = await speak(client, order, mime="audio/ogg; codecs=opus", client_id="sv-1")
    assert sent.status_code == 201, sent.text
    body = sent.json()
    staff_url = f"/api/staff/orders/{order['id']}/messages/{body['id']}/audio"
    own_url = f"/api/orders/{order['id']}/messages/{body['id']}/audio"
    assert (body["sender"], body["kind"], body["text"], body["mine"], body["client_id"]) == (
        "store",
        "voice",
        None,
        True,
        "sv-1",
    )
    assert (body["audio_url"], body["duration_ms"]) == (staff_url, 2000)
    seen = (await client.get(staff(order))).json()["messages"]
    assert [(m["sender"], m["kind"], m["audio_url"], m["mine"]) for m in seen] == [
        ("store", "voice", staff_url, True)
    ]
    heard = await client.get(staff_url)
    assert (heard.status_code, heard.content) == (200, OGG)
    as_customer(client, customer)
    thread = (await client.get(mine(order))).json()["messages"]
    assert [
        (m["sender"], m["kind"], m["audio_url"], m["duration_ms"], m["mine"]) for m in thread
    ] == [("store", "voice", own_url, 2000, False)]


async def test_customer_downloads_the_audio_of_a_staff_voice_message_on_their_order(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    await relogin(client)
    message_id = (await speak(client, order)).json()["id"]
    as_customer(client, customer)
    heard = await client.get(f"/api/orders/{order['id']}/messages/{message_id}/audio")
    assert (heard.status_code, heard.content) == (200, OGG)
    assert heard.headers["content-type"] == "audio/ogg"
    assert heard.headers["cache-control"] == "private, max-age=3600"


@pytest.mark.parametrize(
    ("data", "duration_ms", "mime"),
    [
        (OGG, 499, "audio/ogg"),
        (OGG, 60_001, "audio/ogg"),
        (b"", 2000, "audio/ogg"),
        (OGG, 2000, "audio/wav"),
        (b"not audio at all", 2000, "audio/ogg"),
    ],
)
async def test_staff_voice_with_invalid_audio_is_refused_and_nothing_is_stored(
    client, shop, store_id, db_session, data, duration_ms, mime
):
    (order,), _ = await orders_placed(client, shop, 1)
    await relogin(client)
    refused = await speak(client, order, data=data, duration_ms=duration_ms, mime=mime)
    assert (refused.status_code, refused.json()["code"]) == (422, "chat.audio_invalid")
    assert await stored(db_session, order) == 0


async def test_staff_voice_upload_over_the_size_limit_is_refused_before_parsing(
    client, shop, store_id, db_session
):
    (order,), _ = await orders_placed(client, shop, 1)
    await relogin(client)
    refused = await speak(client, order, data=OGG + b"\x00" * VOICE_UPLOAD_LIMIT)
    assert (refused.status_code, refused.json()["code"]) == (422, "voice.too_large")
    assert await stored(db_session, order) == 0


async def test_courier_sends_voice_only_on_an_order_assigned_to_them(
    client, shop, store_id, db_session
):
    order, _ = await assigned(client, shop, store_id, db_session)
    await as_staff(client, db_session, store_id, "kur2", ["courier"])
    refused = await speak(client, order)
    assert (refused.status_code, refused.json()["code"]) == (404, "order.not_found")
    assert await stored(db_session, order) == 0
    await relogin(client, "kur1")
    assert (await speak(client, order)).status_code == 201
    await as_staff(client, db_session, store_id, "cash1", ["cashier"])
    assert (await speak(client, order)).status_code == 403


async def test_staff_voice_with_the_same_client_id_is_stored_once(
    client, shop, store_id, db_session
):
    (order,), _ = await orders_placed(client, shop, 1)
    await relogin(client)
    first = await speak(client, order, client_id="sv-1")
    again = await speak(client, order, data=OGG + b"other", client_id="sv-1")
    assert again.status_code == 201
    assert again.json()["id"] == first.json()["id"]
    assert await stored(db_session, order) == 1
    assert (await client.get(first.json()["audio_url"])).content == OGG


async def test_staff_voice_follows_the_rate_limit_and_chat_disabled_rules(
    client, shop, store_id, db_session
):
    (order,), _ = await orders_placed(client, shop, 1)
    await relogin(client)
    await setting(client, "chat.max_per_10_minutes", 1)
    assert (await speak(client, order)).status_code == 201
    refused = await speak(client, order)
    assert (refused.status_code, refused.json()["code"]) == (429, "chat.too_many")
    await setting(client, "chat.enabled", False)
    refused = await speak(client, order)
    assert (refused.status_code, refused.json()["code"]) == (409, "chat.disabled")
    assert await stored(db_session, order) == 1


async def test_staff_voice_enqueues_one_alert_job_and_the_customer_alert_names_a_voice_message(
    application, client, shop, store_id, db_session, clock
):
    made, order = await scene(application, client, shop, store_id, db_session, clock)
    await setting(client, "telegram.webapp_url", "https://shop.example/app")
    sent = await speak(client, order, client_id="sv-1")
    assert sent.status_code == 201, sent.text
    assert (await speak(client, order, client_id="sv-1")).status_code == 201
    message_id = sent.json()["id"]
    jobs = await db_session.scalars(
        select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == ORDER_CHAT_ALERT)
    )
    assert [(j.payload["message_id"], j.dedupe_key) for j in jobs] == [
        (message_id, f"order.chat_alert:{message_id}")
    ]
    await made.link_customer(CUSTOMER, "ru")
    (alert,) = await made.run(message_id)
    assert alert.chat_id == CUSTOMER
    assert alert.text == f"Заказ №{order['number']}: сообщение от магазина: голосовое сообщение"
    ((button,),) = alert.keyboard.rows
    assert button.webapp_url == f"https://shop.example/app/orders/{order['id']}"
