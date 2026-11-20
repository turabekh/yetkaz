from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

import pytest

from app.core.clock import FixedClock
from app.core.messaging.fakes import EditedMessage, FakeMessenger
from app.core.messaging.ports import MessageRejected, RecipientUnreachable
from app.core.settings.errors import InvalidType
from app.core.settings.registry import REGISTRY
from app.core.settings.service import coerce
from app.core.telegram.entities import LinkedUser
from app.core.telegram.fakes import InMemoryCallbackRepo, InMemoryTelegramUsers
from app.core.telegram.service import CallbackService
from app.core.voice.proposal_message import (
    CANCEL,
    CHOOSE,
    CONFIRM,
    OPERATOR,
    REMOVE,
    TEXTS,
    ProposalMessageService,
    ProposalTapRefused,
    ProposalTapService,
    TapResult,
    TapStep,
    cart_keyboard,
    render_text,
)
from app.core.voice.proposals import (
    ProposalAddressRequired,
    ProposalRefused,
    ProposalStale,
    ProposalView,
    ViewLine,
)
from tests.bot.builders import NOW

STORE = "store-1"
ALI = 4011
SAM = 4012


def sure(n: int) -> ViewLine:
    return ViewLine(
        f"l{n}", "kartoshka", "sure", f"p{n}", "Kartoshka", Decimal(2), "2 kg", "kg", 12000
    )


def choice() -> ViewLine:
    options = (
        ("p7", "Oila yog\u2018", 18000),
        ("p8", "Bonu yog\u2018", 21000),
        ("p9", "Zar yog\u2018", 19000),
        ("p10", "Extra", 1),
    )
    return ViewLine(
        "l9", "1 litr yog\u2018", "choice", None, None, Decimal(1), None, None, None, options
    )


def view(lines: tuple[ViewLine, ...], status: str = "open", locale: str = "uz") -> ProposalView:
    return ProposalView(
        "pr-1", status, locale, ALI, None, lines, 60000, 8000, 68000, False, False, True
    )  # type: ignore[arg-type]


def test_render_matches_the_artboard_wording_in_uzbek() -> None:
    text = render_text(view((sure(1), choice())))
    assert text.splitlines()[:2] == ["Buyurtmangiz", "Men shunday tushundim. To\u2018g\u2018rimi?"]
    assert "2 kg · Kartoshka — 12 000" in text
    assert "1 litr yog\u2018 — qaysi biri?" in text
    assert text.endswith("Yetkazib berish 8 000\nJami 68 000 so\u2018m")


def test_render_in_russian_uses_the_russian_catalogue() -> None:
    text = render_text(view((sure(1),), locale="ru"))
    assert text.startswith("Ваш заказ")
    assert "Итого 68 000 сум" in text


def test_address_needed_footer_replaces_delivery_fee() -> None:
    plain = replace(view((sure(1),)), delivery_fee=None, total=None, address_needed=True)
    assert TEXTS["uz"]["address_needed"] in render_text(plain)


def test_long_proposal_is_truncated_with_remaining_count() -> None:
    text = render_text(view(tuple(sure(n) for n in range(400))))
    assert len(text) <= 4096
    assert "… va yana " in text
    assert text.endswith("Jami 68 000 so\u2018m")


def test_catalogues_have_the_same_keys() -> None:
    assert set(TEXTS["uz"]) == set(TEXTS["ru"])


@dataclass
class FakeProposals:
    proposal: Any
    shown: ProposalView
    calls: list[tuple[str, tuple[Any, ...]]] = field(default_factory=list)
    address_missing: bool = False
    refusal: str | None = None
    message_ids: list[int] = field(default_factory=list)
    stale: bool = False

    @property
    def proposals(self) -> "FakeProposals":
        return self

    async def get(self, store_id: str, proposal_id: str) -> Any:
        return self.proposal

    async def render(self, proposal: Any, locale: str) -> ProposalView:
        return replace(self.shown, locale=locale)

    async def set_message(self, store_id: str, proposal_id: str, message_id: int) -> None:
        self.message_ids.append(message_id)
        self.proposal = replace(self.proposal, message_id=message_id)

    async def choose(self, *args: Any) -> None:
        self.calls.append(("choose", args))

    async def confirm(self, *args: Any) -> None:
        if self.address_missing:
            raise ProposalAddressRequired()
        if self.refusal:
            raise ProposalRefused(fields={"reason": self.refusal})
        self.calls.append(("confirm", args))

    async def cancel(self, *args: Any) -> None:
        self.calls.append(("cancel", args))

    async def check_revision(self, *args: Any) -> None:
        if self.stale:
            raise ProposalStale()

    async def bump(self, *args: Any) -> Any:
        return self.proposal

    async def remove_line(self, *args: Any) -> None:
        self.calls.append(("remove_line", args))

    async def to_operator(self, *args: Any) -> None:
        self.calls.append(("to_operator", args))


@dataclass(frozen=True)
class StubProposal:
    id: str = "pr-1"
    status: str = "open"
    chat_id: int = ALI
    customer_id: str = "user-ali"
    message_id: int | None = None
    order_id: str | None = None


def services() -> tuple[FakeProposals, CallbackService, InMemoryTelegramUsers, FakeMessenger]:
    users = InMemoryTelegramUsers()
    users.add(ALI, LinkedUser("user-ali", "uz", ("customer",)))
    users.add(SAM, LinkedUser("user-sam", "uz", ("customer",)))
    fake = FakeProposals(StubProposal(), view((sure(1), choice())))
    return (
        fake,
        CallbackService(InMemoryCallbackRepo(), FixedClock(NOW), STORE),
        users,
        FakeMessenger(),
    )


async def sent_keyboard() -> tuple[Any, Any, Any, FakeMessenger]:
    fake, callbacks, users, messenger = services()
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1")
    return fake, callbacks, users, messenger


async def test_message_has_choice_buttons_then_confirm_then_edit_and_cancel() -> None:
    fake, _, _, messenger = await sent_keyboard()
    keyboard = messenger.outbox[-1].keyboard
    labels = [[b.text for b in row] for row in keyboard.rows]
    assert labels[0] == ["Oila yog\u2018 18 000", "Bonu yog\u2018 21 000", "Zar yog\u2018 19 000"]
    assert labels[1] == ["✕ Kartoshka"]
    assert labels[2] == ["Tasdiqlash"]
    assert labels[3] == ["O\u2018zgartirish", "Bekor qilish"]
    assert labels[4] == ["Operator"]
    assert keyboard.rows[0][0].callback.startswith(f"{CHOOSE}:")
    assert fake.message_ids


async def test_second_render_edits_the_same_message() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1")
    assert isinstance(messenger.outbox[-1], EditedMessage)
    assert messenger.outbox[-1].message_id == fake.proposal.message_id


def button(messenger: FakeMessenger, prefix: str) -> str:
    keyboard = messenger.outbox[-1].keyboard
    return next(b.callback for row in keyboard.rows for b in row if b.callback.startswith(prefix))


async def test_choose_tap_calls_the_service_and_double_tap_is_already_done() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    data = button(messenger, CHOOSE)
    assert (await taps.tap(ALI, data)).step is TapStep.UPDATED
    assert fake.calls[0][0] == "choose"
    assert (await taps.tap(ALI, data)).step is TapStep.DONE
    assert len(fake.calls) == 1


async def test_another_customer_cannot_use_the_buttons() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    data = button(messenger, CONFIRM)
    assert (await taps.tap(SAM, data)).step is TapStep.REFUSED
    assert fake.calls == []
    assert (await taps.tap(ALI, data)).step is TapStep.CONFIRMED


async def test_confirm_without_address_is_refused_with_the_address_step() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    fake.address_missing = True
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    with pytest.raises(ProposalTapRefused) as refused:
        await taps.tap(ALI, button(messenger, CONFIRM))
    assert refused.value.result.step is TapStep.ADDRESS
    assert fake.calls == []


async def test_cancel_tap_cancels() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    assert (await taps.tap(ALI, button(messenger, CANCEL))).step is TapStep.CANCELLED


@dataclass
class FakeSettings:
    values: dict[str, str] = field(default_factory=dict)

    async def get(self, key: str, store_id: str) -> Any:
        return self.values.get(key)


@pytest.mark.parametrize("key", sorted(TEXTS["uz"]))
def test_every_proposal_text_is_a_validated_notifications_setting(key: str) -> None:
    for locale in ("uz", "ru"):
        definition = REGISTRY[f"notify.proposal_{key}_{locale}"]
        assert definition.group == "notifications"
        assert definition.default == TEXTS[locale][key]
        assert coerce(definition, definition.default) == definition.default


@pytest.mark.parametrize("value", ["{qty} {bogus}", "<b>{name}</b>", "{name", "  "])
def test_proposal_templates_reject_unknown_fields_and_markup(value: str) -> None:
    with pytest.raises(InvalidType):
        coerce(REGISTRY["notify.proposal_line_uz"], value)


async def test_owner_reworded_texts_are_used_in_the_message_and_buttons() -> None:
    fake, callbacks, users, messenger = services()
    settings = FakeSettings(
        {
            "notify.proposal_title_uz": "Savatingiz",
            "notify.proposal_confirm_uz": "Ha, to\u2018g\u2018ri",
        }
    )
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE, settings)  # type: ignore[arg-type]
    await sender.send("pr-1")
    assert messenger.outbox[-1].text.startswith("Savatingiz\n")
    assert messenger.outbox[-1].keyboard.rows[2][0].text == "Ha, to\u2018g\u2018ri"


async def test_confirm_button_carries_the_shown_total_and_passes_it_to_confirm() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    data = button(messenger, CONFIRM)
    assert (await callbacks.peek(data)).payload["total"] == 68000
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    await taps.tap(ALI, data)
    assert fake.calls == [("confirm", (STORE, "user-ali", "pr-1", 68000, None))]


async def test_total_changed_on_confirm_asks_to_confirm_again_with_new_totals() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    fake.refusal = "order.total_changed"
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    with pytest.raises(ProposalTapRefused) as refused:
        await taps.tap(ALI, button(messenger, CONFIRM))
    assert refused.value.result.step is TapStep.REPRICED
    assert refused.value.result.proposal_id == "pr-1"
    fake.shown = replace(fake.shown, delivery_fee=9000, total=69000)
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1", notice="total_changed")
    edited = messenger.outbox[-1]
    assert isinstance(edited, EditedMessage)
    assert "Jami 69 000 so\u2018m" in edited.text
    assert edited.text.endswith(TEXTS["uz"]["total_changed"])
    assert edited.keyboard is not None


async def test_other_placement_refusals_stay_plain_refusals() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    fake.refusal = "order.insufficient_stock"
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    with pytest.raises(ProposalTapRefused) as refused:
        await taps.tap(ALI, button(messenger, CONFIRM))
    assert refused.value.result.step is TapStep.REFUSED


def test_open_cart_button_uses_the_setting_label() -> None:
    keyboard = cart_keyboard(
        TapResult(TapStep.EDITED, "ru", cart_url="https://shop.test/cart", cart_label="Корзина")
    )
    assert keyboard is not None
    assert keyboard.rows[0][0].text == "Корзина"
    assert cart_keyboard(TapResult(TapStep.EDITED, "uz")) is None


def labels_of(messenger: FakeMessenger) -> list[str]:
    return [b.text for row in messenger.outbox[-1].keyboard.rows for b in row]


async def test_no_confirm_button_when_the_total_is_not_known() -> None:
    fake, callbacks, users, messenger = services()
    fake.shown = replace(fake.shown, delivery_fee=None, total=None, address_needed=True)
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1")
    assert "Tasdiqlash" not in labels_of(messenger)
    assert "Manzil yuborish" in labels_of(messenger)


async def test_no_confirm_button_when_the_proposal_cannot_be_confirmed() -> None:
    fake, callbacks, users, messenger = services()
    fake.shown = replace(fake.shown, can_confirm=False, below_minimum=True, min_total=100000)
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1")
    assert "Tasdiqlash" not in labels_of(messenger)
    assert "Eng kam buyurtma 100 000 so\u2018m" in messenger.outbox[-1].text


async def test_fresh_resend_strips_the_old_buttons_and_stale_taps_are_refused() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    old_confirm = button(messenger, CONFIRM)
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1", fresh=True)
    stripped = messenger.outbox[-2]
    assert isinstance(stripped, EditedMessage)
    assert stripped.keyboard is None
    fake.stale = True
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    assert (await taps.tap(ALI, old_confirm)).step is TapStep.STALE
    assert fake.calls == []


async def test_remove_and_operator_buttons_call_the_service() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    assert (await taps.tap(ALI, button(messenger, REMOVE))).step is TapStep.UPDATED
    assert (await taps.tap(ALI, button(messenger, OPERATOR))).step is TapStep.OPERATOR
    assert [c[0] for c in fake.calls] == ["remove_line", "to_operator"]


async def test_out_of_stock_refusal_carries_a_message_notice() -> None:
    fake, callbacks, users, messenger = await sent_keyboard()
    fake.refusal = "order.insufficient_stock"
    taps = ProposalTapService(fake, callbacks, users, STORE)  # type: ignore[arg-type]
    with pytest.raises(ProposalTapRefused) as refused:
        await taps.tap(ALI, button(messenger, CONFIRM))
    assert refused.value.result.step is TapStep.REFUSED
    assert refused.value.result.notice == "out_of_stock"


def test_unavailable_and_unknown_lines_render_their_reasons() -> None:
    gone = ViewLine("l5", "sut", "unavailable", "p5", "Sut", Decimal(1), None, None, None)
    lost = ViewLine("l6", "qandaydir", "unknown", None, None, None, None, None, None)
    text = render_text(view((sure(1), gone, lost)))
    assert "Sut — hozir sotuvda yo\u2018q" in text
    assert "qandaydir — aniqlanmadi — buyurtma izohiga qo\u2018shiladi" in text


@pytest.mark.parametrize(
    ("key", "value"),
    [("title", "{name}"), ("line", "{qty} {phrase}"), ("choice", "{total}"), ("more", "{fee}")],
)
def test_a_field_not_offered_by_that_template_is_rejected(key: str, value: str) -> None:
    with pytest.raises(InvalidType):
        coerce(REGISTRY[f"notify.proposal_{key}_uz"], value)


def test_doubled_braces_render_as_one_brace_in_unformatted_keys() -> None:
    texts = {**TEXTS["uz"], "title": "Buyurtma {{1}}"}
    assert render_text(view((sure(1),)), texts).splitlines()[0] == "Buyurtma {1}"


class RejectingMessenger(FakeMessenger):
    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.edit_error = error

    async def edit(self, *args: Any, **kwargs: Any) -> None:
        raise self.edit_error


async def test_rejected_edit_sends_a_fresh_message_and_bumps_the_revision() -> None:
    fake, callbacks, users, _ = services()
    fake.proposal = replace(fake.proposal, message_id=7)
    bumps: list[Any] = []

    async def bump(*args: Any) -> Any:
        bumps.append(args)
        return fake.proposal

    fake.bump = bump  # type: ignore[method-assign]
    messenger = RejectingMessenger(MessageRejected("message to edit not found"))
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1")
    assert len(bumps) == 1
    assert len(messenger.sent()) == 1
    assert len(fake.message_ids) == 1


async def test_unreachable_chat_stops_without_raising() -> None:
    fake, callbacks, users, _ = services()
    fake.proposal = replace(fake.proposal, message_id=7)
    messenger = RejectingMessenger(RecipientUnreachable("blocked"))
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1")
    assert messenger.sent() == []
    assert fake.message_ids == []


async def test_lines_hidden_by_truncation_get_no_choice_or_remove_buttons() -> None:
    fake, callbacks, users, messenger = services()
    fake.shown = view((*(sure(n) for n in range(400)), choice()))
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1")
    sent = messenger.outbox[-1]
    callbacks_sent = [b.callback for row in sent.keyboard.rows for b in row]
    assert "… va yana " in sent.text
    assert not any(c.startswith(f"{CHOOSE}:") for c in callbacks_sent)
    assert sum(c.startswith(f"{REMOVE}:") for c in callbacks_sent) == 10


async def test_visible_choice_line_still_gets_its_buttons_when_others_are_hidden() -> None:
    fake, callbacks, users, messenger = services()
    fake.shown = view((choice(), *(sure(n) for n in range(400))))
    sender = ProposalMessageService(fake, callbacks, users, messenger, STORE)  # type: ignore[arg-type]
    await sender.send("pr-1")
    keyboard = messenger.outbox[-1].keyboard
    assert sum(b.callback.startswith(f"{CHOOSE}:") for b in keyboard.rows[0]) == 3
