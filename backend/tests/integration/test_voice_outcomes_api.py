from datetime import timedelta

import pytest
from sqlalchemy import func, select, text

from app.core.ids import new_id
from app.core.jobs.registry import VOICE_OPERATOR_ALERT
from app.core.voice.entities import VoiceStatus
from app.infra.db.models import (
    JobRow,
    OrderRow,
    ProductRow,
    VoiceProposalRow,
    VoiceRequestRow,
)
from app.infra.db.repos.voice import SqlVoiceRequestRepo
from tests.integration import test_f309_app_voice_api as f309
from tests.integration.test_f201_customer_accounts_api import register

pytestmark = pytest.mark.usefixtures("voice_orders_on")

clock = f309.clock
application = f309.application
client = f309.client
store_id = f309.store_id
storage = f309.storage
shop = f309.shop

__all__ = ["application", "client", "clock", "shop", "storage", "store_id"]


def sure_line(product, phrase, qty="1"):
    return {
        "item": {"phrase": phrase},
        "status": "sure",
        "chosen": product.id,
        "qty": qty,
        "candidates": [f309.candidate(product)],
    }


def choice_line(products, phrase):
    return {
        "item": {"phrase": phrase},
        "status": "choice",
        "chosen": None,
        "qty": "1",
        "candidates": [f309.candidate(p) for p in products],
    }


def unknown_line(phrase):
    return {
        "item": {"phrase": phrase},
        "status": "unknown",
        "chosen": None,
        "qty": "1",
        "candidates": [],
    }


async def app_request(application, db_session, store_id, user_id, lines):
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
                "route": "operator",
                "lines": lines,
            },
        )
    )
    await db_session.flush()
    request = await SqlVoiceRequestRepo(db_session).get(store_id, request_id)
    proposal = await application.state.proposal_service(db_session).create_from_match(request)
    return request_id, proposal


async def test_partial_proposal_lists_unmatched_phrases_as_not_found_and_orders_nothing(
    application, client, storage, shop, store_id, db_session
):
    user_id = (await register(client)).json()["id"]
    olma = await db_session.get(ProductRow, shop["olma"])
    anor = await db_session.get(ProductRow, shop["anor"])
    request_id, _ = await app_request(
        application,
        db_session,
        store_id,
        user_id,
        [
            choice_line([anor, olma], "yog'li qatiq"),
            sure_line(olma, "olma"),
            unknown_line("qo'y dumbasi yog'i"),
        ],
    )
    body = (await client.get(f"/api/voice/requests/{request_id}")).json()
    assert (body["status"], body["reason"]) == ("proposed", None)
    proposal = body["proposal"]
    assert proposal["not_found"] == ["qo'y dumbasi yog'i"]
    assert [line["status"] for line in proposal["lines"]] == ["choice", "sure", "unknown"]
    assert proposal["lines"][0]["choices"][0]["product_id"] == anor.id
    assert proposal["unknown"] == 1
    assert await db_session.scalar(select(func.count()).select_from(OrderRow)) == 0


async def test_a_fresh_app_proposal_is_merged_and_a_stale_one_is_replaced(
    application, client, storage, shop, store_id, db_session, clock
):
    user_id = (await register(client)).json()["id"]
    olma = await db_session.get(ProductRow, shop["olma"])
    anor = await db_session.get(ProductRow, shop["anor"])
    first_id, first = await app_request(
        application, db_session, store_id, user_id, [sure_line(olma, "olma")]
    )
    second_id, merged = await app_request(
        application, db_session, store_id, user_id, [sure_line(anor, "anor")]
    )
    assert merged.id == first.id
    current = (await client.get("/api/voice/requests/current")).json()
    assert [line["product_id"] for line in current["proposal"]["lines"]] == [olma.id, anor.id]
    await db_session.execute(
        text("UPDATE voice_proposals SET updated_at = :t WHERE id = :i"),
        {"i": first.id, "t": clock.now() - timedelta(minutes=119)},
    )
    await db_session.refresh(await db_session.get(VoiceProposalRow, first.id))
    third_id, fresh = await app_request(
        application, db_session, store_id, user_id, [sure_line(anor, "anor", "2")]
    )
    assert fresh.id != first.id
    current = (await client.get("/api/voice/requests/current")).json()
    assert current["id"] == third_id
    assert current["proposal"]["id"] == fresh.id
    assert [line["product_id"] for line in current["proposal"]["lines"]] == [anor.id]
    for stale_id in (first_id, second_id):
        stale = (await client.get(f"/api/voice/requests/{stale_id}")).json()
        assert (stale["status"], stale["reason"]) == ("discarded", None)
        assert stale["proposal"]["status"] == "expired"


async def test_unheard_app_recording_is_shown_as_discarded_with_reason_not_heard(
    client, storage, store_id, db_session
):
    await register(client)
    request_id = (await f309.upload(client)).json()["id"]
    row = await db_session.get(VoiceRequestRow, request_id)
    row.status = VoiceStatus.DISCARDED.value
    row.error = "stt_rejected"
    await db_session.flush()
    body = (await client.get(f"/api/voice/requests/{request_id}")).json()
    assert (body["status"], body["reason"]) == ("discarded", "not_heard")
    assert body["transcript"] is None
    assert body["proposal"] is None
    assert (await client.get("/api/voice/requests/current")).json() is None
    alerts = await db_session.scalar(
        select(func.count()).where(JobRow.kind == VOICE_OPERATOR_ALERT)
    )
    assert alerts == 0
    row.error = None
    await db_session.flush()
    plain = (await client.get(f"/api/voice/requests/{request_id}")).json()
    assert (plain["status"], plain["reason"]) == ("discarded", None)
