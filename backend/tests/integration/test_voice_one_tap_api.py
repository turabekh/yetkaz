from sqlalchemy import func, select

from app.core.ids import new_id
from app.core.voice.entities import VoiceStatus
from app.core.voice.fakes import FakeTextToSpeech
from app.infra.db.models import OrderRow, ProductRow, VoiceRequestRow
from app.infra.db.repos.voice import SqlVoiceRequestRepo
from app.infra.voice import tts_selector
from app.infra.voice_proposals import readback_service_factory
from tests.integration import test_f007_auth_api as f007
from tests.integration.test_f201_customer_accounts_api import register
from tests.integration.test_f208_delivery_api import INSIDE, admin_zone, shop
from tests.integration.test_f309_app_voice_api import candidate

clock = f007.clock
application = f007.application
client = f007.client
store_id = f007.store_id

__all__ = ["application", "client", "clock", "shop", "store_id"]


async def voice_proposal(application, db_session, store_id, user_id, product, unknown="zzz"):
    request_id = new_id()
    lines = [
        {
            "item": {"phrase": "ikki olma"},
            "status": "sure",
            "chosen": product.id,
            "qty": "2",
            "candidates": [candidate(product)],
        }
    ]
    if unknown:
        lines.append(
            {
                "item": {"phrase": unknown},
                "status": "unknown",
                "chosen": None,
                "qty": None,
                "candidates": [],
            }
        )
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
                "route": "operator",
                "lines": lines,
            },
        )
    )
    await db_session.flush()
    request = await SqlVoiceRequestRepo(db_session).get(store_id, request_id)
    proposal = await application.state.proposal_service(db_session).create_from_match(request)
    return request_id, proposal


async def customer_with_address(client):
    await admin_zone(client)
    user_id = (await register(client)).json()["id"]
    address = (await client.post("/api/me/addresses", json=INSIDE)).json()
    return user_id, address


async def orders(db_session, store_id):
    return await db_session.scalar(
        select(func.count()).select_from(OrderRow).where(OrderRow.store_id == store_id)
    )


async def test_one_tap_confirm_places_the_order_from_the_proposal_and_is_idempotent(
    application, client, shop, store_id, db_session
):
    user_id, _ = await customer_with_address(client)
    olma = await db_session.get(ProductRow, shop["olma"])
    request_id, proposal = await voice_proposal(application, db_session, store_id, user_id, olma)
    shown = (await client.get(f"/api/voice/requests/{request_id}")).json()
    assert shown["status"] == "proposed"
    view = shown["proposal"]
    assert [line["status"] for line in view["lines"]] == ["sure", "unknown"]
    assert view["can_confirm"] is True
    assert view["total"] == view["subtotal"] + view["delivery_fee"]
    assert view["revision"]
    assert view["lines"][0]["photo"] is None
    body = {"expected_total": view["total"], "revision": view["revision"]}
    placed = await client.post(f"/api/voice/proposals/{proposal.id}/confirm", json=body)
    assert placed.status_code == 200, placed.text
    assert placed.json()["total"] == view["total"]
    assert placed.json()["order_number"] > 0
    order = await db_session.get(OrderRow, placed.json()["order_id"])
    assert order.source == "voice"
    assert "zzz" in (order.note or "")
    again = await client.post(f"/api/voice/proposals/{proposal.id}/confirm", json=body)
    assert again.status_code == 200
    assert again.json()["order_id"] == placed.json()["order_id"]
    assert await orders(db_session, store_id) == 1
    assert (await client.get("/api/cart")).json()["lines"] == []
    after = (await client.get(f"/api/voice/requests/{request_id}")).json()
    assert after["status"] == "confirmed"


async def test_confirm_is_refused_without_an_address_and_with_a_stale_total(
    application, client, shop, store_id, db_session
):
    await admin_zone(client)
    user_id = (await register(client)).json()["id"]
    olma = await db_session.get(ProductRow, shop["olma"])
    request_id, proposal = await voice_proposal(application, db_session, store_id, user_id, olma)
    view = (await client.get(f"/api/voice/requests/{request_id}")).json()["proposal"]
    assert view["address_needed"] is True
    assert view["can_confirm"] is False
    refused = await client.post(
        f"/api/voice/proposals/{proposal.id}/confirm", json={"expected_total": view["subtotal"]}
    )
    assert refused.status_code == 409
    assert refused.json()["code"] == "proposal.address_required"
    await client.post("/api/me/addresses", json=INSIDE)
    view = (await client.get(f"/api/voice/requests/{request_id}")).json()["proposal"]
    assert view["can_confirm"] is True
    stale = await client.post(
        f"/api/voice/proposals/{proposal.id}/confirm",
        json={"expected_total": view["total"], "revision": "1"},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "proposal.stale"
    wrong = await client.post(
        f"/api/voice/proposals/{proposal.id}/confirm", json={"expected_total": view["total"] + 1}
    )
    assert wrong.status_code == 409
    assert wrong.json()["code"] == "proposal.refused"
    assert await orders(db_session, store_id) == 0


async def test_remove_cancel_and_ask_operator_from_the_app(
    application, client, shop, store_id, db_session
):
    user_id, _ = await customer_with_address(client)
    olma = await db_session.get(ProductRow, shop["olma"])
    request_id, proposal = await voice_proposal(application, db_session, store_id, user_id, olma)
    view = (await client.get(f"/api/voice/requests/{request_id}")).json()["proposal"]
    removed = await client.post(
        f"/api/voice/proposals/{proposal.id}/remove", json={"line_id": view["lines"][1]["line_id"]}
    )
    assert removed.status_code == 200, removed.text
    assert [line["status"] for line in removed.json()["lines"]] == ["sure"]
    assert removed.json()["revision"] != view["revision"]
    missing = await client.post(
        f"/api/voice/proposals/{proposal.id}/remove", json={"line_id": "nope"}
    )
    assert missing.status_code == 422
    asked = await client.post(f"/api/voice/proposals/{proposal.id}/operator")
    assert asked.status_code == 204
    row = await db_session.get(VoiceRequestRow, request_id)
    await db_session.refresh(row)
    assert (row.status, row.error) == ("needs_operator", "customer_asked")
    closed = await client.post(
        f"/api/voice/proposals/{proposal.id}/confirm", json={"expected_total": view["total"]}
    )
    assert closed.status_code == 409
    second_request, second = await voice_proposal(
        application, db_session, store_id, user_id, olma, unknown=""
    )
    cancelled = await client.post(f"/api/voice/proposals/{second.id}/cancel")
    assert cancelled.status_code == 204
    row = await db_session.get(VoiceRequestRow, second_request)
    await db_session.refresh(row)
    assert row.status == "discarded"
    assert await orders(db_session, store_id) == 0


async def test_another_customer_cannot_confirm_remove_cancel_or_escalate(
    application, client, shop, store_id, db_session
):
    user_id, _ = await customer_with_address(client)
    olma = await db_session.get(ProductRow, shop["olma"])
    request_id, proposal = await voice_proposal(application, db_session, store_id, user_id, olma)
    view = (await client.get(f"/api/voice/requests/{request_id}")).json()["proposal"]
    client.cookies.clear()
    await register(client, phone="+998 90 765 43 21")
    base = f"/api/voice/proposals/{proposal.id}"
    attempts = [
        await client.post(f"{base}/confirm", json={"expected_total": view["total"]}),
        await client.post(f"{base}/remove", json={"line_id": view["lines"][0]["line_id"]}),
        await client.post(f"{base}/cancel"),
        await client.post(f"{base}/operator"),
    ]
    assert [response.status_code for response in attempts] == [404, 404, 404, 404]
    assert await orders(db_session, store_id) == 0


async def test_speech_reads_the_proposal_once_per_revision_and_is_unavailable_without_a_provider(
    application, client, shop, store_id, db_session, clock
):
    user_id, _ = await customer_with_address(client)
    olma = await db_session.get(ProductRow, shop["olma"])
    _, proposal = await voice_proposal(application, db_session, store_id, user_id, olma)
    url = f"/api/voice/proposals/{proposal.id}/speech"
    missing = await client.get(url)
    assert missing.status_code == 503
    assert missing.json()["code"] == "voice.tts_unavailable"
    speaker = FakeTextToSpeech()
    application.state.readback = readback_service_factory(clock, tts_selector(speaker))
    first = await client.get(url)
    assert first.status_code == 200, first.text
    assert first.headers["content-type"] == "audio/mpeg"
    assert first.headers["cache-control"] == "private, no-store"
    assert first.content == speaker.audio
    again = await client.get(url)
    assert again.status_code == 200
    assert len(speaker.spoken) == 1
    text, language = speaker.spoken[0]
    assert language == "uz"
    assert text.startswith("Buyurtmangiz: ikki ")
    assert "zzz — buni tushunmadim." in text
    assert text.endswith("Tasdiqlaysizmi?")
    client.cookies.clear()
    await register(client, phone="+998 90 765 43 21")
    assert (await client.get(url)).status_code == 404
