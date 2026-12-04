from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.core.clock import FixedClock
from app.core.ids import new_id
from app.core.jobs.registry import VOICE_PROPOSAL_EXPIRE, VOICE_PROPOSAL_SEND
from app.core.voice.entities import VoiceStatus
from app.core.voice.proposals import (
    ProposalAddressRequired,
    ProposalBadChoice,
    ProposalChoicePending,
    ProposalClosed,
    ProposalNotFound,
    ProposalRefused,
    ProposalTotalUnseen,
)
from app.infra.db.engine import build_session_factory, unit_of_work_factory
from app.infra.db.models import (
    AddressRow,
    JobRow,
    OrderRow,
    ProductRow,
    StockReservationRow,
    VoiceProposalRow,
    VoiceRequestRow,
)
from app.infra.db.repos.voice import SqlVoiceRequestRepo
from app.infra.voice_proposals import proposal_service_factory
from tests.integration.test_f106_stock_ledger_db import seed
from tests.integration.test_f209_orders_db import TABLES, add_customer, adjust

clock = FixedClock()
build = proposal_service_factory(clock)


def candidate(product):
    return {
        "product_id": product.id,
        "name_uz": product.name_uz,
        "name_ru": product.name_ru,
        "unit": product.unit,
        "step": str(product.step),
        "price": product.price,
    }


@pytest.fixture
async def committed(db_engine):
    unit_of_work = unit_of_work_factory(build_session_factory(db_engine))
    async with unit_of_work() as session:
        store_id, ids = await seed(session, 3)
        for product_id in ids:
            await adjust(session).adjust(store_id, None, product_id, "5", "opening")
        from tests.integration.test_f209_orders_db import DeliveryZoneRow

        session.add(
            DeliveryZoneRow(
                id=new_id(),
                store_id=store_id,
                name="Markaz",
                centre_lat=Decimal("40.782100"),
                centre_lng=Decimal("72.344200"),
                radius_km=Decimal("3"),
                fee=8000,
                active=True,
            )
        )
        ali = await add_customer(session, store_id, ids[2], "1", "+998901110011")
        products = [await session.get(ProductRow, i) for i in ids]
    yield unit_of_work, store_id, products, ali
    async with unit_of_work() as session:
        await session.execute(text("SET LOCAL session_replication_role = replica"))
        for table in ("voice_proposals", "voice_requests", "jobs", *TABLES):
            await session.execute(text(f"DELETE FROM {table} WHERE store_id = :s"), {"s": store_id})
        await session.execute(text("DELETE FROM stores WHERE id = :s"), {"s": store_id})


async def voice_request(unit_of_work, store_id, user_id, lines, intent="order", removed=()):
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
                duration_seconds=3,
                status=VoiceStatus.TRANSCRIBED.value,
                parsed={
                    "intent": intent,
                    "items": [],
                    "removed": [{"phrase": p} for p in removed],
                    "lines": lines,
                    "route": "propose",
                },
            )
        )
    async with unit_of_work() as session:
        request = await SqlVoiceRequestRepo(session).get(store_id, request_id)
        proposal = await build(session).create_from_match(request)
    return request_id, proposal


def sure(product, qty, phrase="x"):
    return {
        "item": {"phrase": phrase},
        "status": "sure",
        "chosen": product.id,
        "qty": qty,
        "candidates": [candidate(product)],
    }


def choice(products, qty, phrase="yog"):
    return {
        "item": {"phrase": phrase},
        "status": "choice",
        "chosen": None,
        "qty": qty,
        "candidates": [candidate(p) for p in products],
    }


async def count(session, model, store_id):
    return await session.scalar(select(func.count()).where(model.store_id == store_id))


async def test_proposal_view_lists_lines_choices_and_totals_with_delivery_fee(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    _, proposal = await voice_request(
        unit_of_work, store_id, user_id, [sure(products[0], "2"), choice(products[1:], "1")]
    )
    async with unit_of_work() as session:
        view = await build(session).view(store_id, proposal.id)
        jobs = await session.scalars(select(JobRow.kind).where(JobRow.store_id == store_id))
        kinds = list(jobs)
    assert [x.status for x in view.lines] == ["sure", "choice"]
    assert view.lines[0].name == products[0].name_uz
    assert view.lines[0].line_total == products[0].price * 2
    assert len(view.lines[1].choices) == 2
    assert view.subtotal == products[0].price * 2
    assert view.delivery_fee == 8000
    assert view.total == view.subtotal + 8000
    assert view.can_confirm is False
    assert VOICE_PROPOSAL_SEND in kinds
    assert VOICE_PROPOSAL_EXPIRE in kinds


async def test_nothing_is_ordered_until_confirm_and_confirm_is_idempotent(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    request_id, proposal = await voice_request(
        unit_of_work, store_id, user_id, [sure(products[0], "2"), choice(products[1:], "1")]
    )
    async with unit_of_work() as session:
        assert await count(session, OrderRow, store_id) == 0
        assert await count(session, StockReservationRow, store_id) == 0
    with pytest.raises(ProposalChoicePending):
        async with unit_of_work() as session:
            await build(session).confirm(store_id, user_id, proposal.id)
    line_id = proposal.lines[1].line_id
    with pytest.raises(ProposalBadChoice):
        async with unit_of_work() as session:
            await build(session).choose(store_id, user_id, proposal.id, line_id, products[0].id)
    async with unit_of_work() as session:
        await build(session).choose(store_id, user_id, proposal.id, line_id, products[1].id)
    with pytest.raises(ProposalTotalUnseen):
        async with unit_of_work() as session:
            await build(session).confirm(store_id, user_id, proposal.id)
    async with unit_of_work() as session:
        shown = (await build(session).view(store_id, proposal.id)).total
    async with unit_of_work() as session:
        assert await count(session, OrderRow, store_id) == 0
        first = await build(session).confirm(store_id, user_id, proposal.id, shown)
    async with unit_of_work() as session:
        again = await build(session).confirm(store_id, user_id, proposal.id, shown)
        orders = list(await session.scalars(select(OrderRow).where(OrderRow.store_id == store_id)))
        request = await session.get(VoiceRequestRow, request_id)
    assert first.created
    assert not again.created
    assert again.order_id == first.order_id
    assert len(orders) == 1
    assert orders[0].source == "voice"
    assert orders[0].subtotal == products[0].price * 2 + products[1].price
    assert request.status == VoiceStatus.CONFIRMED.value


async def test_follow_up_adds_to_and_removes_from_the_open_proposal(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    _, proposal = await voice_request(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    _, merged = await voice_request(
        unit_of_work, store_id, user_id, [sure(products[0], "2"), sure(products[1], "1", "non")]
    )
    assert merged.id == proposal.id
    assert [(x.product_id, x.qty) for x in merged.lines] == [
        (products[0].id, Decimal("3")),
        (products[1].id, Decimal("1")),
    ]
    _, removed = await voice_request(
        unit_of_work, store_id, user_id, [sure(products[1], None, "non")], intent="remove"
    )
    assert [x.product_id for x in removed.lines] == [products[0].id]
    async with unit_of_work() as session:
        assert await count(session, VoiceProposalRow, store_id) == 1


async def test_first_time_customer_without_address_cannot_confirm(committed):
    unit_of_work, store_id, products, (user_id, address_id) = committed
    async with unit_of_work() as session:
        await session.execute(text("DELETE FROM addresses WHERE id = :a"), {"a": address_id})
    _, proposal = await voice_request(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    async with unit_of_work() as session:
        view = await build(session).view(store_id, proposal.id)
    assert view.address_needed is True
    with pytest.raises(ProposalAddressRequired):
        async with unit_of_work() as session:
            await build(session).confirm(store_id, user_id, proposal.id)
    async with unit_of_work() as session:
        assert await count(session, OrderRow, store_id) == 0
        assert await count(session, AddressRow, store_id) == 0


async def test_other_customer_cannot_touch_a_proposal(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    _, proposal = await voice_request(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    with pytest.raises(ProposalNotFound):
        async with unit_of_work() as session:
            await build(session).confirm(store_id, new_id(), proposal.id)


async def test_cancel_closes_and_discards_and_expire_marks_expired(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    request_id, proposal = await voice_request(
        unit_of_work, store_id, user_id, [sure(products[0], "1")]
    )
    async with unit_of_work() as session:
        await build(session).cancel(store_id, user_id, proposal.id)
        request = await session.get(VoiceRequestRow, request_id)
    assert request.status == VoiceStatus.DISCARDED.value
    with pytest.raises(ProposalClosed):
        async with unit_of_work() as session:
            await build(session).confirm(store_id, user_id, proposal.id)
    _, second = await voice_request(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    later = FixedClock(second.expires_at)
    async with unit_of_work() as session:
        expired = await proposal_service_factory(later)(session).expire(store_id, second.id)
    assert expired.status == "expired"


async def test_edit_copies_resolved_lines_to_the_cart(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    _, proposal = await voice_request(unit_of_work, store_id, user_id, [sure(products[0], "2")])
    async with unit_of_work() as session:
        await build(session).edit(store_id, user_id, proposal.id)
        row = await session.get(VoiceProposalRow, proposal.id)
        qty = await session.scalar(
            text("SELECT qty FROM cart_items WHERE product_id = :p"), {"p": products[0].id}
        )
    assert row.status == "edited"
    assert qty == Decimal("2.000")


async def test_confirm_keeps_the_customers_own_cart_lines(committed):
    from app.core.orders.cart import CartOwner

    unit_of_work, store_id, products, (user_id, _) = committed
    async with unit_of_work() as session:
        await build(session).placement.cart.add_requested(
            store_id, CartOwner(user_id=user_id), [(products[2].id, products[2], Decimal("1"))]
        )
    cart_sql = text("SELECT product_id, qty FROM cart_items WHERE store_id = :s")
    async with unit_of_work() as session:
        before = (await session.execute(cart_sql, {"s": store_id})).all()
    _, proposal = await voice_request(unit_of_work, store_id, user_id, [sure(products[0], "2")])
    async with unit_of_work() as session:
        shown = (await build(session).view(store_id, proposal.id)).total
        await build(session).confirm(store_id, user_id, proposal.id, shown)
    async with unit_of_work() as session:
        rows = (await session.execute(cart_sql, {"s": store_id})).all()
        order = await session.scalar(select(OrderRow).where(OrderRow.store_id == store_id))
    assert products[2].id in [str(p) for p, _ in before]
    assert sorted(rows) == sorted(before)
    assert products[0].id not in [str(p) for p, _ in rows]
    assert order.subtotal == products[0].price * 2


async def test_closing_moves_every_merged_request(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    first, proposal = await voice_request(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    second, _ = await voice_request(unit_of_work, store_id, user_id, [sure(products[1], "1")])
    async with unit_of_work() as session:
        await build(session).cancel(store_id, user_id, proposal.id)
    async with unit_of_work() as session:
        statuses = [(await session.get(VoiceRequestRow, i)).status for i in (first, second)]
    assert statuses == [VoiceStatus.DISCARDED.value] * 2


async def test_open_proposal_past_expiry_is_expired_before_a_new_one_starts(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    _, old = await voice_request(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    async with unit_of_work() as session:
        early = await build(session).expire(store_id, old.id)
        queued = await session.scalar(
            select(func.count()).where(
                JobRow.store_id == store_id,
                JobRow.kind == VOICE_PROPOSAL_EXPIRE,
                JobRow.status == "queued",
            )
        )
    assert early is None
    assert queued >= 1
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE voice_proposals SET expires_at = :t WHERE id = :i"),
            {"i": old.id, "t": clock.now() - timedelta(minutes=1)},
        )
    _, fresh = await voice_request(unit_of_work, store_id, user_id, [sure(products[1], "1")])
    async with unit_of_work() as session:
        old_row = await session.get(VoiceProposalRow, old.id)
    assert fresh.id != old.id
    assert old_row.status == "expired"


async def test_confirm_in_a_yandex_only_zone_needs_prepayment_and_keeps_the_proposal(committed):
    unit_of_work, store_id, products, (user_id, _) = committed
    async with unit_of_work() as session:
        await session.execute(
            text("UPDATE delivery_zones SET yandex_only = true WHERE store_id = :s"),
            {"s": store_id},
        )
    _, proposal = await voice_request(unit_of_work, store_id, user_id, [sure(products[0], "1")])
    async with unit_of_work() as session:
        shown = (await build(session).view(store_id, proposal.id)).total
    with pytest.raises(ProposalRefused) as refused:
        async with unit_of_work() as session:
            await build(session).confirm(store_id, user_id, proposal.id, shown)
    assert refused.value.fields["reason"] == "order.prepayment_required"
    async with unit_of_work() as session:
        assert await count(session, OrderRow, store_id) == 0
        row = await session.get(VoiceProposalRow, proposal.id)
    assert row.status == "open"
    assert row.order_id is None
