from app.core.ids import new_id
from app.core.voice.entities import VoiceStatus
from app.infra.db.models import VoiceRequestRow
from app.infra.db.repos.voice import SqlVoiceRequestRepo
from app.infra.voice_proposals import proposal_service_factory
from tests.integration.test_f305_proposal_flow_db import flow, processed_voice, run_sends
from tests.integration.test_f305_proposals_db import clock, committed, sure

__all__ = ["committed", "flow"]


async def processed_app(unit_of_work, store_id, user_id, lines):
    request_id = new_id()
    async with unit_of_work() as session:
        session.add(
            VoiceRequestRow(
                id=request_id,
                store_id=store_id,
                user_id=user_id,
                channel="app",
                audio_key=f"voice/{store_id}/{request_id}.webm",
                mime_type="audio/webm",
                duration_seconds=3,
                status=VoiceStatus.TRANSCRIBED.value,
                parsed={"intent": "order", "items": [], "lines": lines, "route": "propose"},
            )
        )
    async with unit_of_work() as session:
        request = await SqlVoiceRequestRepo(session).get(store_id, request_id)
        return await proposal_service_factory(clock)(session).create_from_match(request)


async def test_telegram_note_while_an_app_proposal_is_open_gets_its_own_telegram_message(flow):
    unit_of_work, store_id, products, user_id, _, messenger = flow
    done: set[str] = set()
    app = await processed_app(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    assert await run_sends(unit_of_work, store_id, messenger, done) == 0
    telegram = await processed_voice(unit_of_work, store_id, user_id, [sure(products[1], "2")])
    assert telegram.id != app.id
    assert (app.channel, telegram.channel) == ("app", "telegram")
    assert telegram.merged_request_ids == ()
    assert await run_sends(unit_of_work, store_id, messenger, done) == 1
    assert len(messenger.sent()) == 1
    async with unit_of_work() as session:
        service = proposal_service_factory(clock)(session)
        assert (await service.open_for(store_id, user_id, "app")).id == app.id
        assert (await service.open_for(store_id, user_id)).id == telegram.id
        assert len((await service.open_for(store_id, user_id, "app")).lines) == 1


async def test_app_recording_while_a_telegram_proposal_is_open_sends_nothing_to_telegram(flow):
    unit_of_work, store_id, products, user_id, _, messenger = flow
    done: set[str] = set()
    telegram = await processed_voice(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    assert await run_sends(unit_of_work, store_id, messenger, done) == 1
    sent_before = len(messenger.sent())
    app = await processed_app(unit_of_work, store_id, user_id, [sure(products[1], "2")])
    assert app.id != telegram.id
    assert app.merged_request_ids == ()
    await run_sends(unit_of_work, store_id, messenger, done)
    assert len(messenger.sent()) == sent_before
    async with unit_of_work() as session:
        service = proposal_service_factory(clock)(session)
        kept = await service.open_for(store_id, user_id)
    assert kept.id == telegram.id
    assert len(kept.lines) == 1
