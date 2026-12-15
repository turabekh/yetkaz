import logging
import uuid
from datetime import timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import Text, cast, func, select, text

from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_PROCESS
from app.core.messaging.fakes import FakeMessenger
from app.core.storage.memory import MemoryFileStorage
from app.core.voice.audio import AudioConversionFailed
from app.core.voice.entities import TelegramSender, VoiceMessage
from app.core.voice.fakes import FakeAudioConverter, FakeSpeechToText
from app.core.voice.stt import SttRejected, SttUnavailable
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import (
    AuditLogRow,
    JobRow,
    OrderItemRow,
    OrderRow,
    ProductAliasRow,
    ProductRow,
    StoreRow,
    UserRow,
    VoiceRequestRow,
)
from app.infra.db.repos.voice import SqlVoiceHintRepo
from app.infra.environment import ProcessEnvironment
from app.infra.stt.elevenlabs import ElevenLabsSpeechToText
from app.infra.voice import stt_adapters_state, voice_intake_factory
from app.infra.worker import worker_handlers

pytestmark = pytest.mark.usefixtures("voice_orders_on")

clock = FixedClock()
ALI = TelegramSender(9302001, "Ali", "uz")
TABLES = (
    "order_items",
    "orders",
    "product_aliases",
    "voice_proposals",
    "voice_requests",
    "jobs",
    "audit_log",
    "config_values",
    "products",
    "users",
)
SECRET = "sk-f302-secret-value"


@pytest.fixture
async def store(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    store_id = new_id()
    async with unit_of_work() as session:
        session.add(StoreRow(id=store_id, name="STT test", slug=f"stt-{uuid.uuid4().hex[:8]}"))
    yield unit_of_work, store_id
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in TABLES:
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


async def receive(unit_of_work, store_id):
    message = VoiceMessage(ALI.telegram_id, 21, "file-s1", "s1", 8, "audio/ogg", 100)
    async with unit_of_work() as session:
        return await voice_intake_factory(clock)(session, store_id).receive(ALI, message)


async def run_job(unit_of_work, store_id, messenger, storage, stt=None, attempt=1):
    async with unit_of_work() as session:
        job = await session.scalar(
            select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == VOICE_PROCESS)
        )
    handler = worker_handlers(clock, messenger, storage, stt)[VOICE_PROCESS]
    await handler(job.payload, JobContext(job.id, store_id, attempt, clock.now(), unit_of_work))


async def request_row(unit_of_work, request_id):
    async with unit_of_work() as session:
        return await session.get(VoiceRequestRow, request_id)


async def set_setting(unit_of_work, store_id, key, value):
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set(key, value, store_id)


async def audit_actions(unit_of_work, store_id):
    async with unit_of_work() as session:
        return list(
            await session.scalars(
                select(AuditLogRow.action)
                .where(AuditLogRow.store_id == store_id)
                .order_by(AuditLogRow.created_at, AuditLogRow.id)
            )
        )


def harness():
    messenger, storage = FakeMessenger(), MemoryFileStorage()
    messenger.files["file-s1"] = b"OggS-note"
    return messenger, storage


async def test_fake_provider_sends_the_stored_voice_to_the_operator_and_tells_the_customer(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id)
    messenger, storage = harness()
    await run_job(unit_of_work, store_id, messenger, storage)
    row = await request_row(unit_of_work, result.request.id)
    assert row.audio_key is not None
    assert (row.status, row.error, row.transcript) == ("needs_operator", "stt_unavailable", None)
    [sent] = messenger.sent()
    assert sent.chat_id == ALI.telegram_id
    assert "Operator" in sent.text


@pytest.mark.parametrize("provider", ["elevenlabs", "aisha"])
async def test_real_provider_without_a_key_falls_back_to_the_operator(store, monkeypatch, provider):
    unit_of_work, store_id = store
    monkeypatch.setenv("ELEVENLABS_API_KEY", "  ")
    monkeypatch.delenv("AISHA_API_KEY", raising=False)
    await set_setting(unit_of_work, store_id, "voice.stt_provider", provider)
    result = await receive(unit_of_work, store_id)
    messenger, storage = harness()
    await run_job(unit_of_work, store_id, messenger, storage)
    row = await request_row(unit_of_work, result.request.id)
    assert (row.status, row.error) == ("needs_operator", "stt_unavailable")
    assert len(messenger.sent()) == 1


async def test_transcript_is_stored_parsed_and_handed_to_the_operator_as_unknown_items(
    store,
):
    unit_of_work, store_id = store
    async with unit_of_work() as session:
        for name, active in (("Olma", True), ("Non", True), ("Eski sut", False)):
            session.add(
                ProductRow(
                    store_id=store_id,
                    name_uz=name,
                    name_ru=f"{name} ru",
                    unit="piece",
                    step=Decimal("1.000"),
                    price=1000,
                    active=active,
                )
            )
    result = await receive(unit_of_work, store_id)
    messenger, storage = harness()
    stt = FakeSpeechToText()
    stt.next_text("ikki kilo olma", "uz", 0.87)
    await run_job(unit_of_work, store_id, messenger, storage, stt)
    row = await request_row(unit_of_work, result.request.id)
    assert row.transcript == "ikki kilo olma"
    assert row.transcript_language == "uz"
    assert row.parsed["transcript_confidence"] == "0.870"
    assert row.provider == "fake"
    assert (row.status, row.error) == ("needs_operator", "unknown_items")
    [call] = stt.calls
    assert call.audio == b"OggS-note"
    assert call.mime == "audio/ogg"
    assert call.language == "uz"
    assert {"Olma", "Olma ru", "Non", "Non ru"} <= set(call.hints)
    assert "Eski sut" not in call.hints
    actions = await audit_actions(unit_of_work, store_id)
    assert actions.index("voice.transcribed") < actions.index("voice.needs_operator")
    assert len(messenger.sent()) == 1


async def test_unavailable_stt_retries_and_a_later_attempt_transcribes(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id)
    messenger, storage = harness()
    stt = FakeSpeechToText()
    stt.next_error(SttUnavailable())
    stt.next_text("bir non", "uz", None)
    with pytest.raises(SttUnavailable):
        await run_job(unit_of_work, store_id, messenger, storage, stt, attempt=1)
    row = await request_row(unit_of_work, result.request.id)
    assert (row.status, row.audio_key is not None) == ("received", True)
    assert messenger.sent() == []
    await run_job(unit_of_work, store_id, messenger, storage, stt, attempt=2)
    row = await request_row(unit_of_work, result.request.id)
    assert (row.transcript, row.confidence, row.error) == ("bir non", Decimal("0"), "unknown_items")
    assert messenger.downloads == ["file-s1"]


async def test_unavailable_stt_on_the_last_attempt_goes_to_the_operator(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id)
    messenger, storage = harness()
    stt = FakeSpeechToText()
    stt.next_error(SttUnavailable())
    await run_job(unit_of_work, store_id, messenger, storage, stt, attempt=5)
    row = await request_row(unit_of_work, result.request.id)
    assert (row.status, row.error, row.transcript) == ("needs_operator", "stt_failed", None)
    assert len(messenger.sent()) == 1


@pytest.mark.parametrize(
    ("error", "reason"),
    [(SttRejected(), "stt_rejected"), (AudioConversionFailed(), "audio_conversion_failed")],
)
async def test_rejected_audio_goes_to_the_operator_without_retrying(store, error, reason):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id)
    messenger, storage = harness()
    stt = FakeSpeechToText()
    stt.next_error(error)
    await run_job(unit_of_work, store_id, messenger, storage, stt, attempt=1)
    row = await request_row(unit_of_work, result.request.id)
    assert (row.status, row.error) == ("needs_operator", reason)
    assert len(messenger.sent()) == 1


async def test_stt_failures_never_put_the_api_key_in_logs_or_job_errors(store, caplog):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id)
    messenger, storage = harness()

    def reply(request):
        assert request.headers["xi-api-key"] == SECRET
        return httpx.Response(503, text=f"upstream echoed {SECRET}")

    stt = ElevenLabsSpeechToText(SECRET, FakeAudioConverter(), transport=httpx.MockTransport(reply))
    caplog.set_level(logging.DEBUG)
    with pytest.raises(SttUnavailable) as raised:
        await run_job(unit_of_work, store_id, messenger, storage, stt, attempt=1)
    assert SECRET not in str(raised.value)
    assert SECRET not in repr(stt)
    await run_job(unit_of_work, store_id, messenger, storage, stt, attempt=5)
    assert SECRET not in caplog.text
    row = await request_row(unit_of_work, result.request.id)
    assert SECRET not in (row.error or "")
    async with unit_of_work() as session:
        audit = await session.scalar(
            select(func.count())
            .select_from(AuditLogRow)
            .where(
                AuditLogRow.store_id == store_id,
                cast(AuditLogRow.after, Text).contains(SECRET),
            )
        )
    assert audit == 0


def test_dev_page_lists_the_speech_to_text_adapters_with_key_state_but_no_values(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", SECRET)
    monkeypatch.delenv("AISHA_API_KEY", raising=False)
    state = stt_adapters_state(ProcessEnvironment())
    assert "ElevenLabsSpeechToText (key set)" in state
    assert "AishaSpeechToText (key missing)" in state
    assert "FakeSpeechToText" in state
    assert SECRET not in state


class LosingStorage(MemoryFileStorage):
    async def get(self, key):
        return None


async def test_missing_stored_audio_goes_to_the_operator_as_audio_missing(store):
    unit_of_work, store_id = store
    result = await receive(unit_of_work, store_id)
    messenger, storage = FakeMessenger(), LosingStorage()
    messenger.files["file-s1"] = b"OggS-note"
    stt = FakeSpeechToText()
    stt.next_text("bir non")
    await run_job(unit_of_work, store_id, messenger, storage, stt)
    row = await request_row(unit_of_work, result.request.id)
    assert (row.status, row.error) == ("needs_operator", "voice.audio_missing")
    assert stt.calls == []


async def seed_customer(session, store_id, name):
    user = UserRow(
        id=new_id(),
        store_id=store_id,
        password_hash="x",
        roles=["customer"],
        full_name=name,
        telegram_id=uuid.uuid4().int % 10**12,
    )
    session.add(user)
    await session.flush()
    return user.id


def seed_product(session, store_id, name):
    product = ProductRow(
        id=new_id(),
        store_id=store_id,
        name_uz=name,
        name_ru=name,
        unit="piece",
        step=Decimal("1.000"),
        price=1000,
        active=True,
    )
    session.add(product)
    return product


async def seed_order(session, store_id, customer_id, products, placed_at, number):
    order = OrderRow(
        id=new_id(),
        store_id=store_id,
        number=number,
        customer_id=customer_id,
        status="confirmed",
        source="catalog",
        substitution_policy="call_me",
        payment_method="cash",
        payment_status="unpaid",
        amount_paid=0,
        address={},
        subtotal=1000,
        delivery_fee=0,
        total=1000,
        client_id=str(uuid.uuid4()),
        placed_at=placed_at,
    )
    session.add(order)
    await session.flush()
    for sort, product in enumerate(products):
        session.add(
            OrderItemRow(
                store_id=store_id,
                order_id=order.id,
                product_id=product.id,
                name_uz=product.name_uz,
                name_ru=product.name_ru,
                unit="piece",
                step=Decimal("1.000"),
                is_weighed=False,
                requested_qty=Decimal("1.000"),
                unit_price=1000,
                line_total=1000,
                status="pending",
                sort=sort,
            )
        )
    await session.flush()


async def test_popular_product_names_rank_frequently_ordered_products_first(store):
    unit_of_work, store_id = store
    now = clock.now()
    async with unit_of_work() as session:
        ali = await seed_customer(session, store_id, "Ali")
        _apple, bread, milk, zest = (
            seed_product(session, store_id, n) for n in ("Apple", "Bread", "Milk", "Zest")
        )
        await session.flush()
        await seed_order(session, store_id, ali, [zest, bread], now, 1)
        await seed_order(session, store_id, ali, [zest, bread], now, 2)
        await seed_order(session, store_id, ali, [zest], now, 3)
        await seed_order(
            session, store_id, ali, [milk, milk, milk, milk], now - timedelta(days=200), 4
        )
    async with unit_of_work() as session:
        names = await SqlVoiceHintRepo(session).popular_product_names(
            store_id, now - timedelta(days=90), 10
        )
        top = await SqlVoiceHintRepo(session).popular_product_names(
            store_id, now - timedelta(days=90), 2
        )
    assert names == ["Zest", "Bread", "Apple", "Milk"]
    assert top == ["Zest", "Bread"]


async def test_customer_aliases_return_only_aliases_of_products_this_customer_ordered(store):
    unit_of_work, store_id = store
    now = clock.now()
    async with unit_of_work() as session:
        ali = await seed_customer(session, store_id, "Ali")
        zara = await seed_customer(session, store_id, "Zara")
        apple, bread, milk = (
            seed_product(session, store_id, n) for n in ("Apple", "Bread", "Milk")
        )
        await session.flush()
        for product, alias, hits in (
            (apple, "olmacha", 1),
            (apple, "yabloko", 5),
            (bread, "nonchik", 3),
            (milk, "sutcha", 9),
        ):
            session.add(
                ProductAliasRow(store_id=store_id, product_id=product.id, text=alias, hits=hits)
            )
        await seed_order(session, store_id, ali, [apple, bread], now, 1)
        await seed_order(session, store_id, zara, [milk], now, 2)
    async with unit_of_work() as session:
        aliases = await SqlVoiceHintRepo(session).customer_aliases(store_id, ali, 10)
        capped = await SqlVoiceHintRepo(session).customer_aliases(store_id, ali, 1)
    assert aliases == ["yabloko", "nonchik", "olmacha"]
    assert capped == ["yabloko"]
