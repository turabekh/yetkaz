from contextlib import asynccontextmanager
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_OPERATOR_DISMISSED, VOICE_OPERATOR_REPLY
from app.core.messaging.fakes import FakeMessenger
from app.core.storage.memory import MemoryFileStorage
from app.core.voice.entities import VoiceStatus
from app.infra.db.models import JobRow, OrderRow, ProductRow, VoiceRequestRow
from app.infra.db.repos.voice import SqlVoiceRequestRepo
from app.infra.voice_proposals import (
    app_voice_factory,
    operator_dismissed_job,
    operator_reply_job,
)
from tests.integration import test_f007_auth_api as f007
from tests.integration import test_f306_operator_api as f306
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f204_catalog_api import set_setting
from tests.integration.test_f206_cart_api import shop
from tests.integration.test_f210_admin_orders_api import as_staff

pytestmark = pytest.mark.usefixtures("voice_orders_on")

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

__all__ = ["application", "client", "clock", "shop", "store_id"]


@pytest.fixture
def storage(application, clock):
    memory = MemoryFileStorage()
    application.state.app_voice = app_voice_factory(clock, memory)
    return memory


async def upload(
    client, data=b"\x1a\x45\xdf\xa3webm-bytes", mime="audio/webm", duration="2400", key=None
):
    headers = {} if key is None else {"Idempotency-Key": key}
    return await client.post(
        "/api/voice/requests",
        files={"audio": ("note", data, mime)},
        data={"duration_ms": duration},
        headers=headers,
    )


async def test_upload_without_a_session_is_401(client, storage, store_id):
    assert (await upload(client)).status_code == 401


async def test_staff_upload_is_403_customers_only(client, storage, store_id):
    await f007.login(client)
    response = await upload(client)
    assert response.status_code == 403
    assert response.json()["code"] == "order.customers_only"


async def test_customer_upload_is_201_and_the_idempotency_key_returns_the_same_id(
    client, storage, store_id, db_session
):
    await register(client)
    first = await upload(client, key="k-1")
    again = await upload(client, key="k-1")
    other = await upload(client, key="k-2")
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "received"
    assert again.json()["id"] == first.json()["id"]
    assert other.json()["id"] != first.json()["id"]
    row = await db_session.get(VoiceRequestRow, first.json()["id"])
    assert (row.channel, row.mime_type) == ("app", "audio/webm")
    assert (await storage.get(row.audio_key))[0] == b"\x1a\x45\xdf\xa3webm-bytes"


@pytest.mark.parametrize(
    ("fields", "code"),
    [
        ({"mime": "video/mp4"}, "voice.bad_format"),
        ({"mime": "text/plain"}, "voice.bad_format"),
        ({"duration": "300"}, "voice.too_short"),
        ({"data": b""}, "voice.too_short"),
        ({"duration": "600000"}, "voice.too_long"),
        ({"data": b"x" * 65537}, "voice.too_large"),
    ],
)
async def test_invalid_uploads_are_422_with_a_code(
    application, client, storage, store_id, db_session, fields, code
):
    await set_setting(application, db_session, store_id, "voice.max_bytes", 65536)
    await register(client)
    response = await upload(client, **fields)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == code


async def test_missing_duration_is_422(client, storage, store_id):
    await register(client)
    response = await client.post(
        "/api/voice/requests", files={"audio": ("note", b"x", "audio/ogg")}
    )
    assert response.status_code == 422


async def test_hourly_limit_is_429(application, client, storage, store_id, db_session):
    await set_setting(application, db_session, store_id, "voice.max_per_hour", 1)
    await register(client)
    assert (await upload(client)).status_code == 201
    response = await upload(client)
    assert response.status_code == 429, response.text
    assert response.json()["code"] == "voice.too_many"


async def test_another_customers_request_is_404(client, storage, store_id):
    await register(client)
    request_id = (await upload(client)).json()["id"]
    own = await client.get(f"/api/voice/requests/{request_id}")
    assert own.status_code == 200
    assert own.json()["proposal"] is None
    assert own.headers["cache-control"] == "no-store"
    client.cookies.clear()
    await register(client, phone="+998 90 765 43 21")
    response = await client.get(f"/api/voice/requests/{request_id}")
    assert response.status_code == 404
    assert response.json()["code"] == "voice.not_found"


def candidate(product):
    return {
        "product_id": product.id,
        "name_uz": product.name_uz,
        "name_ru": product.name_ru,
        "unit": product.unit,
        "step": str(product.step),
        "price": product.price,
    }


async def app_proposal(application, db_session, store_id, user_id, olma, anor):
    request_id = new_id()
    db_session.add(
        VoiceRequestRow(
            id=request_id,
            store_id=store_id,
            user_id=user_id,
            channel="app",
            mime_type="audio/webm",
            audio_key=f"voice/{store_id}/{request_id}.webm",
            duration_seconds=3,
            status=VoiceStatus.TRANSCRIBED.value,
            parsed={
                "intent": "order",
                "items": [],
                "removed": [],
                "route": "propose",
                "lines": [
                    {
                        "item": {"phrase": "ikki olma"},
                        "status": "sure",
                        "chosen": olma.id,
                        "qty": "2",
                        "candidates": [candidate(olma)],
                    },
                    {
                        "item": {"phrase": "meva"},
                        "status": "choice",
                        "chosen": None,
                        "qty": "1",
                        "candidates": [candidate(olma), candidate(anor)],
                    },
                ],
            },
        )
    )
    await db_session.flush()
    request = await SqlVoiceRequestRepo(db_session).get(store_id, request_id)
    proposal = await application.state.proposal_service(db_session).create_from_match(request)
    return request_id, proposal


async def test_choose_and_to_cart_fill_the_cart_without_placing_an_order(
    application, client, storage, shop, store_id, db_session
):
    user_id = (await register(client)).json()["id"]
    olma = await db_session.get(ProductRow, shop["olma"])
    anor = await db_session.get(ProductRow, shop["anor"])
    request_id, proposal = await app_proposal(
        application, db_session, store_id, user_id, olma, anor
    )
    shown = (await client.get(f"/api/voice/requests/{request_id}")).json()["proposal"]
    assert [line["status"] for line in shown["lines"]] == ["sure", "choice"]
    assert "score" not in str(shown)
    choice_line = shown["lines"][1]
    assert [c["product_id"] for c in choice_line["choices"]] == [olma.id, anor.id]
    chosen = await client.post(
        f"/api/voice/proposals/{proposal.id}/choose",
        json={"line_id": choice_line["line_id"], "product_id": anor.id},
    )
    assert chosen.status_code == 200, chosen.text
    assert [line["status"] for line in chosen.json()["lines"]] == ["sure", "sure"]
    added = await client.post(f"/api/voice/proposals/{proposal.id}/to-cart")
    assert added.status_code == 200, added.text
    assert added.json() == {"added": 2, "skipped": 0}
    cart = (await client.get("/api/cart")).json()
    assert {line["product_id"]: line["qty"] for line in cart["lines"]} == {
        olma.id: "2.000",
        anor.id: "1.000",
    }
    orders = await db_session.scalar(
        select(func.count()).select_from(OrderRow).where(OrderRow.store_id == store_id)
    )
    assert orders == 0


async def test_another_customer_cannot_choose_or_move_a_proposal_to_the_cart(
    application, client, storage, shop, store_id, db_session
):
    user_id = (await register(client)).json()["id"]
    olma = await db_session.get(ProductRow, shop["olma"])
    anor = await db_session.get(ProductRow, shop["anor"])
    _, proposal = await app_proposal(application, db_session, store_id, user_id, olma, anor)
    client.cookies.clear()
    await register(client, phone="+998 90 765 43 21")
    moved = await client.post(f"/api/voice/proposals/{proposal.id}/to-cart")
    assert moved.status_code == 404
    qty = await db_session.scalar(
        text("SELECT count(*) FROM cart_items WHERE product_id = :p"), {"p": olma.id}
    )
    assert qty == 0
    assert Decimal(0) == Decimal(qty)


async def test_audio_that_does_not_match_its_type_is_422(client, storage, store_id):
    await register(client)
    response = await upload(client, data=b"OggS-not-webm", mime="audio/webm")
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "voice.audio_invalid"


async def test_long_idempotency_key_is_422(client, storage, store_id):
    await register(client)
    response = await upload(client, key="k" * 65)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "voice.idempotency_invalid"


async def test_current_returns_the_active_app_request_with_the_operator_message(
    client, storage, store_id, db_session
):
    await register(client)
    empty = await client.get("/api/voice/requests/current")
    assert empty.status_code == 200
    assert empty.json() is None
    request_id = (await upload(client)).json()["id"]
    row = await db_session.get(VoiceRequestRow, request_id)
    row.status = "needs_operator"
    row.parsed = {"operator_message": {"text": "Salom!", "at": "2026-11-23T10:00:00+00:00"}}
    await db_session.flush()
    current = await client.get("/api/voice/requests/current")
    assert current.status_code == 200, current.text
    body = current.json()
    assert body["id"] == request_id
    assert body["operator_message"]["text"] == "Salom!"
    row.status = "discarded"
    await db_session.flush()
    assert (await client.get("/api/voice/requests/current")).json() is None


async def test_impersonating_admin_cannot_upload_choose_or_move_to_cart(
    application, client, storage, shop, store_id, db_session
):
    user_id = (await register(client)).json()["id"]
    olma = await db_session.get(ProductRow, shop["olma"])
    anor = await db_session.get(ProductRow, shop["anor"])
    _, proposal = await app_proposal(application, db_session, store_id, user_id, olma, anor)
    client.cookies.clear()
    await f007.login(client)
    assert (await client.post(f"/api/admin/impersonate/{user_id}")).status_code == 200
    line_id = proposal.lines[1].line_id
    responses = [
        await upload(client),
        await client.post(
            f"/api/voice/proposals/{proposal.id}/choose",
            json={"line_id": line_id, "product_id": anor.id},
        ),
        await client.post(f"/api/voice/proposals/{proposal.id}/to-cart"),
    ]
    for response in responses:
        assert response.status_code == 403, response.text
        assert response.json()["code"] == "order.impersonation_blocked"
    count = await db_session.scalar(
        select(func.count()).select_from(VoiceRequestRow).where(VoiceRequestRow.user_id == user_id)
    )
    assert count == 1
    carts = await db_session.scalar(text("SELECT count(*) FROM cart_items"))
    assert carts == 0


async def app_waiting(client, db_session, error):
    request_id = (await upload(client)).json()["id"]
    row = await db_session.get(VoiceRequestRow, request_id)
    row.status = VoiceStatus.NEEDS_OPERATOR.value
    row.error = error
    row.parsed = {"intent": "order", "items": [], "lines": []}
    await db_session.flush()
    return request_id


async def run_operator_jobs(db_session, store_id, clock):
    @asynccontextmanager
    async def same_session():
        yield db_session

    messenger = FakeMessenger()
    jobs = await db_session.scalars(
        select(JobRow).where(
            JobRow.store_id == store_id,
            JobRow.kind.in_([VOICE_OPERATOR_REPLY, VOICE_OPERATOR_DISMISSED]),
        )
    )
    handlers = {
        VOICE_OPERATOR_REPLY: operator_reply_job(clock, messenger),
        VOICE_OPERATOR_DISMISSED: operator_dismissed_job(clock, messenger),
    }
    ran = 0
    for job in list(jobs):
        context = JobContext(job.id, store_id, 1, clock.now(), same_session)
        await handlers[job.kind](job.payload, context)
        ran += 1
    return ran, messenger


@pytest.mark.parametrize(
    ("error", "action", "payload", "expected"),
    [
        ("chat_message", "reply", {"text": "Ha, bepul."}, "Ha, bepul."),
        ("unknown_items", "dismiss", {"reason": "duplicate"}, "Извините"),
        ("unknown_items", "dismiss", {"reason": "unclear"}, "Извините"),
    ],
)
async def test_operator_answer_on_an_app_request_is_stored_shown_and_not_sent_to_telegram(
    client, storage, clock, store_id, db_session, error, action, payload, expected
):
    await register(client)
    customer_cookies = dict(client.cookies)
    request_id = await app_waiting(client, db_session, error)
    await as_staff(client, db_session, store_id, "oper9", ["operator"])
    response = await client.post(f"/api/staff/voice/requests/{request_id}/{action}", json=payload)
    assert response.status_code == 200, response.text
    row = await db_session.get(VoiceRequestRow, request_id)
    await db_session.refresh(row)
    stored = row.parsed["operator_message"]
    assert stored["text"].startswith(expected)
    assert stored["at"]
    ran, messenger = await run_operator_jobs(db_session, store_id, clock)
    assert ran == 1
    assert messenger.outbox == []
    client.cookies.clear()
    client.cookies.update(customer_cookies)
    shown = await client.get(f"/api/voice/requests/{request_id}")
    assert shown.status_code == 200, shown.text
    assert shown.json()["operator_message"]["text"] == stored["text"]
    assert shown.json()["operator_message"]["at"]


async def test_staff_queue_and_detail_show_the_channel(client, storage, store_id, db_session):
    await register(client)
    app_id = await app_waiting(client, db_session, "unknown_items")
    ali = await f306.customer(db_session, store_id)
    telegram_id = await f306.waiting(db_session, store_id, ali)
    await as_staff(client, db_session, store_id, "oper10", ["operator"])
    queue = await client.get("/api/staff/voice/queue")
    assert queue.status_code == 200, queue.text
    channels = {item["id"]: item["channel"] for item in queue.json()["items"]}
    assert (channels[app_id], channels[telegram_id]) == ("app", "telegram")
    for request_id, channel in ((app_id, "app"), (telegram_id, "telegram")):
        detail = await client.get(f"/api/staff/voice/requests/{request_id}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["channel"] == channel
