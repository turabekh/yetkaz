import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_PROCESS
from app.core.messaging.fakes import FakeMessenger
from app.core.storage.memory import MemoryFileStorage
from app.core.voice.entities import TelegramSender, VoiceMessage
from app.core.voice.fakes import FakeSpeechToText
from app.core.voice.parsing import (
    FakeLlmOrderParser,
    LlmRejected,
    LlmUnavailable,
    ParseResult,
    RequestedItem,
)
from app.core.voice.stt import SttRejected
from app.infra.accounts import settings_service_factory
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import AuditLogRow, JobRow, StoreRow, VoiceRequestRow
from app.infra.environment import ProcessEnvironment
from app.infra.llm.anthropic import AnthropicOrderParser
from app.infra.voice import llm_adapters_state, llm_selector, voice_intake_factory
from app.infra.worker import worker_handlers

pytestmark = pytest.mark.usefixtures("voice_orders_on")

clock = FixedClock()
ALI = TelegramSender(9303001, "Ali", "uz")
TABLES = ("voice_proposals", "voice_requests", "jobs", "audit_log", "config_values", "users")
LLM_ORDER = ParseResult("order", (RequestedItem("olma", Decimal("2.000"), "kg"),), "uz", "llm")


@pytest.fixture
async def store(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    store_id = new_id()
    async with unit_of_work() as session:
        session.add(StoreRow(id=store_id, name="Parse test", slug=f"prs-{uuid.uuid4().hex[:8]}"))
    yield unit_of_work, store_id
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in TABLES:
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


async def set_setting(unit_of_work, store_id, key, value):
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set(key, value, store_id)


async def voice(
    unit_of_work, store_id, transcript, llm=None, attempts=(1,), sender=ALI, stt_error=None
):
    message = VoiceMessage(sender.telegram_id, 31, "file-p1", "p1", 6, "audio/ogg", 100)
    async with unit_of_work() as session:
        result = await voice_intake_factory(clock)(session, store_id).receive(sender, message)
    messenger, storage = FakeMessenger(), MemoryFileStorage()
    messenger.files["file-p1"] = b"OggS-note"
    stt = FakeSpeechToText()
    if stt_error is None:
        stt.next_text(transcript, "uz", 0.9)
    else:
        stt.next_error(stt_error)
    async with unit_of_work() as session:
        job = await session.scalar(
            select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == VOICE_PROCESS)
        )
    handler = worker_handlers(clock, messenger, storage, stt, llm)[VOICE_PROCESS]
    errors = []
    for attempt in attempts:
        try:
            await handler(
                job.payload, JobContext(job.id, store_id, attempt, clock.now(), unit_of_work)
            )
        except Exception as error:
            errors.append(error)
    async with unit_of_work() as session:
        row = await session.get(VoiceRequestRow, result.request.id)
    return row, messenger, errors


async def test_rule_parse_is_stored_as_jsonb_and_routed_to_unknown_items_without_the_llm(store):
    unit_of_work, store_id = store
    await set_setting(unit_of_work, store_id, "voice.llm_always", False)
    llm = FakeLlmOrderParser()
    row, messenger, _ = await voice(unit_of_work, store_id, "ikki kilo olma va bir litr sut", llm)
    assert (row.status, row.error) == ("needs_operator", "unknown_items")
    assert {
        k: v
        for k, v in row.parsed.items()
        if k not in ("lines", "confidence", "route", "transcript_confidence")
    } == {
        "intent": "order",
        "items": [
            {"phrase": "olma", "qty": "2.000", "unit": "kg", "note": None},
            {"phrase": "sut", "qty": "1.000", "unit": "l", "note": None},
        ],
        "removed": [],
        "confident": True,
        "parser": "rule",
        "provider": None,
        "model": None,
        "language": "uz",
    }
    assert llm.calls == []
    assert len(messenger.sent()) == 1
    async with unit_of_work() as session:
        actions = list(
            await session.scalars(
                select(AuditLogRow.action)
                .where(AuditLogRow.store_id == store_id)
                .order_by(AuditLogRow.created_at, AuditLogRow.id)
            )
        )
    assert actions.index("voice.transcribed") < actions.index("voice.parsed")
    assert actions.index("voice.parsed") < actions.index("voice.needs_operator")


@pytest.mark.parametrize("transcript", ["olma bormi?", "assalomu alaykum"])
async def test_question_or_other_intent_goes_to_the_operator_as_a_chat_message(store, transcript):
    unit_of_work, store_id = store
    row, _, _ = await voice(unit_of_work, store_id, transcript)
    assert (row.status, row.error) == ("needs_operator", "chat_message")
    assert row.parsed["intent"] in ("question", "other")
    assert row.parsed["parser"] == "rule"


async def test_llm_result_replaces_a_rule_parse_that_found_nothing(store):
    unit_of_work, store_id = store
    llm = FakeLlmOrderParser()
    llm.next_result(ParseResult("question", (), "uz", "llm"))
    row, _, _ = await voice(unit_of_work, store_id, "assalomu alaykum", llm)
    assert len(llm.calls) == 1
    assert (row.parsed["parser"], row.parsed["intent"]) == ("llm", "question")
    assert (row.status, row.error) == ("needs_operator", "chat_message")


async def test_llm_always_setting_uses_the_llm_even_when_the_rule_parser_found_items(store):
    unit_of_work, store_id = store
    await set_setting(unit_of_work, store_id, "voice.llm_always", True)
    llm = FakeLlmOrderParser()
    llm.next_result(LLM_ORDER)
    row, _, _ = await voice(unit_of_work, store_id, "uch dona olma", llm)
    assert len(llm.calls) == 1
    assert row.parsed["parser"] == "llm"


async def test_unavailable_llm_retries_the_job_then_a_later_attempt_stores_the_llm_result(store):
    unit_of_work, store_id = store
    llm = FakeLlmOrderParser()
    llm.next_error(LlmUnavailable())
    llm.next_result(LLM_ORDER)
    row, messenger, errors = await voice(
        unit_of_work, store_id, "2-3 kilo olma", llm, attempts=(1, 2)
    )
    assert [type(e) for e in errors] == [LlmUnavailable]
    assert len(llm.calls) == 2
    assert row.parsed["parser"] == "llm"
    assert (row.status, row.error) == ("needs_operator", "unknown_items")
    assert len(messenger.sent()) == 1


async def test_after_the_first_failed_attempt_nothing_is_parsed_yet(store):
    unit_of_work, store_id = store
    llm = FakeLlmOrderParser()
    llm.next_error(LlmUnavailable())
    row, messenger, errors = await voice(unit_of_work, store_id, "salom", llm)
    assert len(errors) == 1
    assert (row.status, row.transcript) == ("transcribed", "salom")
    assert "intent" not in row.parsed
    assert row.confidence is None
    assert messenger.sent() == []


async def test_last_attempt_llm_failure_keeps_the_rule_result(store):
    unit_of_work, store_id = store
    llm = FakeLlmOrderParser()
    llm.next_error(LlmUnavailable())
    row, _, errors = await voice(unit_of_work, store_id, "salom", llm, attempts=(5,))
    assert errors == []
    assert row.parsed["parser"] == "rule"
    assert (row.status, row.error) == ("needs_operator", "chat_message")


async def test_rejected_llm_keeps_the_rule_result_without_retrying(store):
    unit_of_work, store_id = store
    llm = FakeLlmOrderParser()
    llm.next_error(LlmRejected())
    row, _, errors = await voice(unit_of_work, store_id, "salom", llm)
    assert errors == []
    assert len(llm.calls) == 1
    assert row.parsed["parser"] == "rule"


async def test_selector_uses_anthropic_only_when_chosen_and_a_key_is_set(store, monkeypatch):
    unit_of_work, store_id = store
    select_llm = llm_selector()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-f303")
    async with unit_of_work() as session:
        assert await select_llm(settings_service_factory(clock)(session), store_id) is None
    await set_setting(unit_of_work, store_id, "voice.llm_provider", "anthropic")
    async with unit_of_work() as session:
        chosen = await select_llm(settings_service_factory(clock)(session), store_id)
    assert isinstance(chosen, AnthropicOrderParser)
    assert "claude-opus-5-5" in repr(chosen)
    assert "low" in repr(chosen)
    monkeypatch.setenv("ANTHROPIC_API_KEY", " ")
    async with unit_of_work() as session:
        assert await select_llm(settings_service_factory(clock)(session), store_id) is None


async def test_fake_provider_parses_with_rules_only(store):
    unit_of_work, store_id = store
    row, _, _ = await voice(unit_of_work, store_id, "salom")
    assert row.parsed["parser"] == "rule"


async def test_a_rule_parse_that_is_not_confident_goes_to_the_llm_and_stores_provider_and_model(
    store,
):
    unit_of_work, store_id = store
    llm = FakeLlmOrderParser(model="fake-model-1")
    llm.next_result(LLM_ORDER)
    row, _, _ = await voice(unit_of_work, store_id, "2-3 kilo olma", llm)
    assert len(llm.calls) == 1
    assert row.parsed["items"] == [{"phrase": "olma", "qty": "2.000", "unit": "kg", "note": None}]
    assert (row.parsed["parser"], row.parsed["provider"], row.parsed["model"]) == (
        "llm",
        "fake",
        "fake-model-1",
    )
    assert row.parsed["confident"] is True
    assert (row.status, row.error) == ("needs_operator", "unknown_items")


async def test_with_llm_always_off_a_confident_rule_parse_does_not_call_the_llm(store):
    unit_of_work, store_id = store
    await set_setting(unit_of_work, store_id, "voice.llm_always", False)
    llm = FakeLlmOrderParser()
    row, _, _ = await voice(unit_of_work, store_id, "ikki kilo olma", llm)
    assert llm.calls == []
    assert (row.parsed["parser"], row.parsed["provider"]) == ("rule", None)


async def test_removed_items_and_confidence_are_stored_with_the_rule_parse(store):
    unit_of_work, store_id = store
    row, _, _ = await voice(unit_of_work, store_id, "ikki non, olma kerak emas")
    assert row.parsed["items"] == [{"phrase": "non", "qty": "2.000", "unit": None, "note": None}]
    assert row.parsed["removed"] == [{"phrase": "olma", "qty": None, "unit": None, "note": None}]
    assert row.parsed["confident"] is True


async def test_llm_sees_no_open_proposal_and_the_transcript_language(store):
    unit_of_work, store_id = store
    llm = FakeLlmOrderParser()
    llm.next_result(LLM_ORDER)
    await voice(unit_of_work, store_id, "2-3 kilo olma", llm)
    [(text, context)] = llm.calls
    assert text == "2-3 kilo olma"
    assert (context.open_proposal, context.language) == (False, "uz")


async def test_llm_add_intent_is_downgraded_to_order_without_an_open_proposal(store):
    unit_of_work, store_id = store
    llm = FakeLlmOrderParser()
    llm.next_result(ParseResult("add", LLM_ORDER.items, "uz", "llm"))
    row, _, _ = await voice(unit_of_work, store_id, "2-3 kilo olma", llm)
    assert (row.parsed["parser"], row.parsed["intent"]) == ("llm", "order")


async def test_llm_items_whose_phrase_shares_no_word_with_the_transcript_are_dropped(store):
    unit_of_work, store_id = store
    llm = FakeLlmOrderParser()
    invented = RequestedItem("pepsi", Decimal("1.000"), "piece")
    llm.next_result(ParseResult("order", (*LLM_ORDER.items, invented), "uz", "llm"))
    row, _, _ = await voice(unit_of_work, store_id, "2-3 kilo olma", llm)
    assert row.parsed["parser"] == "llm"
    assert [item["phrase"] for item in row.parsed["items"]] == ["olma"]


async def test_an_llm_result_with_only_invented_items_keeps_the_rule_items(store):
    unit_of_work, store_id = store
    await set_setting(unit_of_work, store_id, "voice.llm_always", True)
    llm = FakeLlmOrderParser()
    llm.next_result(ParseResult("order", (RequestedItem("pepsi", None, None),), "uz", "llm"))
    row, _, _ = await voice(unit_of_work, store_id, "uch dona non", llm)
    assert row.parsed["parser"] == "rule"
    assert [item["phrase"] for item in row.parsed["items"]] == ["non"]


ZARA = TelegramSender(9303002, "Zara", "ru")
ROUTE_MESSAGES = [
    (
        ALI,
        "ikki kilo olma",
        "unknown_items",
        "Ovozli buyurtmangizni oldik. Operatorimiz tekshirib, tez orada savatingizni yuboradi.",
    ),
    (
        ZARA,
        "два кило яблок",
        "unknown_items",
        "Мы получили ваш голосовой заказ. Оператор проверит \u0435\u0433\u043e и скоро "
        "пришлёт корзину.",
    ),
    (
        ALI,
        "olma bormi?",
        "chat_message",
        "Xabaringizni oldik. Operatorimiz tez orada javob beradi.",
    ),
    (ZARA, "привет", "chat_message", "Мы получили ваше сообщение. Оператор скоро ответит."),
]


@pytest.mark.parametrize(("sender", "transcript", "reason", "expected"), ROUTE_MESSAGES)
async def test_customer_gets_the_wording_for_the_route_in_their_language(
    store, sender, transcript, reason, expected
):
    unit_of_work, store_id = store
    row, messenger, _ = await voice(unit_of_work, store_id, transcript, sender=sender)
    assert row.error == reason
    assert [m.text for m in messenger.sent()] == [expected]


async def test_route_wording_is_an_editable_setting(store):
    unit_of_work, store_id = store
    await set_setting(unit_of_work, store_id, "voice.operator_chat_uz", "Rahmat, Ali!")
    _, messenger, _ = await voice(unit_of_work, store_id, "salom")
    assert [m.text for m in messenger.sent()] == ["Rahmat, Ali!"]


def test_dev_page_lists_the_llm_adapter_with_key_state_and_model_but_no_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-f303-dev")
    state = llm_adapters_state(ProcessEnvironment())
    assert "voice.llm_provider" in state
    assert "AnthropicOrderParser (key set" in state
    assert "claude-opus-5-5" in state
    assert "FakeLlmOrderParser" in state
    assert "sk-ant-f303-dev" not in state
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert "key missing" in llm_adapters_state(ProcessEnvironment())


async def test_speech_to_text_failure_keeps_the_operator_help_wording(store):
    unit_of_work, store_id = store
    row, messenger, _ = await voice(unit_of_work, store_id, "", stt_error=SttRejected())
    assert row.error == "stt_rejected"
    assert [m.text for m in messenger.sent()] == [
        "Ovozli xabaringizni ololmadik. Operatorimiz tez orada yordam beradi."
    ]
