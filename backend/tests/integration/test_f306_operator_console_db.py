from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from app.core.errors import DomainError
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_OPERATOR_ALERT, VOICE_OPERATOR_DISMISSED
from app.core.jobs.service import JobsService
from app.core.messaging.fakes import FakeMessenger
from app.core.storage.memory import MemoryFileStorage
from app.core.voice.entities import VoiceStatus
from app.core.voice.operator import (
    OperatorAlerts,
    OperatorLine,
    VoiceClaimed,
    VoiceLinesInvalid,
    VoiceNotWaiting,
    enqueue_operator_alert,
)
from app.core.voice.proposals import ProposalEmpty
from app.infra.db.models import AuditLogRow, JobRow, UserRow, VoiceProposalRow, VoiceRequestRow
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.voice import SqlVoiceRequestRepo
from app.infra.db.repos.voice_operator import SqlOperatorRepo
from app.infra.voice import voice_audio_factory
from app.infra.voice_proposals import (
    operator_alert_job,
    operator_console_factory,
    operator_dismissed_job,
    proposal_service_factory,
)
from tests.integration.test_f305_proposals_db import clock, committed, sure, voice_request

committed = committed
console = operator_console_factory(clock)


async def waiting(unit_of_work, store_id, user_id, lines):
    request_id = new_id()
    async with unit_of_work() as session:
        session.add(
            VoiceRequestRow(
                id=request_id,
                store_id=store_id,
                user_id=user_id,
                telegram_chat_id=500,
                telegram_message_id=abs(hash(request_id)) % 10**9,
                telegram_file_id="f",
                telegram_file_unique_id=request_id,
                duration_seconds=12,
                status=VoiceStatus.NEEDS_OPERATOR.value,
                error="unknown_items",
                parsed={"intent": "order", "items": [], "lines": lines},
            )
        )
    return request_id


async def operator(unit_of_work, store_id, name, telegram_id=None):
    user_id = new_id()
    async with unit_of_work() as session:
        session.add(
            UserRow(
                id=user_id,
                store_id=store_id,
                username=f"{name}{user_id[-6:]}",
                password_hash="x",
                roles=["operator"],
                full_name=name,
                telegram_id=telegram_id,
            )
        )
    return user_id


async def call(unit_of_work, method, *args):
    async with unit_of_work() as session:
        return await getattr(console(session), method)(*args)


async def test_queue_lists_waiting_requests_oldest_first_with_unknown_count_and_new_customer(
    committed,
):
    unit_of_work, store_id, products, (ali, *_) = committed
    unknown = {"item": {"phrase": "nimadir"}, "status": "unknown", "qty": None}
    first = await waiting(unit_of_work, store_id, ali, [sure(products[0], "1"), unknown])
    second = await waiting(unit_of_work, store_id, ali, [])
    rows = await call(unit_of_work, "queue", store_id)
    assert [r.request.id for r in rows] == [first, second]
    assert rows[0].previous_orders == 0
    assert rows[0].customer_phone == "+998901110011"
    version = await call(unit_of_work, "version", store_id)
    zara = await operator(unit_of_work, store_id, "Zara")
    await call(unit_of_work, "claim", store_id, zara, first)
    assert await call(unit_of_work, "version", store_id) != version


async def test_claim_blocks_other_operator_until_expiry_and_takeover_is_audited(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    zara = await operator(unit_of_work, store_id, "Zara")
    sam = await operator(unit_of_work, store_id, "Sam")
    row = await call(unit_of_work, "claim", store_id, zara, request_id)
    assert row.operator_name == "Zara"
    with pytest.raises(VoiceClaimed):
        await call(unit_of_work, "claim", store_id, sam, request_id)
    taken = await call(unit_of_work, "claim", store_id, sam, request_id, True)
    assert taken.request.operator_id == sam
    async with unit_of_work() as session:
        actions = (
            await session.scalars(
                select(AuditLogRow.action).where(AuditLogRow.entity_id == request_id)
            )
        ).all()
    assert "voice.operator_claimed" in actions
    assert "voice.operator_takeover" in actions
    clock.advance(timedelta(minutes=11))
    expired = await call(unit_of_work, "claim", store_id, zara, request_id)
    assert expired.request.operator_id == zara


async def test_lines_are_validated_and_stored_with_fixes(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [sure(products[0], "1", "olma")])
    zara = await operator(unit_of_work, store_id, "Zara")
    with pytest.raises(VoiceLinesInvalid) as refused:
        await call(
            unit_of_work,
            "save_lines",
            store_id,
            zara,
            request_id,
            [OperatorLine(None, products[1].id, Decimal("0.0005"))],
        )
    assert refused.value.fields == {"lines.0": "qty_step"}
    row = await call(
        unit_of_work,
        "save_lines",
        store_id,
        zara,
        request_id,
        [OperatorLine("olma", products[1].id, Decimal("2"))],
    )
    parsed = row.request.parsed
    assert parsed["operator_lines"] == [
        {"phrase": "olma", "product_id": products[1].id, "qty": "2"}
    ]
    assert parsed["fixes"] == [
        {"phrase": "olma", "product_id": products[1].id, "from_product_id": products[0].id}
    ]


async def test_send_creates_a_proposal_once_and_refuses_empty_lines(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    zara = await operator(unit_of_work, store_id, "Zara")
    with pytest.raises(ProposalEmpty):
        await call(unit_of_work, "send", store_id, zara, request_id)
    await call(
        unit_of_work,
        "save_lines",
        store_id,
        zara,
        request_id,
        [OperatorLine(None, products[0].id, Decimal("2"))],
    )
    first = await call(unit_of_work, "send", store_id, zara, request_id)
    again = await call(unit_of_work, "send", store_id, zara, request_id)
    assert (first.already_sent, again.already_sent) == (False, True)
    assert again.proposal.id == first.proposal.id
    async with unit_of_work() as session:
        proposals = (
            await session.scalars(
                select(VoiceProposalRow).where(VoiceProposalRow.store_id == store_id)
            )
        ).all()
        status = await session.scalar(
            select(VoiceRequestRow.status).where(VoiceRequestRow.id == request_id)
        )
    assert len(proposals) == 1
    assert [(x["product_id"], x["status"]) for x in proposals[0].lines] == [
        (products[0].id, "sure")
    ]
    assert status == VoiceStatus.PROPOSED.value


async def test_dismiss_discards_and_later_actions_are_refused(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    zara = await operator(unit_of_work, store_id, "Zara")
    row = await call(unit_of_work, "dismiss", store_id, zara, request_id, "spam")
    assert row.request.status == VoiceStatus.DISCARDED
    with pytest.raises(VoiceNotWaiting):
        await call(unit_of_work, "claim", store_id, zara, request_id)


async def test_other_store_cannot_see_the_request(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    with pytest.raises(DomainError):
        await call(unit_of_work, "detail", new_id(), request_id)


async def test_operator_alert_messages_operators_with_telegram_and_respects_setting(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    await operator(unit_of_work, store_id, "Zara", telegram_id=7306001)
    messenger = FakeMessenger()
    async with unit_of_work() as session:
        alerts = OperatorAlerts(
            SqlOperatorRepo(session),
            SqlVoiceRequestRepo(session),
            console(session).settings,
            messenger,
        )
        assert await alerts.alert(store_id, request_id) == 1
        await console(session).settings.set("voice.operator_alert_enabled", False, store_id)
    async with unit_of_work() as session:
        off = OperatorAlerts(
            SqlOperatorRepo(session),
            SqlVoiceRequestRepo(session),
            console(session).settings,
            messenger,
        )
        assert await off.alert(store_id, request_id) == 0
    assert [m.chat_id for m in messenger.outbox] == [7306001]
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM users WHERE store_id = :s AND 'operator' = ANY(roles)"),
            {"s": store_id},
        )
        await session.execute(text("DELETE FROM audit_log WHERE store_id = :s"), {"s": store_id})


async def received(unit_of_work, store_id, user_id):
    request_id = await waiting(unit_of_work, store_id, user_id, [])
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE voice_requests SET status = 'received', error = NULL WHERE id = :i"),
            {"i": request_id},
        )
    return request_id


async def alert_jobs(unit_of_work, store_id):
    async with unit_of_work() as session:
        return (
            await session.scalars(
                select(JobRow).where(
                    JobRow.store_id == store_id, JobRow.kind == VOICE_OPERATOR_ALERT
                )
            )
        ).all()


async def test_entering_needs_operator_queues_exactly_one_alert_even_on_retry(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    request_id = await received(unit_of_work, store_id, ali)
    audio = voice_audio_factory(clock, FakeMessenger(), MemoryFileStorage())
    async with unit_of_work() as session:
        await audio(session).hand_to_operator(store_id, request_id, "unknown_items")
    async with unit_of_work() as session:
        assert await audio(session).hand_to_operator(store_id, request_id, "unknown_items") is None
        await enqueue_operator_alert(JobsService(SqlJobRepo(session), clock), store_id, request_id)
    jobs = await alert_jobs(unit_of_work, store_id)
    assert [(j.payload, j.dedupe_key, j.status) for j in jobs] == [
        ({"request_id": request_id}, f"voice.operator_alert:{request_id}", "queued")
    ]


async def test_alert_job_messages_on_shift_operators_through_real_unit_of_work(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    await operator(unit_of_work, store_id, "Zara", telegram_id=7306101)
    await operator(unit_of_work, store_id, "Sam")
    messenger = FakeMessenger()
    handler = operator_alert_job(clock, messenger)
    context = JobContext(new_id(), store_id, 1, clock.now(), unit_of_work)
    await handler({"request_id": request_id}, context)
    assert [m.chat_id for m in messenger.outbox] == [7306101]
    async with unit_of_work() as session:
        await console(session).settings.set("voice.operator_alert_enabled", False, store_id)
    await handler({"request_id": request_id}, context)
    assert len(messenger.outbox) == 1
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM users WHERE store_id = :s AND 'operator' = ANY(roles)"),
            {"s": store_id},
        )
        await session.execute(text("DELETE FROM audit_log WHERE store_id = :s"), {"s": store_id})


async def jobs_of(unit_of_work, store_id, kind):
    async with unit_of_work() as session:
        return (
            await session.scalars(
                select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == kind)
            )
        ).all()


async def proposals_of(unit_of_work, store_id):
    async with unit_of_work() as session:
        return (
            await session.scalars(
                select(VoiceProposalRow).where(VoiceProposalRow.store_id == store_id)
            )
        ).all()


async def test_send_with_lines_on_a_fresh_request_saves_and_proposes_in_one_call(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    zara = await operator(unit_of_work, store_id, "Zara")
    lines = [OperatorLine("olma", products[1].id, Decimal("2"))]
    result = await call(unit_of_work, "send", store_id, zara, request_id, lines)
    assert result.already_sent is False
    (proposal,) = await proposals_of(unit_of_work, store_id)
    assert [(x["product_id"], x["status"]) for x in proposal.lines] == [(products[1].id, "sure")]
    row = await call(unit_of_work, "detail", store_id, request_id)
    assert row.request.parsed["operator_lines"] == [
        {"phrase": "olma", "product_id": products[1].id, "qty": "2"}
    ]


async def test_send_with_invalid_lines_writes_nothing_through_real_unit_of_work(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    zara = await operator(unit_of_work, store_id, "Zara")
    with pytest.raises(VoiceLinesInvalid):
        await call(
            unit_of_work,
            "send",
            store_id,
            zara,
            request_id,
            [OperatorLine(None, new_id(), Decimal("1"))],
        )
    row = await call(unit_of_work, "detail", store_id, request_id)
    assert "operator_lines" not in row.request.parsed
    assert row.request.operator_id is None
    assert await proposals_of(unit_of_work, store_id) == []


async def test_send_without_lines_and_nothing_saved_is_refused_as_empty(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    zara = await operator(unit_of_work, store_id, "Zara")
    with pytest.raises(ProposalEmpty):
        await call(unit_of_work, "send", store_id, zara, request_id, None)


async def test_send_merges_into_the_customers_open_proposal(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    _first, open_proposal = await voice_request(
        unit_of_work, store_id, ali, [sure(products[0], "1")]
    )
    request_id = await waiting(unit_of_work, store_id, ali, [])
    zara = await operator(unit_of_work, store_id, "Zara")
    lines = [OperatorLine(None, products[1].id, Decimal("1"))]
    result = await call(unit_of_work, "send", store_id, zara, request_id, lines)
    assert result.proposal.id == open_proposal.id
    (proposal,) = await proposals_of(unit_of_work, store_id)
    assert {x["product_id"] for x in proposal.lines} == {products[0].id, products[1].id}
    assert request_id in proposal.merged_request_ids
    row = await call(unit_of_work, "detail", store_id, request_id)
    assert row.request.status == VoiceStatus.PROPOSED


async def test_to_operator_queues_exactly_one_operator_alert(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    request_id, proposal = await voice_request(
        unit_of_work, store_id, ali, [sure(products[0], "1")]
    )
    proposals = proposal_service_factory(clock)
    async with unit_of_work() as session:
        await proposals(session).to_operator(store_id, ali, proposal.id)
    jobs = await jobs_of(unit_of_work, store_id, VOICE_OPERATOR_ALERT)
    assert [(j.payload, j.dedupe_key) for j in jobs] == [
        ({"request_id": request_id}, f"voice.operator_alert:{request_id}")
    ]


async def test_saving_lines_renews_the_claim_without_changing_the_queue_version(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    zara = await operator(unit_of_work, store_id, "Zara")
    await call(unit_of_work, "claim", store_id, zara, request_id)
    version = await call(unit_of_work, "version", store_id)
    clock.advance(timedelta(minutes=1))
    row = await call(
        unit_of_work,
        "save_lines",
        store_id,
        zara,
        request_id,
        [OperatorLine(None, products[0].id, Decimal("1"))],
    )
    assert row.claimed_at == clock.now()
    assert await call(unit_of_work, "version", store_id) == version


async def test_release_by_the_claim_owner_frees_the_request_and_others_are_refused(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    request_id = await waiting(unit_of_work, store_id, ali, [])
    zara = await operator(unit_of_work, store_id, "Zara")
    sam = await operator(unit_of_work, store_id, "Sam")
    await call(unit_of_work, "claim", store_id, zara, request_id)
    with pytest.raises(VoiceClaimed):
        await call(unit_of_work, "release", store_id, sam, request_id)
    row = await call(unit_of_work, "release", store_id, zara, request_id)
    assert (row.request.operator_id, row.claimed_at) == (None, None)
    await call(unit_of_work, "claim", store_id, sam, request_id)


async def test_dismiss_replies_only_for_duplicate_and_unclear(committed):
    unit_of_work, store_id, _products, (ali, *_) = committed
    zara = await operator(unit_of_work, store_id, "Zara")
    messenger = FakeMessenger()
    handler = operator_dismissed_job(clock, messenger)
    context = JobContext(new_id(), store_id, 1, clock.now(), unit_of_work)
    queued = {}
    for reason in ("spam", "duplicate", "unclear", "called_customer"):
        request_id = await waiting(unit_of_work, store_id, ali, [])
        await call(unit_of_work, "dismiss", store_id, zara, request_id, reason)
        queued[reason] = request_id
    jobs = await jobs_of(unit_of_work, store_id, VOICE_OPERATOR_DISMISSED)
    assert sorted(j.payload["request_id"] for j in jobs) == sorted(
        [queued["duplicate"], queued["unclear"]]
    )
    for request_id in queued.values():
        await handler({"request_id": request_id}, context)
    assert [m.chat_id for m in messenger.outbox] == [500, 500]
    assert all("qabul qila olmadik" in m.text for m in messenger.outbox)
