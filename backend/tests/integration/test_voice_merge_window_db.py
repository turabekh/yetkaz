from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.core.jobs.registry import VOICE_OPERATOR_ALERT
from app.core.voice.entities import VoiceStatus
from app.core.voice.fakes import FakeSpeechToText
from app.core.voice.stt import SttNoSpeech
from app.infra.accounts import settings_service_factory
from app.infra.db.models import JobRow, VoiceProposalRow, VoiceRequestRow
from tests.integration import test_f302_voice_pipeline_db as f302
from tests.integration import test_f305_proposals_db as f305

pytestmark = pytest.mark.usefixtures("voice_orders_on")

committed = f305.committed
store = f302.store

__all__ = ["committed", "store"]


async def backdate(unit_of_work, proposal_id, minutes):
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE voice_proposals SET updated_at = :t WHERE id = :i"),
            {"i": proposal_id, "t": f305.clock.now() - timedelta(minutes=minutes)},
        )


async def request_status(unit_of_work, request_id):
    async with unit_of_work() as session:
        return (await session.get(VoiceRequestRow, request_id)).status


async def test_a_new_order_within_the_merge_window_is_added_to_the_open_proposal(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    _, first = await f305.voice_request(
        unit_of_work, store_id, user_id, [f305.sure(products[0], "1")]
    )
    await backdate(unit_of_work, first.id, 9)
    _, merged = await f305.voice_request(
        unit_of_work, store_id, user_id, [f305.sure(products[1], "1", "non")]
    )
    assert merged.id == first.id
    assert [x.product_id for x in merged.lines] == [products[0].id, products[1].id]
    assert merged.updated_at >= f305.clock.now()
    async with unit_of_work() as session:
        assert await f305.build(session).mergeable_for(store_id, user_id) is not None


async def test_a_new_order_after_the_merge_window_replaces_the_stale_proposal(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    old_request, old = await f305.voice_request(
        unit_of_work, store_id, user_id, [f305.sure(products[0], "1")]
    )
    await backdate(unit_of_work, old.id, 119)
    async with unit_of_work() as session:
        service = f305.build(session)
        assert await service.open_for(store_id, user_id) is not None
        assert await service.mergeable_for(store_id, user_id) is None
    new_request, fresh = await f305.voice_request(
        unit_of_work, store_id, user_id, [f305.sure(products[1], "2", "non")]
    )
    assert fresh.id != old.id
    assert fresh.merged_request_ids == ()
    assert [(x.product_id, x.qty) for x in fresh.lines] == [(products[1].id, Decimal("2"))]
    assert fresh.expires_at == f305.clock.now() + timedelta(minutes=120)
    async with unit_of_work() as session:
        old_row = await session.get(VoiceProposalRow, old.id)
        assert old_row.status == "expired"
    assert await request_status(unit_of_work, old_request) == VoiceStatus.DISCARDED.value
    assert await request_status(unit_of_work, new_request) == VoiceStatus.PROPOSED.value


async def test_with_merge_minutes_zero_every_order_starts_a_new_proposal(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    async with unit_of_work() as session:
        await settings_service_factory(f305.clock)(session).set("voice.merge_minutes", 0, store_id)
    _, first = await f305.voice_request(
        unit_of_work, store_id, user_id, [f305.sure(products[0], "1")]
    )
    _, second = await f305.voice_request(
        unit_of_work, store_id, user_id, [f305.sure(products[1], "1", "non")]
    )
    assert second.id != first.id
    assert [x.product_id for x in second.lines] == [products[1].id]
    async with unit_of_work() as session:
        assert (await session.get(VoiceProposalRow, first.id)).status == "expired"


async def operator_alerts(unit_of_work, store_id):
    async with unit_of_work() as session:
        return await session.scalar(
            select(func.count()).where(
                JobRow.store_id == store_id, JobRow.kind == VOICE_OPERATOR_ALERT
            )
        )


@pytest.mark.parametrize("silence", ["no_speech", "empty", "blank"])
async def test_a_recording_with_no_speech_is_discarded_and_the_customer_is_asked_to_repeat(
    store, silence
):
    unit_of_work, store_id = store
    result = await f302.receive(unit_of_work, store_id)
    messenger, storage = f302.harness()
    stt = FakeSpeechToText()
    if silence == "no_speech":
        stt.next_error(SttNoSpeech())
    elif silence == "blank":
        stt.next_text("   ")
    await f302.run_job(unit_of_work, store_id, messenger, storage, stt, attempt=1)
    row = await f302.request_row(unit_of_work, result.request.id)
    assert (row.status, row.error) == ("discarded", "stt_rejected")
    assert not (row.transcript or "").strip()
    assert await operator_alerts(unit_of_work, store_id) == 0
    assert [m.text for m in messenger.sent()] == [
        "Ovozli xabaringizni eshita olmadik. Iltimos, qaytadan aytib yuboring."
    ]
    assert "voice.not_heard" in await f302.audit_actions(unit_of_work, store_id)
    assert "voice.needs_operator" not in await f302.audit_actions(unit_of_work, store_id)
