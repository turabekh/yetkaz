from sqlalchemy import select, update

from app.core.catalog.search import normalise_search_text
from app.core.ids import new_id
from app.core.voice.entities import VoiceStatus
from app.core.voice.intake import audio_key
from app.infra.db.models import (
    JobRow,
    ProductRow,
    StoreRow,
    UserRow,
    VoiceProposalRow,
    VoiceRequestRow,
)
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f204_catalog_api import add_category, add_product, set_setting
from tests.integration.test_f208_delivery_api import shop
from tests.integration.test_f210_admin_orders_api import as_staff
from tests.integration.test_f220_operations_api import orders_placed

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id
shop = shop

BASE = "/api/staff/voice"


async def customer(db_session, store_id, name="Ali"):
    user_id = new_id()
    db_session.add(
        UserRow(
            id=user_id,
            store_id=store_id,
            username=None,
            password_hash="x",
            roles=["customer"],
            full_name=name,
            phone="+998901110022",
            telegram_id=int(user_id[-8:], 16) % 10**9 + 10**9,
        )
    )
    await db_session.flush()
    return user_id


async def waiting(db_session, store_id, user_id, lines=None, audio=None):
    request_id = new_id()
    db_session.add(
        VoiceRequestRow(
            id=request_id,
            store_id=store_id,
            user_id=user_id,
            telegram_chat_id=500,
            telegram_message_id=int(request_id[-8:], 16),
            telegram_file_id="f",
            telegram_file_unique_id=request_id,
            duration_seconds=9,
            status=VoiceStatus.NEEDS_OPERATOR.value,
            error="unknown_items",
            audio_key=audio,
            parsed={"intent": "order", "items": [], "lines": lines or []},
        )
    )
    await db_session.flush()
    return request_id


def endpoints(request_id, product_id):
    return [
        ("get", f"{BASE}/queue", None),
        ("get", f"{BASE}/queue/version", None),
        ("get", f"{BASE}/requests/{request_id}", None),
        ("get", f"{BASE}/requests/{request_id}/audio", None),
        ("post", f"{BASE}/requests/{request_id}/claim", {}),
        ("post", f"{BASE}/requests/{request_id}/release", None),
        ("put", f"{BASE}/requests/{request_id}/lines", {"lines": []}),
        ("post", f"{BASE}/requests/{request_id}/send", None),
        ("post", f"{BASE}/requests/{request_id}/dismiss", {"reason": "spam"}),
        ("get", f"{BASE}/products?q=olma", None),
    ]


async def hit(client, method, url, payload):
    if payload is None:
        return await getattr(client, method)(url)
    return await getattr(client, method)(url, json=payload)


async def test_picker_courier_and_customer_get_403_and_anonymous_401_on_every_endpoint(
    client, shop, store_id, db_session
):
    _, customer_cookies = await orders_placed(client, shop, 1)
    ali = await customer(db_session, store_id)
    request_id = await waiting(db_session, store_id, ali)
    calls = endpoints(request_id, shop["olma"])
    client.cookies.update(customer_cookies)
    for method, url, payload in calls:
        assert (await hit(client, method, url, payload)).status_code == 403, url
    for username, roles in (("pick6", ["picker"]), ("kur6", ["courier"])):
        await as_staff(client, db_session, store_id, username, roles)
        for method, url, payload in calls:
            assert (await hit(client, method, url, payload)).status_code == 403, (username, url)
    client.cookies.clear()
    for method, url, payload in calls:
        assert (await hit(client, method, url, payload)).status_code == 401, url


async def test_operator_owner_and_admin_can_read_the_queue_and_request(
    client, shop, store_id, db_session
):
    ali = await customer(db_session, store_id)
    request_id = await waiting(db_session, store_id, ali)
    for username, roles in (("oper6", ["operator"]), ("own6", ["owner"]), ("adm6", ["admin"])):
        await as_staff(client, db_session, store_id, username, roles)
        queue = await client.get(f"{BASE}/queue")
        assert queue.status_code == 200, (username, queue.text)
        assert request_id in [i["id"] for i in queue.json()["items"]]
        assert set(queue.json()["config"]) == {"sound", "attention_minutes", "claim_minutes"}
        detail = await client.get(f"{BASE}/requests/{request_id}")
        assert detail.status_code == 200, (username, detail.text)
        assert detail.json()["customer"]["first_name"] == "Ali"


async def test_request_from_another_store_is_not_found(client, shop, store_id, db_session):
    other = new_id()
    db_session.add(StoreRow(id=other, name="Boshqa", slug=f"b{other[-8:]}"))
    await db_session.flush()
    ali = await customer(db_session, other)
    request_id = await waiting(db_session, other, ali)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    assert (await client.get(f"{BASE}/requests/{request_id}")).status_code == 404
    assert (await client.post(f"{BASE}/requests/{request_id}/claim", json={})).status_code == 404
    queue = (await client.get(f"{BASE}/queue")).json()
    assert request_id not in [i["id"] for i in queue["items"]]


async def test_bad_uuid_misaligned_qty_and_inactive_product_get_422(
    client, shop, store_id, db_session
):
    food = await add_category(db_session, store_id, "Eski")
    gone = await add_product(db_session, store_id, "Eski olma", food, active=False)
    ali = await customer(db_session, store_id)
    request_id = await waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    assert (await client.get(f"{BASE}/requests/not-a-uuid")).status_code == 422
    assert (await client.post(f"{BASE}/requests/123/send")).status_code == 422
    lines = f"{BASE}/requests/{request_id}/lines"
    bad_id = await client.put(lines, json={"lines": [{"product_id": "x", "qty": "1"}]})
    assert bad_id.status_code == 422
    for qty in ("NaN", "Infinity", "0", "-1"):
        response = await client.put(
            lines, json={"lines": [{"product_id": shop["olma"], "qty": qty}]}
        )
        assert response.status_code == 422, qty
    step = await client.put(lines, json={"lines": [{"product_id": shop["olma"], "qty": "0.1"}]})
    assert step.status_code == 422
    assert step.json()["fields"] == {"lines.0": "qty_step"}
    inactive = await client.put(lines, json={"lines": [{"product_id": gone, "qty": "1"}]})
    assert inactive.status_code == 422
    assert inactive.json()["fields"] == {"lines.0": "product_unavailable"}


async def test_audio_is_served_as_ogg_and_404_once_the_file_is_gone(
    client, application, shop, store_id, db_session
):
    ali = await customer(db_session, store_id)
    request_id = new_id()
    key = audio_key(store_id, request_id)
    storage = application.state.file_storage
    await storage.put(key, b"OggS-voice", "audio/ogg")
    db_request = await waiting(db_session, store_id, ali, audio=key)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    detail = (await client.get(f"{BASE}/requests/{db_request}")).json()
    assert detail["audio_url"] == f"{BASE}/requests/{db_request}/audio"
    audio = await client.get(detail["audio_url"])
    assert audio.status_code == 200
    assert audio.headers["content-type"] == "audio/ogg"
    assert audio.content == b"OggS-voice"
    await storage.delete(key)
    missing = await client.get(detail["audio_url"])
    assert missing.status_code == 404
    assert missing.json()["code"] == "voice.audio_missing"


async def test_send_creates_open_proposal_with_sure_lines_and_queues_send_then_already_sent(
    client, shop, store_id, db_session
):
    ali = await customer(db_session, store_id)
    unknown = {"item": {"phrase": "nimadir"}, "status": "unknown", "qty": None}
    request_id = await waiting(db_session, store_id, ali, [unknown])
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    claimed = await client.post(f"{BASE}/requests/{request_id}/claim", json={})
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["claimed_by_me"] is True
    saved = await client.put(
        f"{BASE}/requests/{request_id}/lines",
        json={"lines": [{"phrase": "nimadir", "product_id": shop["anor"], "qty": "1.5"}]},
    )
    assert saved.status_code == 200, saved.text
    (restored,) = saved.json()["operator_lines"]
    assert (restored["phrase"], restored["product_id"], restored["qty"]) == (
        "nimadir",
        shop["anor"],
        "1.5",
    )
    sent = await client.post(f"{BASE}/requests/{request_id}/send")
    assert sent.status_code == 200, sent.text
    assert sent.json()["already_sent"] is False
    proposal_id = sent.json()["proposal_id"]
    proposals = (
        await db_session.scalars(
            select(VoiceProposalRow).where(VoiceProposalRow.voice_request_id == request_id)
        )
    ).all()
    assert [(p.id, p.status) for p in proposals] == [(proposal_id, "open")]
    assert [(x["product_id"], x["status"]) for x in proposals[0].lines] == [(shop["anor"], "sure")]
    jobs = (
        await db_session.scalars(
            select(JobRow.payload).where(
                JobRow.store_id == store_id, JobRow.kind == "voice.proposal_send"
            )
        )
    ).all()
    assert [j for j in jobs if j.get("proposal_id") == proposal_id]
    again = await client.post(f"{BASE}/requests/{request_id}/send")
    assert again.status_code == 200
    assert again.json() == {
        "proposal_id": proposal_id,
        "already_sent": True,
        "status": "already_sent",
    }
    count = (
        await db_session.scalars(
            select(VoiceProposalRow.id).where(VoiceProposalRow.voice_request_id == request_id)
        )
    ).all()
    assert len(count) == 1


async def test_dismiss_discards_the_request_and_removes_it_from_the_queue(
    client, shop, store_id, db_session
):
    ali = await customer(db_session, store_id)
    request_id = await waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    dismissed = await client.post(
        f"{BASE}/requests/{request_id}/dismiss", json={"reason": "duplicate"}
    )
    assert dismissed.status_code == 200, dismissed.text
    assert dismissed.json()["status"] == "discarded"
    bad = await client.post(f"{BASE}/requests/{request_id}/dismiss", json={"reason": "other"})
    assert bad.status_code == 422
    again = await client.post(f"{BASE}/requests/{request_id}/dismiss", json={"reason": "spam"})
    assert again.status_code == 409
    queue = (await client.get(f"{BASE}/queue")).json()
    assert request_id not in [i["id"] for i in queue["items"]]


async def test_product_search_returns_price_availability_and_step(
    client, shop, store_id, db_session
):
    await db_session.execute(
        update(ProductRow)
        .where(ProductRow.id == shop["olma"])
        .values(search_text=normalise_search_text("Olma", "Olma-ru"))
    )
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    response = await client.get(f"{BASE}/products", params={"q": "olma"})
    assert response.status_code == 200, response.text
    found = response.json()
    assert set(found) == {"items", "query"}
    item = next(i for i in found["items"] if i["id"] == shop["olma"])
    assert item["price"] == 12000
    assert item["step"] == "0.250"
    assert item["unit"] == "kg"
    assert item["is_weighed"] is True
    assert item["availability"] == "in"
    assert set(item) >= {"id", "name_uz", "name_ru", "price", "availability", "step", "unit"}


async def test_version_changes_when_a_request_arrives(client, shop, store_id, db_session):
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    before = (await client.get(f"{BASE}/queue/version")).json()
    ali = await customer(db_session, store_id)
    await waiting(db_session, store_id, ali)
    after = (await client.get(f"{BASE}/queue/version")).json()
    assert after["version"] != before["version"]
    assert after["count"] == before["count"] + 1


async def test_reopening_restores_saved_lines_with_full_product_data_for_a_searched_product(
    client, shop, store_id, db_session
):
    food = await add_category(db_session, store_id, "Qidiruv")
    searched = await add_product(db_session, store_id, "Qovun", food)
    ali = await customer(db_session, store_id)
    request_id = await waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    fresh = (await client.get(f"{BASE}/requests/{request_id}")).json()
    assert fresh["operator_lines"] is None
    assert "telegram_id" not in fresh["customer"]
    saved = await client.put(
        f"{BASE}/requests/{request_id}/lines",
        json={"lines": [{"phrase": None, "product_id": searched, "qty": "1"}]},
    )
    assert saved.status_code == 200, saved.text
    (line,) = (await client.get(f"{BASE}/requests/{request_id}")).json()["operator_lines"]
    product = await db_session.get(ProductRow, searched)
    assert line == {
        "phrase": None,
        "product_id": searched,
        "qty": "1",
        "name_uz": product.name_uz,
        "name_ru": product.name_ru,
        "unit": product.unit,
        "step": str(product.step),
        "is_weighed": product.is_weighed,
        "price": product.price,
        "availability": "out",
    }
    queue = (await client.get(f"{BASE}/queue")).json()
    assert all("telegram_id" not in i["customer"] for i in queue["items"])


async def test_send_with_lines_on_a_fresh_request_and_without_lines_is_empty(
    client, shop, store_id, db_session
):
    ali = await customer(db_session, store_id)
    empty = await waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    refused = await client.post(f"{BASE}/requests/{empty}/send")
    assert refused.status_code == 409
    assert refused.json()["code"] == "proposal.empty"
    bad = await client.post(
        f"{BASE}/requests/{empty}/send",
        json={"lines": [{"product_id": shop["olma"], "qty": "0.1"}]},
    )
    assert bad.status_code == 422
    sent = await client.post(
        f"{BASE}/requests/{empty}/send",
        json={"lines": [{"phrase": "olma", "product_id": shop["olma"], "qty": "1"}]},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "proposed"
    assert sent.json()["proposal_id"]


async def test_audio_supports_single_byte_ranges_and_416_when_unsatisfiable(
    client, application, shop, store_id, db_session
):
    ali = await customer(db_session, store_id)
    key = audio_key(store_id, new_id())
    await application.state.file_storage.put(key, b"0123456789", "audio/ogg")
    request_id = await waiting(db_session, store_id, ali, audio=key)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    url = f"{BASE}/requests/{request_id}/audio"
    full = await client.get(url)
    assert full.headers["accept-ranges"] == "bytes"
    assert full.headers["x-content-type-options"] == "nosniff"
    assert full.headers["cache-control"] == "private, no-store"
    part = await client.get(url, headers={"Range": "bytes=2-5"})
    assert part.status_code == 206
    assert part.content == b"2345"
    assert part.headers["content-range"] == "bytes 2-5/10"
    tail = await client.get(url, headers={"Range": "bytes=-3"})
    assert (tail.status_code, tail.content) == (206, b"789")
    open_end = await client.get(url, headers={"Range": "bytes=8-"})
    assert (open_end.content, open_end.headers["content-range"]) == (b"89", "bytes 8-9/10")
    beyond = await client.get(url, headers={"Range": "bytes=10-20"})
    assert beyond.status_code == 416
    assert beyond.headers["content-range"] == "bytes */10"
    await application.state.file_storage.delete(key)


async def test_staff_search_always_includes_out_of_stock_products(
    client, application, shop, store_id, db_session
):
    food = await add_category(db_session, store_id, "Poliz")
    empty = await add_product(db_session, store_id, "Qovun sariq", food)
    await db_session.execute(
        update(ProductRow)
        .where(ProductRow.id == empty)
        .values(search_text=normalise_search_text("Qovun sariq", "Dynya"))
    )
    await set_setting(application, db_session, store_id, "catalog.show_out_of_stock", False)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    found = (await client.get(f"{BASE}/products", params={"q": "qovun"})).json()
    item = next(i for i in found["items"] if i["id"] == empty)
    assert item["availability"] == "out"


async def test_release_frees_the_claim_for_the_owner_only(client, shop, store_id, db_session):
    ali = await customer(db_session, store_id)
    request_id = await waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    await client.post(f"{BASE}/requests/{request_id}/claim", json={})
    released = await client.post(f"{BASE}/requests/{request_id}/release")
    assert released.status_code == 200, released.text
    assert (released.json()["claimed_by"], released.json()["claimed_by_me"]) == (None, False)
    await client.post(f"{BASE}/requests/{request_id}/claim", json={})
    await as_staff(client, db_session, store_id, "oper7", ["operator"])
    assert (await client.post(f"{BASE}/requests/{request_id}/release")).status_code == 409


async def test_dismiss_accepts_unclear(client, shop, store_id, db_session):
    ali = await customer(db_session, store_id)
    request_id = await waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper6", ["operator"])
    response = await client.post(
        f"{BASE}/requests/{request_id}/dismiss", json={"reason": "unclear"}
    )
    assert response.status_code == 200
    assert response.json()["reason"] == "dismissed:unclear"
