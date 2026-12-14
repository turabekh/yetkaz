from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.ids import new_id
from app.infra.db.models import OrderMessageRow
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import as_staff
from tests.integration.test_f215_packing_api import relogin
from tests.integration.test_f216_courier_api import assigned
from tests.integration.test_f220_operations_api import orders_placed

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

UNREAD = "/api/staff/chat/unread"


def mine(order):
    return f"/api/orders/{order['id']}/messages"


def staff(order):
    return f"/api/staff/orders/{order['id']}/messages"


def as_customer(client, cookies):
    client.cookies.clear()
    client.cookies.update(cookies)


async def say(client, url, text, client_id=None):
    return await client.post(url, json={"text": text, "client_id": client_id or new_id()})


async def stored(db_session, order):
    return await db_session.scalar(
        select(func.count())
        .select_from(OrderMessageRow)
        .where(OrderMessageRow.order_id == order["id"])
    )


async def setting(client, key, value):
    response = await client.put(f"/api/admin/settings/{key}", json={"value": value})
    assert response.status_code == 200, response.text


async def test_customer_sends_a_message_and_reads_it_back_in_the_thread(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    sent = await say(client, mine(order), "  Salom, non bormi?  ")
    assert sent.status_code == 201, sent.text
    body = sent.json()
    assert set(body) == {
        "id",
        "sender",
        "kind",
        "text",
        "audio_url",
        "duration_ms",
        "created_at",
        "read",
        "mine",
        "client_id",
    }
    assert (body["sender"], body["kind"], body["text"]) == ("customer", "text", "Salom, non bormi?")
    assert (body["audio_url"], body["duration_ms"], body["read"], body["mine"]) == (
        None,
        None,
        False,
        True,
    )
    thread = (await client.get(mine(order))).json()
    assert set(thread) == {"messages", "can_send", "closed_reason", "store_phone"}
    assert [m["id"] for m in thread["messages"]] == [body["id"]]
    assert (thread["can_send"], thread["closed_reason"]) == (True, None)


async def test_same_client_id_returns_the_existing_message_without_a_duplicate(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    first = await say(client, mine(order), "Salom", "c-1")
    again = await say(client, mine(order), "Salom", "c-1")
    assert again.status_code == 201
    assert again.json()["id"] == first.json()["id"]
    assert await stored(db_session, order) == 1


async def test_database_rejects_a_second_row_with_the_same_sender_and_client_id(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    await say(client, mine(order), "Salom", "c-1")
    row = await db_session.scalar(
        select(OrderMessageRow).where(OrderMessageRow.order_id == order["id"])
    )
    db_session.add(
        OrderMessageRow(
            id=new_id(),
            store_id=store_id,
            order_id=order["id"],
            sender="customer",
            sender_user_id=row.sender_user_id,
            kind="text",
            body="x",
            client_id="c-1",
            created_at=row.created_at,
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


async def test_another_customer_gets_404_on_read_and_send(client, shop, store_id, db_session):
    (order,), _ = await orders_placed(client, shop, 1)
    assert (await register(client, phone="+998901112299")).status_code in (200, 201)
    read = await client.get(mine(order))
    assert (read.status_code, read.json()["code"]) == (404, "order.not_found")
    sent = await say(client, mine(order), "Salom")
    assert (sent.status_code, sent.json()["code"]) == (404, "order.not_found")
    assert await stored(db_session, order) == 0


async def test_staff_reply_reaches_the_customer_and_read_flags_change_on_each_side(
    client, shop, store_id, db_session, clock
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    await say(client, mine(order), "Salom")
    clock.advance(timedelta(seconds=5))
    await relogin(client)
    seen = (await client.get(staff(order))).json()
    assert [(m["text"], m["mine"], m["read"]) for m in seen["messages"]] == [("Salom", False, True)]
    reply = await say(client, staff(order), "Bor, olib boramiz")
    assert reply.status_code == 201, reply.text
    assert (reply.json()["sender"], reply.json()["mine"], reply.json()["read"]) == (
        "store",
        True,
        False,
    )
    as_customer(client, customer)
    thread = (await client.get(mine(order))).json()
    assert [(m["text"], m["sender"], m["mine"], m["read"]) for m in thread["messages"]] == [
        ("Salom", "customer", True, True),
        ("Bor, olib boramiz", "store", False, True),
    ]
    await relogin(client)
    after = (await client.get(staff(order))).json()
    assert [m["read"] for m in after["messages"]] == [True, True]


async def test_unread_counts_on_the_customer_order_list_and_the_staff_unread_feed(
    client, shop, store_id, db_session, clock
):
    (first, second), customer = await orders_placed(client, shop, 2)
    as_customer(client, customer)
    await say(client, mine(first), "Birinchi")
    clock.advance(timedelta(seconds=5))
    await say(client, mine(second), "Ikkinchi")
    clock.advance(timedelta(seconds=5))
    await say(client, mine(second), "Uchinchi")
    await relogin(client)
    unread = (await client.get(UNREAD)).json()
    assert set(unread) == {"total", "orders"}
    assert unread["total"] == 3
    assert [
        (o["order_id"], o["order_number"], o["unread"], o["last_text"]) for o in unread["orders"]
    ] == [
        (second["id"], second["number"], 2, "Uchinchi"),
        (first["id"], first["number"], 1, "Birinchi"),
    ]
    assert set(unread["orders"][0]) == {
        "order_id",
        "order_number",
        "customer_name",
        "unread",
        "last_text",
        "last_at",
    }
    await say(client, staff(first), "Javob 1")
    await say(client, staff(first), "Javob 2")
    as_customer(client, customer)
    listed = (await client.get("/api/orders")).json()["items"]
    assert {o["id"]: o["unread_messages"] for o in listed} == {first["id"]: 2, second["id"]: 0}
    assert (await client.get(f"/api/orders/{first['id']}")).json()["unread_messages"] == 2
    await client.get(mine(first))
    assert (await client.get(f"/api/orders/{first['id']}")).json()["unread_messages"] == 0
    await relogin(client)
    await client.get(staff(second))
    after_one = (await client.get(UNREAD)).json()
    assert (after_one["total"], [o["order_id"] for o in after_one["orders"]]) == (1, [first["id"]])
    await client.get(staff(first))
    left = (await client.get(UNREAD)).json()
    assert (left["total"], left["orders"]) == (0, [])


async def test_courier_sees_and_sends_only_on_orders_assigned_to_them(
    client, shop, store_id, db_session
):
    order, _ = await assigned(client, shop, store_id, db_session)
    await say(client, staff(order), "Kuryer yo'lda")
    await relogin(client, "kur1")
    thread = await client.get(staff(order))
    assert thread.status_code == 200, thread.text
    assert (await say(client, staff(order), "Yetib keldim")).status_code == 201
    await as_staff(client, db_session, store_id, "kur2", ["courier"])
    read = await client.get(staff(order))
    assert (read.status_code, read.json()["code"]) == (404, "order.not_found")
    sent = await say(client, staff(order), "Salom")
    assert (sent.status_code, sent.json()["code"]) == (404, "order.not_found")
    assert (await client.get(UNREAD)).json() == {"total": 0, "orders": []}


async def test_courier_unread_covers_only_their_orders_and_cashier_is_forbidden(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    await say(client, mine(order), "Salom")
    assert (await client.get(UNREAD)).status_code == 403
    await as_staff(client, db_session, store_id, "kur3", ["courier"])
    assert (await client.get(UNREAD)).json() == {"total": 0, "orders": []}
    await as_staff(client, db_session, store_id, "pick3", ["picker"])
    assert (await client.get(UNREAD)).json()["total"] == 1
    await as_staff(client, db_session, store_id, "cash3", ["cashier"])
    assert (await client.get(UNREAD)).status_code == 403
    assert (await client.get(staff(order))).status_code == 403
    client.cookies.clear()
    assert (await client.get(UNREAD)).status_code == 401


@pytest.mark.parametrize("text", ["", "   ", "a" * 1001])
async def test_text_must_have_1_to_1000_characters_after_trimming(
    client, shop, store_id, db_session, text
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    refused = await say(client, mine(order), text)
    assert (refused.status_code, refused.json()["code"]) == (422, "chat.text_invalid")
    assert (await say(client, mine(order), "a" * 1000)).status_code == 201
    assert await stored(db_session, order) == 1


async def test_chat_disabled_setting_refuses_sends_and_reports_the_reason(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    await relogin(client)
    await setting(client, "chat.enabled", False)
    refused = await say(client, staff(order), "Salom")
    assert (refused.status_code, refused.json()["code"]) == (409, "chat.disabled")
    as_customer(client, customer)
    thread = (await client.get(mine(order))).json()
    assert (thread["can_send"], thread["closed_reason"]) == (False, "disabled")
    refused = await say(client, mine(order), "Salom")
    assert (refused.status_code, refused.json()["code"]) == (409, "chat.disabled")
    assert await stored(db_session, order) == 0


async def test_chat_closes_once_the_hours_after_cancellation_pass(
    client, shop, store_id, db_session, clock
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    cancelled = await client.post(f"/api/orders/{order['id']}/cancel", json={})
    assert cancelled.status_code == 200, cancelled.text
    assert (await say(client, mine(order), "Nega bekor bo'ldi?")).status_code == 201
    clock.advance(timedelta(hours=23))
    await relogin(client)
    assert (await client.get(staff(order))).json()["can_send"] is True
    clock.advance(timedelta(hours=1, minutes=1))
    await relogin(client)
    thread = (await client.get(staff(order))).json()
    assert (thread["can_send"], thread["closed_reason"]) == (False, "closed")
    assert len(thread["messages"]) == 1
    refused = await say(client, staff(order), "Kechirasiz")
    assert (refused.status_code, refused.json()["code"]) == (409, "chat.closed")
    assert await stored(db_session, order) == 1


async def test_rate_limit_is_per_sender_per_order_and_frees_up_after_ten_minutes(
    client, shop, store_id, db_session, clock
):
    (first, second), customer = await orders_placed(client, shop, 2)
    await relogin(client)
    await setting(client, "chat.max_per_10_minutes", 2)
    assert (await say(client, staff(first), "1")).status_code == 201
    assert (await say(client, staff(first), "2", "kept")).status_code == 201
    refused = await say(client, staff(first), "3")
    assert (refused.status_code, refused.json()["code"]) == (429, "chat.too_many")
    assert (await say(client, staff(first), "2", "kept")).status_code == 201
    assert (await say(client, staff(second), "1")).status_code == 201
    as_customer(client, customer)
    assert (await say(client, mine(first), "1")).status_code == 201
    clock.advance(timedelta(minutes=11))
    await relogin(client)
    assert (await say(client, staff(first), "3")).status_code == 201
    assert await stored(db_session, first) == 4


OGG = b"OggS" + b"\x00" * 64


async def speak(client, order, data=OGG, duration_ms=2000, client_id=None, mime="audio/ogg"):
    return await client.post(
        mine(order) + "/voice",
        files={"audio": ("voice.ogg", data, mime)},
        data={"duration_ms": str(duration_ms), "client_id": client_id or new_id()},
    )


async def test_voice_message_appears_in_both_threads_with_the_readers_audio_url(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    sent = await speak(client, order, mime="audio/ogg; codecs=opus")
    assert sent.status_code == 201, sent.text
    body = sent.json()
    own_url = f"/api/orders/{order['id']}/messages/{body['id']}/audio"
    staff_url = f"/api/staff/orders/{order['id']}/messages/{body['id']}/audio"
    assert (body["kind"], body["text"], body["audio_url"], body["duration_ms"], body["mine"]) == (
        "voice",
        None,
        own_url,
        2000,
        True,
    )
    thread = (await client.get(mine(order))).json()
    assert [(m["id"], m["audio_url"]) for m in thread["messages"]] == [(body["id"], own_url)]
    heard = await client.get(own_url)
    assert (heard.status_code, heard.content) == (200, OGG)
    assert heard.headers["content-type"] == "audio/ogg"
    assert heard.headers["cache-control"] == "private, max-age=3600"
    await relogin(client)
    seen = (await client.get(staff(order))).json()
    assert [(m["kind"], m["audio_url"], m["duration_ms"], m["mine"]) for m in seen["messages"]] == [
        ("voice", staff_url, 2000, False)
    ]
    heard = await client.get(staff_url)
    assert (heard.status_code, heard.content) == (200, OGG)
    assert heard.headers["cache-control"] == "private, max-age=3600"
    assert (await client.post(staff(order) + "/voice")).status_code in (404, 405)


async def test_another_customer_gets_404_on_voice_upload_and_audio_download(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    sent = (await speak(client, order)).json()
    client.cookies.clear()
    assert (await client.get(sent["audio_url"])).status_code == 401
    assert (await register(client, phone="+998901112298")).status_code in (200, 201)
    heard = await client.get(sent["audio_url"])
    assert (heard.status_code, heard.json()["code"]) == (404, "order.not_found")
    refused = await speak(client, order)
    assert (refused.status_code, refused.json()["code"]) == (404, "order.not_found")
    assert await stored(db_session, order) == 1


async def test_courier_not_assigned_to_the_order_cannot_download_its_audio(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    sent = (await speak(client, order)).json()
    await as_staff(client, db_session, store_id, "kur4", ["courier"])
    heard = await client.get(f"/api/staff/orders/{order['id']}/messages/{sent['id']}/audio")
    assert (heard.status_code, heard.json()["code"]) == (404, "order.not_found")
    await as_staff(client, db_session, store_id, "cash4", ["cashier"])
    heard = await client.get(f"/api/staff/orders/{order['id']}/messages/{sent['id']}/audio")
    assert heard.status_code == 403


async def test_audio_download_of_a_text_message_or_unknown_id_is_404(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    text_id = (await say(client, mine(order), "Salom")).json()["id"]
    for message_id in (text_id, new_id()):
        heard = await client.get(f"{mine(order)}/{message_id}/audio")
        assert (heard.status_code, heard.json()["code"]) == (404, "chat.audio_not_found")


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
async def test_voice_with_bad_duration_empty_file_or_unsupported_audio_is_refused(
    client, shop, store_id, db_session, data, duration_ms, mime
):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    refused = await speak(client, order, data=data, duration_ms=duration_ms, mime=mime)
    assert (refused.status_code, refused.json()["code"]) == (422, "chat.audio_invalid")
    assert await stored(db_session, order) == 0
    assert (await speak(client, order, duration_ms=500)).status_code == 201
    assert (await speak(client, order, duration_ms=60_000)).status_code == 201


async def test_voice_with_the_same_client_id_is_stored_once(client, shop, store_id, db_session):
    (order,), customer = await orders_placed(client, shop, 1)
    as_customer(client, customer)
    first = await speak(client, order, client_id="v-1")
    again = await speak(client, order, data=OGG + b"other", client_id="v-1")
    assert again.status_code == 201
    assert again.json()["id"] == first.json()["id"]
    assert await stored(db_session, order) == 1
    assert (await client.get(first.json()["audio_url"])).content == OGG


async def test_voice_follows_the_chat_disabled_and_rate_limit_rules(
    client, shop, store_id, db_session
):
    (order,), customer = await orders_placed(client, shop, 1)
    await relogin(client)
    await setting(client, "chat.max_per_10_minutes", 1)
    as_customer(client, customer)
    assert (await speak(client, order)).status_code == 201
    refused = await speak(client, order)
    assert (refused.status_code, refused.json()["code"]) == (429, "chat.too_many")
    await relogin(client)
    await setting(client, "chat.enabled", False)
    as_customer(client, customer)
    refused = await speak(client, order)
    assert (refused.status_code, refused.json()["code"]) == (409, "chat.disabled")
    assert await stored(db_session, order) == 1
