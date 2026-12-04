from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from app.bot.dispatcher import build_dispatcher
from app.bot.services import BotServices
from app.bot.texts import CATALOGUES
from app.core.messaging.fakes import CallbackAnswer, SentMessage
from app.core.telegram.entities import LinkedUser
from app.core.telegram.fakes import InMemoryCallbackRepo, InMemoryTelegramUsers
from app.core.telegram.service import CallbackService
from app.core.voice.proposal_message import (
    CANCEL,
    CHOOSE,
    CONFIRM,
    EDIT,
    ProposalMessageService,
    ProposalTapService,
)
from app.core.voice.proposals import EditResult
from tests.bot.builders import NOW, callback_update, contact_update, location_update
from tests.bot.test_f207_bot_addresses import STORE, Harness
from tests.unit.test_f305_proposal_message import (
    ALI,
    SAM,
    FakeProposals,
    StubProposal,
    choice,
    sure,
    view,
)

UZ = CATALOGUES["uz"]


@dataclass
class FakeJobs:
    queued: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    async def enqueue(self, kind: str, payload: dict[str, Any], store_id: str) -> None:
        self.queued.append((kind, payload))


@dataclass
class RouterProposals(FakeProposals):
    jobs: FakeJobs = field(default_factory=FakeJobs)

    edit_counts: tuple[int, int] = (2, 0)

    async def edit(self, *args: Any) -> EditResult:
        self.calls.append(("edit", args))
        return EditResult("https://shop.test/cart", *self.edit_counts)

    async def open_for(self, store_id: str, customer_id: str) -> Any:
        if customer_id != self.proposal.customer_id:
            return None
        return SimpleNamespace(id=self.proposal.id, updated_at=NOW, revision="r1")

    async def bump(self, *args: Any) -> Any:
        return None

    async def check_revision(self, *args: Any) -> None:
        return None


class ProposalHarness(Harness):
    def __init__(self) -> None:
        super().__init__()
        self.tg_users = InMemoryTelegramUsers()
        self.callbacks = CallbackService(
            InMemoryCallbackRepo(),
            self.clock,
            STORE,
        )
        self.fake = RouterProposals(StubProposal(chat_id=ALI), view((sure(1), choice())))
        self.dispatcher = build_dispatcher(
            BotServices(
                self.chat_scope,
                self.messenger,
                addresses=self.address_scope,
                proposals=self.proposal_scope,
            )
        )

    def link(self, telegram_id: int, user_id: str) -> None:
        self.tg_users.add(telegram_id, LinkedUser(user_id, "uz", ("customer",)))

    @asynccontextmanager
    async def proposal_scope(self) -> AsyncIterator[ProposalTapService]:
        yield ProposalTapService(self.fake, self.callbacks, self.tg_users, STORE)  # type: ignore[arg-type]

    async def send_proposal(self) -> SentMessage:
        sender = ProposalMessageService(
            self.fake,  # type: ignore[arg-type]
            self.callbacks,
            self.tg_users,
            self.messenger,
            STORE,
        )
        await sender.send(self.fake.proposal.id)
        return self.messenger.outbox[-1]

    def answers(self) -> list[str | None]:
        return [x.text for x in self.messenger.outbox if isinstance(x, CallbackAnswer)]


def button(message: Any, prefix: str) -> str:
    rows = message.keyboard.rows
    return next(b.callback for row in rows for b in row if b.callback.startswith(prefix))


@pytest.fixture
async def h() -> ProposalHarness:
    harness = ProposalHarness()
    harness.set_locale("uz", ALI)
    harness.link(ALI, "user-ali")
    harness.link(SAM, "user-sam")
    harness.message = await harness.send_proposal()
    return harness


async def test_choose_tap_updates_the_proposal_and_a_second_tap_is_already_done(h) -> None:
    data = button(h.message, CHOOSE)
    await h.feed(callback_update(ALI, data))
    await h.feed(callback_update(ALI, data))
    assert [name for name, _ in h.fake.calls] == ["choose"]
    assert h.answers() == [None, UZ["proposal_already_done"]]


async def test_confirm_tap_passes_the_shown_total(h) -> None:
    await h.feed(callback_update(ALI, button(h.message, CONFIRM)))
    assert h.fake.calls == [("confirm", (STORE, "user-ali", "pr-1", 68000, None))]
    assert h.answers() == [None]


async def test_edit_tap_copies_to_the_cart_and_offers_the_shop(h) -> None:
    await h.feed(callback_update(ALI, button(h.message, EDIT)))
    assert [name for name, _ in h.fake.calls] == ["edit"]
    sent = h.messenger.sent()[-1]
    assert sent.text == UZ["proposal_open_shop"]
    assert sent.keyboard.rows[0][0].webapp_url == "https://shop.test/cart"


async def test_cancel_tap_cancels(h) -> None:
    await h.feed(callback_update(ALI, button(h.message, CANCEL)))
    assert [name for name, _ in h.fake.calls] == ["cancel"]


async def test_another_users_tap_is_refused_and_the_owner_can_still_use_it(h) -> None:
    data = button(h.message, CONFIRM)
    await h.feed(callback_update(SAM, data))
    assert h.answers() == [UZ["proposal_refused"]]
    assert h.fake.calls == []
    await h.feed(callback_update(ALI, data))
    assert [name for name, _ in h.fake.calls] == ["confirm"]


async def test_missing_address_asks_for_it_and_saving_it_resends_the_proposal(h) -> None:
    h.fake.address_missing = True
    await h.feed(callback_update(ALI, button(h.message, CONFIRM)))
    note = h.messenger.sent()[-1]
    assert note.text == UZ["proposal_address_needed"]
    assert UZ["menu_send_address"] in [b.text for row in note.keyboard.rows for b in row]
    assert h.fake.calls == []
    await h.feed(location_update(ALI))
    await h.say("Masjid yonida", ALI)
    await h.feed(contact_update(ALI, "+998 90 111 22 33", owner_id=ALI))
    assert h.messenger.sent()[-1].text == UZ["proposal_confirm_again"]
    [(kind, payload)] = h.fake.jobs.queued
    assert kind == "voice.proposal_send"
    assert payload["fresh"] is True
    assert payload["proposal_id"] == "pr-1"


async def test_changed_total_answers_and_queues_a_fresh_render(h) -> None:
    h.fake.refusal = "order.total_changed"
    await h.feed(callback_update(ALI, button(h.message, CONFIRM)))
    assert h.answers() == [UZ["proposal_total_changed"]]
    [(kind, payload)] = h.fake.jobs.queued
    assert (kind, payload["notice"]) == ("voice.proposal_send", "total_changed")


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ((1, 2), UZ["proposal_open_shop_partly"].format(added=1, skipped=2)),
        ((0, 3), UZ["proposal_open_shop_nothing_added"]),
    ],
)
async def test_edit_tap_says_what_was_skipped(h, counts, expected) -> None:
    h.fake.edit_counts = counts
    await h.feed(callback_update(ALI, button(h.message, EDIT)))
    assert h.messenger.sent()[-1].text.startswith(expected)


@pytest.mark.parametrize(
    ("reason", "key"),
    [
        ("proposal.choice_pending", "proposal_refused_choice_pending"),
        ("proposal.empty", "proposal_refused_empty"),
        ("delivery.outside_zones", "proposal_refused_outside_zones"),
        ("order.something_else", "proposal_refused"),
    ],
)
async def test_each_refusal_reason_has_its_own_text(h, reason, key) -> None:
    h.fake.refusal = reason
    await h.feed(callback_update(ALI, button(h.message, CONFIRM)))
    assert h.answers()[-1] == UZ[key]


async def test_prepayment_refusal_points_to_the_app_without_ordering(h) -> None:
    h.fake.refusal = "order.prepayment_required"
    data = button(h.message, CONFIRM)
    await h.feed(callback_update(ALI, data))
    assert h.answers()[-1] == UZ["proposal_refused_prepayment_required"]
    note = h.messenger.sent()[-1]
    assert note.text == UZ["proposal_refused_prepayment_required"]
    assert UZ["menu_orders"] in [b.text for row in note.keyboard.rows for b in row]
    assert h.fake.calls == []
