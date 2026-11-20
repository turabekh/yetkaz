from decimal import Decimal

import pytest
from sqlalchemy import select, text

from app.core.catalog.aliases import MAX_LEARNED_PER_PRODUCT, AliasTaken
from app.core.catalog.entities import AliasSource, ProductAlias
from app.core.ids import new_id
from app.core.voice.operator import OperatorLine
from app.core.voice.parsing import ParseResult, RequestedItem
from app.infra.accounts import settings_service_factory
from app.infra.catalog import alias_learning_factory, product_service_factory
from app.infra.db.models import AuditLogRow, ProductAliasRow, ProductRow, VoiceRequestRow
from app.infra.db.repos.aliases import SqlAliasRepo
from app.infra.voice import catalog_matcher_factory
from tests.integration.test_f305_proposals_db import build, choice, clock, voice_request
from tests.integration.test_f305_proposals_db import committed as f305_committed
from tests.integration.test_f306_operator_console_db import console, operator, waiting

f305_committed = f305_committed
learning = alias_learning_factory(clock)
PHRASE = "qizil meva"


@pytest.fixture
async def committed(f305_committed):
    unit_of_work, store_id, _products, _ali = f305_committed
    yield f305_committed
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM product_aliases WHERE store_id = :s"), {"s": store_id}
        )


async def aliases(unit_of_work, store_id, phrase=PHRASE):
    async with unit_of_work() as session:
        rows = await session.scalars(
            select(ProductAliasRow).where(
                ProductAliasRow.store_id == store_id, ProductAliasRow.text == phrase
            )
        )
        return {r.product_id: (r.source, r.hits, r.last_used_at) for r in rows}


async def learn(unit_of_work, store_id, fixes, request_id=None):
    async with unit_of_work() as session:
        return await learning(session).learn(store_id, fixes, None, request_id)


async def match(unit_of_work, store_id, phrase=PHRASE):
    parsed = ParseResult("order", (RequestedItem(phrase, Decimal("1"), None),), "uz", "rule")
    async with unit_of_work() as session:
        return await catalog_matcher_factory(clock)(session).match(store_id, None, parsed, None)


async def operator_send(unit_of_work, store_id, ali, product, phrase=PHRASE):
    unknown = {"item": {"phrase": phrase}, "status": "unknown", "qty": None}
    request_id = await waiting(unit_of_work, store_id, ali, [unknown])
    zara = await operator(unit_of_work, store_id, "Zara")
    line = OperatorLine(phrase, product.id, Decimal("1"))
    async with unit_of_work() as session:
        await console(session).send(store_id, zara, request_id, [line])
    return request_id, zara, line


async def test_operator_fix_makes_the_next_identical_phrase_match_sure_through_the_matcher(
    committed,
):
    unit_of_work, store_id, products, (ali, *_) = committed
    before = (await match(unit_of_work, store_id)).lines[0]
    assert before.status != "sure"
    request_id, *_ = await operator_send(unit_of_work, store_id, ali, products[1])
    after = (await match(unit_of_work, store_id)).lines[0]
    assert after.status == "sure"
    assert after.chosen == products[1].id
    learned = await aliases(unit_of_work, store_id)
    assert learned[products[1].id][:2] == ("learned", 1)
    async with unit_of_work() as session:
        product = await session.get(ProductRow, products[1].id)
        request = await session.get(VoiceRequestRow, request_id)
        actions = list(
            await session.scalars(
                select(AuditLogRow.action).where(AuditLogRow.entity_id == request_id)
            )
        )
    assert PHRASE in product.search_text
    assert request.parsed["learned_fix_keys"] == [f"{PHRASE}|{products[1].id}"]
    assert "alias.learned" in actions


async def test_operator_send_learns_once_per_request_even_when_sent_again(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    request_id, zara, line = await operator_send(unit_of_work, store_id, ali, products[1])
    async with unit_of_work() as session:
        again = await console(session).send(store_id, zara, request_id, [line])
    assert again.already_sent
    assert (await aliases(unit_of_work, store_id))[products[1].id][1] == 1


async def test_learning_again_strengthens_the_learned_alias_and_stamps_last_used(committed):
    unit_of_work, store_id, products, _ali = committed
    fix = {"phrase": PHRASE, "product_id": products[0].id, "from_product_id": None}
    await learn(unit_of_work, store_id, [fix])
    await learn(unit_of_work, store_id, [fix])
    source, hits, last_used = (await aliases(unit_of_work, store_id))[products[0].id]
    assert (source, hits) == ("learned", 2)
    assert last_used == clock.now()


async def test_existing_manual_alias_is_only_touched_and_stays_manual(committed):
    unit_of_work, store_id, products, _ali = committed
    async with unit_of_work() as session:
        await SqlAliasRepo(session).add(
            ProductAlias(new_id(), store_id, products[0].id, "Qizil Meva", AliasSource.MANUAL, 0)
        )
    await learn(unit_of_work, store_id, [{"phrase": PHRASE, "product_id": products[0].id}])
    rows = await aliases(unit_of_work, store_id, "Qizil Meva")
    assert rows[products[0].id][:2] == ("manual", 1)
    assert await aliases(unit_of_work, store_id) == {}


async def test_conflicting_fix_takes_a_hit_from_the_other_learned_alias_and_deletes_it_at_zero(
    committed,
):
    unit_of_work, store_id, products, _ali = committed
    to_first = {"phrase": PHRASE, "product_id": products[0].id}
    to_second = {"phrase": PHRASE, "product_id": products[1].id}
    await learn(unit_of_work, store_id, [to_first, to_first])
    await learn(unit_of_work, store_id, [to_second])
    rows = await aliases(unit_of_work, store_id)
    assert rows[products[0].id][1] == 1
    assert rows[products[1].id][1] == 1
    await learn(unit_of_work, store_id, [to_second])
    rows = await aliases(unit_of_work, store_id)
    assert set(rows) == {products[1].id}
    async with unit_of_work() as session:
        first = await session.get(ProductRow, products[0].id)
    assert PHRASE not in first.search_text


async def test_manual_alias_of_another_product_is_never_decremented(committed):
    unit_of_work, store_id, products, _ali = committed
    async with unit_of_work() as session:
        await SqlAliasRepo(session).add(
            ProductAlias(new_id(), store_id, products[0].id, PHRASE, AliasSource.MANUAL, 1)
        )
    await learn(unit_of_work, store_id, [{"phrase": PHRASE, "product_id": products[1].id}])
    rows = await aliases(unit_of_work, store_id)
    assert rows[products[0].id][:2] == ("manual", 1)
    assert rows[products[1].id][:2] == ("learned", 1)


async def test_phrases_are_cleaned_and_own_names_numbers_and_bad_fixes_are_skipped(committed):
    unit_of_work, store_id, products, _ali = committed
    own = products[0].name_uz.upper()
    learned = await learn(
        unit_of_work,
        store_id,
        [
            {"phrase": "2 kilo  Qizil  meva", "product_id": products[1].id},
            {"phrase": own, "product_id": products[0].id},
            {"phrase": "5", "product_id": products[0].id},
            {"phrase": "olma", "product_id": new_id()},
            "junk",
            {"phrase": None, "product_id": products[0].id},
        ],
    )
    assert learned == [{"phrase": PHRASE, "product_id": products[1].id}]


async def choose_and(unit_of_work, store_id, ali, products, finish):
    async with unit_of_work() as session:
        await session.execute(
            text("DELETE FROM voice_proposals WHERE store_id = :s"), {"s": store_id}
        )
    _, proposal = await voice_request(
        unit_of_work, store_id, ali, [choice(products[:2], "1", PHRASE)]
    )
    async with unit_of_work() as session:
        await build(session).choose(
            store_id, ali, proposal.id, proposal.lines[0].line_id, products[1].id
        )
    assert await aliases(unit_of_work, store_id) == {} or finish != "cancel"
    async with unit_of_work() as session:
        if finish == "cancel":
            await build(session).cancel(store_id, ali, proposal.id)
            return
        shown = (await build(session).view(store_id, proposal.id)).total
    async with unit_of_work() as session:
        await build(session).confirm(store_id, ali, proposal.id, shown)


async def test_customer_choice_teaches_only_on_confirm_and_cancel_teaches_nothing(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    await choose_and(unit_of_work, store_id, ali, products, "cancel")
    assert await aliases(unit_of_work, store_id) == {}
    await choose_and(unit_of_work, store_id, ali, products, "confirm")
    assert (await aliases(unit_of_work, store_id))[products[1].id][:2] == ("learned", 1)


async def test_customer_choice_never_wears_down_an_operator_taught_alias(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    await learn(unit_of_work, store_id, [{"phrase": PHRASE, "product_id": products[0].id}])
    await choose_and(unit_of_work, store_id, ali, products, "confirm")
    rows = await aliases(unit_of_work, store_id)
    assert rows[products[0].id][:2] == ("learned", 1)
    assert rows[products[1].id][:2] == ("learned", 1)


async def test_customer_choice_teaches_nothing_when_the_setting_is_off(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    async with unit_of_work() as session:
        await settings_service_factory(clock)(session).set(
            "voice.learn_from_customer_choice", False, store_id
        )
    await choose_and(unit_of_work, store_id, ali, products, "confirm")
    assert await aliases(unit_of_work, store_id) == {}


async def test_manual_alias_with_other_apostrophe_is_touched_not_duplicated_and_survives_patch(
    committed,
):
    unit_of_work, store_id, products, _ali = committed
    manual = "Go'sht"
    async with unit_of_work() as session:
        await SqlAliasRepo(session).add(
            ProductAlias(new_id(), store_id, products[0].id, manual, AliasSource.MANUAL, 0)
        )
    await learn(unit_of_work, store_id, [{"phrase": "go\u02bbsht", "product_id": products[0].id}])
    async with unit_of_work() as session:
        rows = list(
            await session.scalars(
                select(ProductAliasRow).where(ProductAliasRow.product_id == products[0].id)
            )
        )
    assert [(r.text, r.source, r.hits) for r in rows] == [(manual, "manual", 1)]
    async with unit_of_work() as session:
        detail = await product_service_factory(clock)(session).update(
            store_id, products[0].id, {"aliases": [manual]}
        )
    assert [(a.text, a.source) for a in detail.aliases] == [(manual, AliasSource.MANUAL)]


async def test_learning_failure_rolls_back_to_the_savepoint_and_the_rest_commits(committed):
    unit_of_work, store_id, products, _ali = committed
    async with unit_of_work() as session:
        session.add(
            ProductAliasRow(
                id=new_id(),
                store_id=store_id,
                product_id=products[0].id,
                text="keep me",
                source="manual",
                hits=0,
            )
        )
        learned = await learning(session).learn_safely(
            store_id, [{"phrase": PHRASE, "product_id": new_id()}, "x"], None
        )
        session.add(
            ProductAliasRow(
                id=new_id(),
                store_id=store_id,
                product_id=products[0].id,
                text="after",
                source="manual",
                hits=0,
            )
        )
    assert learned == []
    assert set(await aliases(unit_of_work, store_id, "keep me")) == {products[0].id}
    assert set(await aliases(unit_of_work, store_id, "after")) == {products[0].id}


async def test_learning_that_hits_the_unique_index_is_skipped_inside_a_savepoint(committed):
    unit_of_work, store_id, products, _ali = committed

    class Clashing(SqlAliasRepo):
        async def by_text(self, store_id, value):
            return []

    async with unit_of_work() as session:
        await SqlAliasRepo(session).add(
            ProductAlias(new_id(), store_id, products[0].id, PHRASE, AliasSource.LEARNED, 3)
        )
    async with unit_of_work() as session:
        service = learning(session)
        service.repo = Clashing(session)
        learned = await service.learn_safely(
            store_id, [{"phrase": PHRASE, "product_id": products[0].id}], None
        )
        session.add(
            ProductAliasRow(
                id=new_id(),
                store_id=store_id,
                product_id=products[0].id,
                text="after",
                source="manual",
                hits=0,
            )
        )
    assert learned == []
    assert (await aliases(unit_of_work, store_id))[products[0].id][1] == 3
    assert set(await aliases(unit_of_work, store_id, "after")) == {products[0].id}


async def test_operator_resend_learns_only_fixes_not_learned_before(committed):
    unit_of_work, store_id, products, (ali, *_) = committed
    items = [
        {"item": {"phrase": p}, "status": "unknown", "qty": None} for p in (PHRASE, "sariq meva")
    ]
    request_id = await waiting(unit_of_work, store_id, ali, items)
    zara = await operator(unit_of_work, store_id, "Zara")
    first = OperatorLine(PHRASE, products[1].id, Decimal("1"))
    second = OperatorLine("sariq meva", products[0].id, Decimal("1"))
    async with unit_of_work() as session:
        await console(session).send(store_id, zara, request_id, [first])
    async with unit_of_work() as session:
        row = await session.get(VoiceRequestRow, request_id)
        parsed = dict(row.parsed)
        parsed.pop("operator_sent_at", None)
        row.status = "needs_operator"
        row.parsed = parsed
    async with unit_of_work() as session:
        await console(session).send(store_id, zara, request_id, [first, second])
    assert (await aliases(unit_of_work, store_id))[products[1].id][1] == 1
    assert (await aliases(unit_of_work, store_id, "sariq meva"))[products[0].id][1] == 1


async def test_learned_aliases_per_product_are_capped_dropping_the_weakest_oldest(committed):
    unit_of_work, store_id, products, _ali = committed
    strong = {"phrase": "kuchli nom", "product_id": products[0].id}
    await learn(unit_of_work, store_id, [strong, strong])
    weak = [
        {"phrase": f"nom {chr(97 + i // 26)}{chr(97 + i % 26)}", "product_id": products[0].id}
        for i in range(MAX_LEARNED_PER_PRODUCT)
    ]
    await learn(unit_of_work, store_id, weak)
    async with unit_of_work() as session:
        texts = set(
            await session.scalars(
                select(ProductAliasRow.text).where(
                    ProductAliasRow.store_id == store_id,
                    ProductAliasRow.product_id == products[0].id,
                    ProductAliasRow.source == "learned",
                )
            )
        )
    assert len(texts) == MAX_LEARNED_PER_PRODUCT
    assert "kuchli nom" in texts
    assert weak[0]["phrase"] not in texts
    assert weak[-1]["phrase"] in texts


async def test_unique_alias_per_product_is_enforced_by_the_database_case_insensitively(
    committed,
):
    unit_of_work, store_id, products, _ali = committed
    async with unit_of_work() as session:
        await SqlAliasRepo(session).add(
            ProductAlias(new_id(), store_id, products[0].id, PHRASE, AliasSource.LEARNED, 1)
        )
    with pytest.raises(AliasTaken):
        async with unit_of_work() as session:
            await SqlAliasRepo(session).add(
                ProductAlias(new_id(), store_id, products[0].id, "QIZIL MEVA", AliasSource.MANUAL)
            )
