import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from app.core.catalog.search import normalise_search_text
from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.inventory.entities import MovementDraft, MovementType
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import VOICE_PROCESS
from app.core.messaging.fakes import FakeMessenger
from app.core.storage.memory import MemoryFileStorage
from app.core.voice.entities import TelegramSender, VoiceMessage
from app.core.voice.fakes import FakeSpeechToText
from app.core.voice.matching import FakeLlmMatcher, LlmPick
from app.core.voice.parsing import LlmUnavailable, ParseResult, RequestedItem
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
    VoiceProposalRow,
    VoiceRequestRow,
)
from app.infra.db.repos.voice_matching import SqlCandidateRepo
from app.infra.inventory import inventory_service_factory
from app.infra.voice import catalog_matcher_factory, voice_intake_factory
from app.infra.worker import worker_handlers

pytestmark = pytest.mark.usefixtures("voice_orders_on")

clock = FixedClock()
D = Decimal
TABLES = (
    "voice_proposals",
    "voice_requests",
    "order_items",
    "orders",
    "stock_movements",
    "stock_levels",
    "product_aliases",
    "products",
    "audit_log",
    "config_values",
    "jobs",
    "users",
)
CATALOG = {
    "sut32": ("Sut 3,2%", "Молоко 3,2%", "piece", "1", False, ()),
    "sutq": ("Sut quyma", "Молоко разливное", "l", "0.5", False, ()),
    "non": ("Non", "Лепёшка", "piece", "1", False, (("lepyoshka", "manual", 0),)),
    "olma": ("Olma qizil", "Яблоко красное", "kg", "0.5", True, (("olma", "learned", 5),)),
    "kartoshka": ("Kartoshka", "Картофель", "kg", "0.5", True, ()),
    "tuxum": ("Tuxum", "Яйцо", "pack", "1", False, ()),
    "pishloq_g": ("Pishloq gollandiya", "Сыр голландский", "kg", "0.1", True, ()),
    "pishloq_r": ("Pishloq rossiya", "Сыр российский", "kg", "0.1", True, ()),
    "pomidor": ("Pomidor", "Помидор", "kg", "0.5", True, ()),
    "pomidor_p": ("Pomidor pastasi", "Томатная паста", "piece", "1", False, ()),
    "guruch_l": ("Guruch lazer", "Рис лазер", "kg", "1", True, ()),
    "guruch_d": ("Guruch devzira", "Рис девзира", "kg", "1", True, ()),
}
OUT_OF_STOCK = {"guruch_d"}


@pytest.fixture
async def shop(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    store_id = new_id()
    ids = {key: new_id() for key in CATALOG}
    ali, zara = new_id(), new_id()
    async with unit_of_work() as session:
        session.add(StoreRow(id=store_id, name="Match test", slug=f"mt-{uuid.uuid4().hex[:8]}"))
        await session.flush()
        for user_id, name, tg in ((ali, "Ali", 9304001), (zara, "Zara", 9304002)):
            session.add(
                UserRow(
                    id=user_id,
                    store_id=store_id,
                    password_hash="x",
                    roles=["customer"],
                    full_name=name,
                    telegram_id=tg,
                )
            )
        for key, (uz, ru, unit, step, weighed, aliases) in CATALOG.items():
            session.add(
                ProductRow(
                    id=ids[key],
                    store_id=store_id,
                    name_uz=uz,
                    name_ru=ru,
                    unit=unit,
                    step=D(step),
                    is_weighed=weighed,
                    price=10000,
                    search_text=normalise_search_text(uz, ru, *(a[0] for a in aliases)),
                )
            )
        await session.flush()
        for key, (_, _, _, _, _, aliases) in CATALOG.items():
            for alias, source, hits in aliases:
                session.add(
                    ProductAliasRow(
                        store_id=store_id, product_id=ids[key], text=alias, source=source, hits=hits
                    )
                )
        await session.flush()
        drafts = [
            MovementDraft(ids[key], D("50"), MovementType.RECEIPT, "test")
            for key in CATALOG
            if key not in OUT_OF_STOCK
        ]
        await inventory_service_factory(clock)(session).post(store_id, drafts)
        number = 0
        for customer, key, times, age, status in (
            (ali, "pishloq_g", 3, 10, "delivered"),
            (ali, "sutq", 3, 400, "delivered"),
            (ali, "sut32", 3, 5, "cancelled"),
            (zara, "pishloq_r", 3, 5, "delivered"),
        ):
            for _ in range(times):
                number += 1
                order_id = new_id()
                session.add(
                    OrderRow(
                        id=order_id,
                        store_id=store_id,
                        number=number,
                        customer_id=customer,
                        status=status,
                        source="catalog",
                        substitution_policy="best_match",
                        payment_method="cash",
                        payment_status="unpaid",
                        address={},
                        subtotal=0,
                        delivery_fee=0,
                        total=0,
                        client_id=str(uuid.uuid4()),
                        placed_at=clock.now() - timedelta(days=age),
                    )
                )
                await session.flush()
                uz, ru, unit, step, weighed, _ = CATALOG[key]
                session.add(
                    OrderItemRow(
                        store_id=store_id,
                        order_id=order_id,
                        product_id=ids[key],
                        name_uz=uz,
                        name_ru=ru,
                        unit=unit,
                        step=D(step),
                        is_weighed=weighed,
                        requested_qty=D("1"),
                        unit_price=0,
                        line_total=0,
                        status="pending",
                        sort=0,
                    )
                )
    yield unit_of_work, store_id, ids, {"ali": ali, "zara": zara}
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in TABLES:
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


def items(*specs):
    return tuple(
        RequestedItem(phrase, None if qty is None else D(qty), unit) for phrase, qty, unit in specs
    )


CASES = [
    (
        "sure by manual alias",
        "order",
        [("lepyoshka", "2", None)],
        None,
        None,
        ["sure"],
        ["non"],
        "propose",
    ),
    (
        "sure by learned alias",
        "order",
        [("olma", "1", "kg")],
        None,
        None,
        ["sure"],
        ["olma"],
        "propose",
    ),
    (
        "sure by trigram",
        "order",
        [("tuxum", "1", "pack")],
        None,
        None,
        ["sure"],
        ["tuxum"],
        "propose",
    ),
    (
        "choice between two milks",
        "order",
        [("sut", "1", None)],
        None,
        None,
        ["choice"],
        [None],
        "propose",
    ),
    (
        "choice on a typo",
        "order",
        [("pishlok", "0.5", "kg")],
        None,
        None,
        ["choice"],
        [None],
        "propose",
    ),
    (
        "history resolves the choice",
        "order",
        [("pishlok", "0.5", "kg")],
        "ali",
        None,
        ["sure"],
        ["pishloq_g"],
        "propose",
    ),
    (
        "another customer's history",
        "order",
        [("pishlok", "0.5", "kg")],
        "zara",
        None,
        ["sure"],
        ["pishloq_r"],
        "propose",
    ),
    (
        "history older than the window ignored",
        "order",
        [("sut", "1", None)],
        "ali",
        None,
        ["choice"],
        [None],
        "propose",
    ),
    (
        "cancelled orders are not history",
        "order",
        [("sut", "1", None)],
        "ali",
        None,
        ["choice"],
        [None],
        "propose",
    ),
    ("unknown phrase", "order", [("zzzz", "1", None)], None, None, ["unknown"], [None], "operator"),
    (
        "lone weak candidate is unknown",
        "order",
        [("kartoska", "1", "kg")],
        None,
        None,
        ["unknown"],
        [None],
        "operator",
    ),
    (
        "unit compatibility picks the weighed product",
        "order",
        [("pomidor", "1", "kg")],
        None,
        None,
        ["sure"],
        ["pomidor"],
        "propose",
    ),
    (
        "without a unit tomatoes are a choice",
        "order",
        [("pomidor", None, None)],
        None,
        None,
        ["choice"],
        [None],
        "propose",
    ),
    (
        "out of stock loses the tie",
        "order",
        [("guruch", "1", "kg")],
        None,
        None,
        ["choice"],
        [None],
        "propose",
    ),
    (
        "low transcript confidence",
        "order",
        [("lepyoshka", "2", None)],
        None,
        D("0.6"),
        ["sure"],
        ["non"],
        "operator",
    ),
    (
        "choice with weak transcript",
        "order",
        [("sut", "1", None)],
        None,
        D("0.9"),
        ["choice"],
        [None],
        "operator",
    ),
    (
        "sure alias with a unit mismatch becomes a choice",
        "order",
        [("lepyoshka", "1", "kg")],
        None,
        None,
        ["choice"],
        [None],
        "propose",
    ),
    ("question goes to chat", "question", [], None, None, [], [], "chat"),
    (
        "all lines sure",
        "order",
        [("lepyoshka", "2", None), ("tuxum", "1", "pack"), ("pomidor", "1", "kg")],
        None,
        D("0.9"),
        ["sure", "sure", "sure"],
        ["non", "tuxum", "pomidor"],
        "propose",
    ),
    (
        "one unknown line",
        "order",
        [("tuxum", "1", None), ("zzzz", "1", None)],
        None,
        None,
        ["sure", "unknown"],
        ["tuxum", None],
        "operator",
    ),
]


@pytest.mark.parametrize(
    ("name", "intent", "specs", "customer", "transcript", "statuses", "chosen", "route"),
    CASES,
    ids=[case[0] for case in CASES],
)
async def test_fixed_case_routing(
    shop, name, intent, specs, customer, transcript, statuses, chosen, route
):
    unit_of_work, store_id, ids, people = shop
    parsed = ParseResult(intent, items(*specs), "uz", "rule")
    async with unit_of_work() as session:
        result = await catalog_matcher_factory(clock)(session).match(
            store_id, people.get(customer) if customer else None, parsed, transcript
        )
    assert [line.status for line in result.lines] == statuses
    assert [line.chosen for line in result.lines] == [ids[c] if c else None for c in chosen]
    assert result.route == route


async def test_choice_lists_close_products_with_scores_and_out_of_stock_last(shop):
    unit_of_work, store_id, ids, _ = shop
    parsed = ParseResult("order", items(("guruch", "1", "kg")), "uz", "rule")
    async with unit_of_work() as session:
        result = await catalog_matcher_factory(clock)(session).match(store_id, None, parsed, None)
    candidates = result.lines[0].candidates
    assert [c.product_id for c in candidates] == [ids["guruch_l"], ids["guruch_d"]]
    assert [c.score for c in candidates] == [D("0.850"), D("0.800")]
    assert [c.availability.value for c in candidates] == ["in", "out"]
    assert candidates[0].name_uz == "Guruch lazer"
    assert candidates[0].unit == "kg"
    assert candidates[0].is_weighed is True
    assert candidates[0].step == D("1.000")


async def test_sure_line_normalises_qty_to_the_step(shop):
    unit_of_work, store_id, _ids, _ = shop
    parsed = ParseResult("order", items(("tuxum", "2.4", None)), "uz", "rule")
    async with unit_of_work() as session:
        result = await catalog_matcher_factory(clock)(session).match(store_id, None, parsed, None)
    assert result.lines[0].qty == D("2.000")
    assert result.confidence == D("1.000")


async def test_candidate_sources_alias_trigram_and_history(shop):
    unit_of_work, store_id, _ids, people = shop
    parsed = ParseResult("order", items(("olma", "1", "kg"), ("pishlok", "1", "kg")), "uz", "r")
    async with unit_of_work() as session:
        result = await catalog_matcher_factory(clock)(session).match(
            store_id, people["ali"], parsed, None
        )
    assert result.lines[0].candidates[0].sources == ("alias", "trigram")
    assert result.lines[1].candidates[0].sources == ("trigram", "history")
    assert result.lines[1].candidates[0].score == D("0.900")


async def test_repo_scopes_candidates_to_the_store(shop, db_engine):
    unit_of_work, _, _, _ = shop
    async with unit_of_work() as session:
        repo = SqlCandidateRepo(session)
        assert await repo.alias_hits(new_id(), "lepyoshka", ["lepyoshka"], 10) == []
        counts = await repo.purchase_counts(
            new_id(), new_id(), clock.now() - timedelta(days=1000), "cancelled", [new_id()]
        )
    assert counts == {}


SAM = TelegramSender(9304003, "Sam", "uz")


async def voice_job(unit_of_work, store_id, transcript, stt_confidence, picker=None, attempt=1):
    message = VoiceMessage(SAM.telegram_id, 41, "file-m1", "m1", 6, "audio/ogg", 100)
    async with unit_of_work() as session:
        result = await voice_intake_factory(clock)(session, store_id).receive(SAM, message)
    messenger, storage = FakeMessenger(), MemoryFileStorage()
    messenger.files["file-m1"] = b"OggS-note"
    stt = FakeSpeechToText()
    stt.next_text(transcript, "uz", stt_confidence)
    async with unit_of_work() as session:
        job = await session.scalar(
            select(JobRow).where(JobRow.store_id == store_id, JobRow.kind == VOICE_PROCESS)
        )
    handler = worker_handlers(clock, messenger, storage, stt, None, picker)[VOICE_PROCESS]
    await handler(job.payload, JobContext(job.id, store_id, attempt, clock.now(), unit_of_work))
    async with unit_of_work() as session:
        row = await session.get(VoiceRequestRow, result.request.id)
        actions = list(
            await session.scalars(
                select(AuditLogRow.action).where(
                    AuditLogRow.store_id == store_id, AuditLogRow.entity_id == row.id
                )
            )
        )
    return row, messenger, actions


@pytest.mark.parametrize(
    ("transcript", "stt_confidence", "error", "route", "confidence"),
    [
        ("ikki lepyoshka", 0.9, None, "propose", "0.900"),
        ("ikki lepyoshka", 0.5, None, "operator", "0.500"),
        ("bir kilo zzzz", 0.9, "unknown_items", "operator", "0.000"),
    ],
    ids=["propose", "low confidence", "unknown items"],
)
async def test_pipeline_stores_matches_and_routes_through_the_real_worker(
    shop, transcript, stt_confidence, error, route, confidence
):
    unit_of_work, store_id, ids, _ = shop
    row, messenger, actions = await voice_job(unit_of_work, store_id, transcript, stt_confidence)
    status = "proposed" if error is None else "needs_operator"
    assert (row.status, row.error) == (status, error)
    assert row.parsed["route"] == route
    assert row.parsed["confidence"] == confidence
    assert row.confidence == D(confidence)
    assert row.parsed["transcript_confidence"] == str(D(str(stt_confidence)).quantize(D("0.001")))
    assert row.parsed["intent"] == "order"
    assert row.parsed["items"]
    [line] = row.parsed["lines"]
    assert set(line) == {"item", "status", "chosen", "qty", "notes", "candidates"}
    if route == "propose":
        assert line["chosen"] == ids["non"]
        assert line["qty"] == "2.000"
        [top, *_] = line["candidates"]
        assert top["name_uz"] == "Non"
        assert top["sources"][0] == "alias"
        assert {"score", "unit", "step", "is_weighed", "price", "availability"} <= set(top)
    assert "voice.matched" in actions
    assert ("voice.needs_operator" in actions) is (error is not None)
    assert len(messenger.sent()) == (0 if error is None else 1)


async def test_partly_understood_order_is_shown_to_the_customer_with_the_unclear_item(shop):
    unit_of_work, store_id, ids, _ = shop
    row, _, actions = await voice_job(unit_of_work, store_id, "ikki lepyoshka, bir kilo zzzz", 0.9)
    assert (row.status, row.error) == ("proposed", None)
    assert row.parsed["route"] == "operator"
    assert [line["status"] for line in row.parsed["lines"]] == ["sure", "unknown"]
    assert "voice.needs_operator" not in actions
    async with unit_of_work() as session:
        proposal = await session.scalar(
            select(VoiceProposalRow).where(VoiceProposalRow.voice_request_id == row.id)
        )
    assert [line["status"] for line in proposal.lines] == ["sure", "unknown"]
    assert proposal.lines[0]["product_id"] == ids["non"]


async def test_partial_proposals_can_be_switched_off_so_unclear_orders_wait_for_an_operator(shop):
    unit_of_work, store_id, _, _ = shop
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set("voice.propose_partial", False, store_id)
    row, messenger, actions = await voice_job(unit_of_work, store_id, "ikki lepyoshka", 0.5)
    assert (row.status, row.error) == ("needs_operator", "low_confidence")
    assert "voice.needs_operator" in actions
    assert len(messenger.sent()) == 1


async def test_pipeline_question_goes_to_chat_without_matching(shop):
    unit_of_work, store_id, _, _ = shop
    row, _, actions = await voice_job(unit_of_work, store_id, "assalomu alaykum", 0.9)
    assert (row.status, row.error) == ("needs_operator", "chat_message")
    assert "route" not in row.parsed
    assert "voice.matched" not in actions


async def test_fake_llm_pick_on_a_strong_trigram_resolves_an_unknown_line_to_sure_in_the_pipeline(
    shop,
):
    unit_of_work, store_id, ids, _ = shop
    picker = FakeLlmMatcher({"kartoska": LlmPick(ids["kartoshka"], D("0.9"))})
    row, _, _ = await voice_job(unit_of_work, store_id, "bir kilo kartoska", 0.9, picker)
    [call] = picker.calls
    assert ids["kartoshka"] in call[2]
    assert len(call[2]) <= 10
    [line] = row.parsed["lines"]
    assert line["status"] == "sure"
    assert line["chosen"] == ids["kartoshka"]
    assert line["candidates"][0]["product_id"] == ids["kartoshka"]
    assert line["candidates"][0]["score"] == "0.850"
    assert "llm" in line["candidates"][0]["sources"]
    assert row.parsed["route"] == "propose"


async def test_llm_error_keeps_the_line_unknown(shop):
    unit_of_work, store_id, _, _ = shop
    picker = FakeLlmMatcher(error=LlmUnavailable(message="down"))
    row, _, _ = await voice_job(unit_of_work, store_id, "bir kilo kartoska", 0.9, picker)
    assert [line["status"] for line in row.parsed["lines"]] == ["unknown"]
    assert row.error == "unknown_items"


async def test_a_failing_match_stage_retries_then_hands_to_operator_on_the_last_attempt(shop):
    unit_of_work, store_id, _, _ = shop
    picker = FakeLlmMatcher(error=RuntimeError("matcher bug"))
    with pytest.raises(RuntimeError):
        await voice_job(unit_of_work, store_id, "bir kilo kartoska", 0.9, picker)


async def test_the_last_failing_match_attempt_sends_match_failed_to_the_operator(shop):
    unit_of_work, store_id, _, _ = shop
    picker = FakeLlmMatcher(error=RuntimeError("matcher bug"))
    row, messenger, actions = await voice_job(
        unit_of_work, store_id, "bir kilo kartoska", 0.9, picker, attempt=5
    )
    assert (row.status, row.error) == ("needs_operator", "match_failed")
    assert row.confidence is None
    assert row.parsed["transcript_confidence"] == "0.900"
    assert "voice.matched" not in actions
    assert len(messenger.sent()) == 1


async def test_picker_is_not_called_in_the_pipeline_when_every_line_is_sure(shop):
    unit_of_work, store_id, _, _ = shop
    picker = FakeLlmMatcher()
    row, _, _ = await voice_job(unit_of_work, store_id, "ikki lepyoshka", 0.9, picker)
    assert picker.calls == []
    assert row.parsed["route"] == "propose"


async def test_chat_message_keeps_transcript_confidence_in_parsed_and_no_match_confidence(shop):
    unit_of_work, store_id, _, _ = shop
    row, _, _ = await voice_job(unit_of_work, store_id, "assalomu alaykum", 0.8)
    assert row.parsed["transcript_confidence"] == "0.800"
    assert row.confidence is None


async def test_candidate_repo_ignores_a_second_store_with_the_same_alias_and_customer(
    shop, db_engine
):
    unit_of_work, store_id, ids, people = shop
    other_store, other_product = new_id(), new_id()
    async with unit_of_work() as session:
        session.add(StoreRow(id=other_store, name="Other", slug=f"mo-{uuid.uuid4().hex[:8]}"))
        await session.flush()
        session.add(
            ProductRow(
                id=other_product,
                store_id=other_store,
                name_uz="Non boshqa",
                name_ru="Non boshqa",
                unit="piece",
                step=D("1"),
                is_weighed=False,
                price=1,
                search_text="non boshqa",
            )
        )
        await session.flush()
        session.add(
            ProductAliasRow(
                store_id=other_store, product_id=other_product, text="lepyoshka", source="manual"
            )
        )
    try:
        async with unit_of_work() as session:
            repo = SqlCandidateRepo(session)
            here = await repo.alias_hits(store_id, "lepyoshka", ["lepyoshka"], 10)
            there = await repo.alias_hits(other_store, "lepyoshka", ["lepyoshka"], 10)
            counts = await repo.purchase_counts(
                other_store,
                people["ali"],
                clock.now() - timedelta(days=1000),
                "cancelled",
                [ids["pishloq_g"]],
            )
        assert [h.product.id for h in here] == [ids["non"]]
        assert [h.product.id for h in there] == [other_product]
        assert counts == {}
    finally:
        async with unit_of_work() as session:
            await session.execute(text("SET LOCAL session_replication_role = replica"))
            for table in ("product_aliases", "products"):
                await session.execute(
                    text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": other_store}
                )
            await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": other_store})


async def test_an_exact_manual_alias_is_found_beyond_fifty_fragment_hits(shop):
    unit_of_work, store_id, ids, _ = shop
    async with unit_of_work() as session:
        for n in range(55):
            session.add(
                ProductAliasRow(
                    store_id=store_id,
                    product_id=ids["tuxum"],
                    text=f"qatiq {n}",
                    source="learned",
                    hits=100,
                )
            )
        session.add(
            ProductAliasRow(
                store_id=store_id, product_id=ids["sutq"], text="Qatiq", source="manual"
            )
        )
    async with unit_of_work() as session:
        hits = await SqlCandidateRepo(session).alias_hits(store_id, "qatiq", ["qatiq"], 50)
    assert any(h.product.id == ids["sutq"] and h.text == "Qatiq" for h in hits)
