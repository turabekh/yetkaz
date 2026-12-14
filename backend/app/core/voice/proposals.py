from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, Protocol

from app.core.audit.service import AuditService
from app.core.catalog.aliases import AliasLearning
from app.core.catalog.ports import ProductPhotoRepo, ProductRepo
from app.core.catalog.search import normalise_search_text
from app.core.clock import Clock
from app.core.errors import Conflict, DomainError, NotFound, ValidationFailed
from app.core.ids import new_id
from app.core.jobs.registry import (
    VOICE_OPERATOR_ALERT,
    VOICE_PROPOSAL_EXPIRE,
    VOICE_PROPOSAL_SEND,
)
from app.core.jobs.service import JobsService
from app.core.orders.cart import CartOwner, line_cap, line_total, step_floor
from app.core.orders.placement import (
    OrderPayment,
    OrderPlacementService,
    PlaceRequest,
    SubstitutionPolicy,
)
from app.core.settings.service import SettingsService
from app.core.voice.entities import VoiceRequest, VoiceStatus
from app.core.voice.ports import VoiceRequestRepo

ProposalStatus = Literal["open", "confirmed", "edited", "cancelled", "expired"]
OPEN: ProposalStatus = "open"
TTL_KEY = "voice.proposal_ttl_minutes"
MERGE_KEY = "voice.merge_minutes"
LEARN_CHOICE_KEY = "voice.learn_from_customer_choice"
CHOICE_FIXES = "choice_fixes"
MAX_CHOICE_FIXES = 50
CUSTOMER_ASKED = "customer_asked"
WEBAPP_KEY = "telegram.webapp_url"
QTY = Decimal("0.001")


class ProposalNotFound(NotFound):
    code = "proposal.not_found"
    default_message = "Proposal not found."


class ProposalClosed(Conflict):
    code = "proposal.closed"
    default_message = "This proposal is no longer open."


class ProposalBadChoice(ValidationFailed):
    code = "proposal.bad_choice"
    default_message = "That product is not one of the offered choices."


class ProposalChoicePending(Conflict):
    code = "proposal.choice_pending"
    default_message = "Choose a product for every line first."


class ProposalEmpty(Conflict):
    code = "proposal.empty"
    default_message = "The proposal has no products."


class ProposalAddressRequired(Conflict):
    code = "proposal.address_required"
    default_message = "A delivery address is needed before confirming."


class ProposalRefused(Conflict):
    code = "proposal.refused"
    default_message = "The order could not be placed."


class ProposalTotalUnseen(Conflict):
    code = "proposal.total_unseen"
    default_message = "The total was not shown yet."


class ProposalStale(Conflict):
    code = "proposal.stale"
    default_message = "This message is out of date."


@dataclass(frozen=True)
class ProposalCandidate:
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    price: int
    step: Decimal


@dataclass(frozen=True)
class ProposalLine:
    line_id: str
    phrase: str
    status: str
    product_id: str | None
    qty: Decimal | None
    candidates: tuple[ProposalCandidate, ...] = ()


@dataclass(frozen=True)
class Proposal:
    id: str
    store_id: str
    voice_request_id: str
    customer_id: str
    status: ProposalStatus
    lines: tuple[ProposalLine, ...]
    chat_id: int | None
    expires_at: datetime
    created_at: datetime
    updated_at: datetime
    message_id: int | None = None
    order_id: str | None = None
    client_id: str | None = None
    merged_request_ids: tuple[str, ...] = ()
    channel: str = "telegram"

    @property
    def revision(self) -> str:
        return str(round(self.updated_at.timestamp() * 1_000_000))


@dataclass(frozen=True)
class ViewLine:
    line_id: str
    phrase: str
    status: str
    product_id: str | None
    name: str | None
    qty: Decimal | None
    qty_text: str | None
    unit: str | None
    line_total: int | None
    choices: tuple[tuple[str, str, int], ...] = ()


@dataclass(frozen=True)
class ProposalView:
    proposal_id: str
    status: ProposalStatus
    locale: str
    chat_id: int | None
    message_id: int | None
    lines: tuple[ViewLine, ...]
    subtotal: int
    delivery_fee: int | None
    total: int | None
    address_needed: bool
    outside_zones: bool
    can_confirm: bool
    order_id: str | None = None
    unresolved: int = 0
    unknown: int = 0
    min_total: int = 0
    below_minimum: bool = False
    revision: str = ""
    photos: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class EditResult:
    cart_url: str | None
    added: int
    skipped: int


@dataclass(frozen=True)
class ConfirmResult:
    proposal: Proposal
    order_id: str
    order_number: int
    total: int
    created: bool


class ProposalRepo(Protocol):
    async def add(self, proposal: Proposal) -> None: ...

    async def get(self, store_id: str, proposal_id: str, lock: bool = False) -> Proposal | None: ...

    async def open_for(
        self, store_id: str, customer_id: str, lock: bool = False, channel: str = "telegram"
    ) -> Proposal | None: ...

    async def save(self, proposal: Proposal) -> None: ...


def qty_text(qty: Decimal, unit_word: str) -> str:
    value = qty.quantize(QTY).normalize()
    return f"{value:f} {unit_word}"


def candidate_from_json(data: dict[str, Any]) -> ProposalCandidate:
    return ProposalCandidate(
        str(data["product_id"]),
        str(data.get("name_uz") or ""),
        str(data.get("name_ru") or ""),
        str(data.get("unit") or "piece"),
        int(data.get("price") or 0),
        Decimal(str(data.get("step") or "1")),
    )


def line_from_match(data: dict[str, Any]) -> ProposalLine:
    item = data.get("item") or {}
    status = str(data.get("status") or "unknown")
    candidates = tuple(candidate_from_json(c) for c in (data.get("candidates") or [])[:3])
    qty = data.get("qty")
    chosen = data.get("chosen") if status == "sure" else None
    return ProposalLine(
        new_id(),
        str(item.get("phrase") or ""),
        status if status in ("sure", "choice") else "unknown",
        chosen,
        None if qty is None else Decimal(str(qty)),
        () if status == "sure" else candidates,
    )


def lines_from_request(request: VoiceRequest) -> list[ProposalLine]:
    return [line_from_match(data) for data in (request.parsed or {}).get("lines") or []]


def line_qty(line: ProposalLine, step: Decimal) -> Decimal:
    wanted = step_floor(line.qty or step, step)
    return max(wanted, step)


def merge_lines(
    current: tuple[ProposalLine, ...], added: list[ProposalLine], steps: dict[str, Decimal]
) -> tuple[ProposalLine, ...]:
    merged = list(current)
    for line in added:
        index = next(
            (
                i
                for i, old in enumerate(merged)
                if line.product_id and old.product_id == line.product_id
            ),
            None,
        )
        if index is None:
            merged.append(line)
            continue
        old = merged[index]
        step = steps.get(line.product_id or "", Decimal(1))
        merged[index] = replace(old, qty=line_qty(old, step) + line_qty(line, step))
    return tuple(merged)


def within_merge_window(proposal: Proposal, now: datetime, minutes: int) -> bool:
    return minutes > 0 and now - proposal.updated_at <= timedelta(minutes=minutes)


def phrase_key(text: str) -> str:
    return normalise_search_text(text)


def removes(line: ProposalLine, product_ids: set[str], phrases: set[str]) -> bool:
    if line.product_id and line.product_id in product_ids:
        return True
    if any(c.product_id in product_ids for c in line.candidates) and line.product_id is None:
        return True
    return phrase_key(line.phrase) in phrases


UNKNOWN_NOTE = "Ovozdan aniqlanmadi: "


def unknown_note(view: "ProposalView") -> str | None:
    phrases = [x.phrase for x in view.lines if x.status == "unknown" and x.phrase]
    return UNKNOWN_NOTE + ", ".join(phrases) if phrases else None


@dataclass
class ProposalService:
    proposals: ProposalRepo
    requests: VoiceRequestRepo
    products: ProductRepo
    placement: OrderPlacementService
    settings: SettingsService
    jobs: JobsService
    audit: AuditService
    clock: Clock
    learning: AliasLearning | None = None
    photos: ProductPhotoRepo | None = None

    async def open_for(
        self, store_id: str, customer_id: str, channel: str = "telegram"
    ) -> Proposal | None:
        return await self.current(store_id, customer_id, lock=False, channel=channel)

    async def current(
        self, store_id: str, customer_id: str, lock: bool, channel: str = "telegram"
    ) -> Proposal | None:
        proposal = await self.proposals.open_for(store_id, customer_id, lock=lock, channel=channel)
        if proposal is None or proposal.expires_at > self.clock.now():
            return proposal
        if lock:
            await self.close(proposal, "expired", VoiceStatus.DISCARDED, None)
        return None

    async def mergeable(self, proposal: Proposal | None) -> bool:
        if proposal is None:
            return False
        minutes = int(await self.settings.get(MERGE_KEY, proposal.store_id))
        return within_merge_window(proposal, self.clock.now(), minutes)

    async def mergeable_for(
        self, store_id: str, customer_id: str, channel: str = "telegram"
    ) -> Proposal | None:
        proposal = await self.current(store_id, customer_id, lock=False, channel=channel)
        return proposal if await self.mergeable(proposal) else None

    async def unit_word(self, store_id: str, unit: str, locale: str) -> str:
        value = await self.settings.get(f"notify.unit_{unit}_{locale}", store_id)
        return str(value) if value else unit

    def request_ids(self, proposal: Proposal) -> list[str]:
        return [proposal.voice_request_id, *proposal.merged_request_ids]

    async def move_requests(
        self, proposal: Proposal, status: VoiceStatus, error: str | None = None
    ) -> None:
        now = self.clock.now()
        for request_id in self.request_ids(proposal):
            await self.requests.set_status(proposal.store_id, request_id, status, error, now)

    async def steps(self, store_id: str, lines: list[ProposalLine]) -> dict[str, Decimal]:
        steps: dict[str, Decimal] = {}
        for line in lines:
            if line.product_id and line.product_id not in steps:
                product = await self.products.get(store_id, line.product_id)
                steps[line.product_id] = product.step if product else Decimal(1)
        return steps

    async def normalised(self, store_id: str, lines: list[ProposalLine]) -> list[ProposalLine]:
        steps = await self.steps(store_id, lines)
        return [
            replace(line, qty=line_qty(line, steps[line.product_id]))
            if line.product_id in steps
            else line
            for line in lines
        ]

    async def create_from_match(self, request: VoiceRequest) -> Proposal:
        store_id = request.store_id
        now = self.clock.now()
        parsed = request.parsed or {}
        intent = parsed.get("intent")
        existing = await self.current(store_id, request.user_id, lock=True, channel=request.channel)
        matched = await self.normalised(store_id, lines_from_request(request))
        if existing is not None and not await self.mergeable(existing):
            await self.close(existing, "expired", VoiceStatus.DISCARDED, None)
            existing = None
        if existing is not None:
            return await self.merge(existing, request, matched, intent == "remove")
        ttl = int(await self.settings.get(TTL_KEY, store_id))
        proposal = Proposal(
            id=new_id(),
            store_id=store_id,
            voice_request_id=request.id,
            customer_id=request.user_id,
            status=OPEN,
            lines=tuple(matched),
            chat_id=request.telegram_chat_id,
            expires_at=now + timedelta(minutes=ttl),
            created_at=now,
            updated_at=now,
            client_id=new_id(),
            channel=request.channel,
        )
        try:
            await self.proposals.add(proposal)
        except ProposalClosed:
            winner = await self.current(
                store_id, request.user_id, lock=True, channel=request.channel
            )
            if winner is None or not await self.mergeable(winner):
                raise
            return await self.merge(winner, request, matched, intent == "remove")
        await self.requests.set_status(store_id, request.id, VoiceStatus.PROPOSED, None, now)
        await self.jobs.enqueue(
            VOICE_PROPOSAL_EXPIRE,
            {"proposal_id": proposal.id},
            store_id,
            run_at=proposal.expires_at,
            dedupe_key=f"voice.proposal_expire:{proposal.id}",
        )
        await self.send(proposal)
        await self.audit.record(
            "voice.proposal_created",
            "voice_proposal",
            proposal.id,
            after={"request_id": request.id, "lines": len(proposal.lines)},
            store_id=store_id,
            actor_id=None,
        )
        return proposal

    async def merge(
        self,
        proposal: Proposal,
        request: VoiceRequest,
        matched: list[ProposalLine],
        remove_intent: bool,
    ) -> Proposal:
        store_id = proposal.store_id
        parsed = request.parsed or {}
        removed_phrases = {
            phrase_key(str(item.get("phrase") or "")) for item in parsed.get("removed") or []
        }
        removed_ids: set[str] = set()
        added: list[ProposalLine] = []
        for line in matched:
            if remove_intent:
                removed_phrases.add(phrase_key(line.phrase))
                if line.product_id:
                    removed_ids.add(line.product_id)
                removed_ids.update(c.product_id for c in line.candidates)
            else:
                added.append(line)
        kept = [line for line in proposal.lines if not removes(line, removed_ids, removed_phrases)]
        steps = await self.steps(store_id, kept + added)
        lines = merge_lines(tuple(kept), added, steps)
        merged_ids = (*proposal.merged_request_ids, request.id)
        updated = await self.update_lines(replace(proposal, merged_request_ids=merged_ids), lines)
        now = self.clock.now()
        await self.requests.set_status(store_id, request.id, VoiceStatus.PROPOSED, None, now)
        await self.audit.record(
            "voice.proposal_merged",
            "voice_proposal",
            proposal.id,
            before={"lines": len(proposal.lines)},
            after={"request_id": request.id, "lines": len(updated.lines)},
            store_id=store_id,
            actor_id=None,
        )
        return updated

    def touched(self, proposal: Proposal) -> datetime:
        return max(self.clock.now(), proposal.updated_at + timedelta(microseconds=1))

    async def update_lines(self, proposal: Proposal, lines: tuple[ProposalLine, ...]) -> Proposal:
        updated = replace(proposal, lines=lines, updated_at=self.touched(proposal))
        await self.proposals.save(updated)
        await self.send(updated)
        return updated

    async def send(self, proposal: Proposal) -> None:
        if proposal.chat_id is None:
            return
        await self.jobs.enqueue(
            VOICE_PROPOSAL_SEND,
            {"proposal_id": proposal.id, "version": proposal.updated_at.isoformat()},
            proposal.store_id,
        )

    async def owned(
        self, store_id: str, customer_id: str, proposal_id: str, lock: bool = True
    ) -> Proposal:
        proposal = await self.proposals.get(store_id, proposal_id, lock=lock)
        if proposal is None or proposal.customer_id != customer_id:
            raise ProposalNotFound()
        return proposal

    async def owned_open(self, store_id: str, customer_id: str, proposal_id: str) -> Proposal:
        proposal = await self.owned(store_id, customer_id, proposal_id)
        if proposal.status != OPEN or proposal.expires_at <= self.clock.now():
            raise ProposalClosed(fields={"status": proposal.status})
        return proposal

    async def view(self, store_id: str, proposal_id: str, locale: str = "uz") -> ProposalView:
        proposal = await self.proposals.get(store_id, proposal_id)
        if proposal is None:
            raise ProposalNotFound()
        return await self.render(proposal, locale)

    async def render(self, proposal: Proposal, locale: str = "uz") -> ProposalView:
        store_id = proposal.store_id
        ru = locale == "ru"
        max_qty, max_lines = await self.placement.cart.limits(store_id)
        rows: list[ViewLine] = []
        subtotal = 0
        resolved = 0
        unresolved = 0
        unknown = 0
        for line in proposal.lines:
            product = (
                await self.products.get(store_id, line.product_id) if line.product_id else None
            )
            if line.product_id and (product is None or not product.active or resolved >= max_lines):
                name = (product.name_ru if ru else product.name_uz) if product else line.phrase
                rows.append(
                    ViewLine(
                        line.line_id,
                        line.phrase,
                        "unavailable",
                        line.product_id,
                        name,
                        line.qty,
                        None,
                        None,
                        None,
                    )
                )
                continue
            if product is not None:
                qty = min(line.qty or product.step, line_cap(product.step, max_qty))
                unit = product.unit.value
                total = line_total(product.price, qty)
                subtotal += total
                resolved += 1
                rows.append(
                    ViewLine(
                        line.line_id,
                        line.phrase,
                        "sure",
                        product.id,
                        product.name_ru if ru else product.name_uz,
                        qty,
                        qty_text(qty, await self.unit_word(store_id, unit, locale)),
                        unit,
                        total,
                    )
                )
                continue
            if line.status == "choice" and line.candidates:
                unresolved += 1
                choices = tuple(
                    (c.product_id, c.name_ru if ru else c.name_uz, c.price) for c in line.candidates
                )
                rows.append(
                    ViewLine(
                        line.line_id,
                        line.phrase,
                        "choice",
                        None,
                        None,
                        line.qty,
                        None,
                        None,
                        None,
                        choices,
                    )
                )
                continue
            unknown += 1
            rows.append(
                ViewLine(
                    line.line_id, line.phrase, "unknown", None, None, line.qty, None, None, None
                )
            )
        fee, outside, address_needed = await self.delivery(proposal.customer_id, subtotal)
        min_total = int(await self.settings.get("order.min_total", store_id) or 0)
        below = min_total > 0 and subtotal < min_total
        total = None if fee is None else subtotal + fee
        return ProposalView(
            proposal_id=proposal.id,
            status=proposal.status,
            locale=locale,
            chat_id=proposal.chat_id,
            message_id=proposal.message_id,
            lines=tuple(rows),
            subtotal=subtotal,
            delivery_fee=fee,
            total=total,
            address_needed=address_needed,
            outside_zones=outside,
            can_confirm=proposal.status == OPEN
            and unresolved == 0
            and resolved > 0
            and not outside
            and not below,
            order_id=proposal.order_id,
            unresolved=unresolved,
            unknown=unknown,
            min_total=min_total,
            below_minimum=below,
            revision=proposal.revision,
            photos=await self.photo_ids(store_id, rows),
        )

    async def photo_ids(self, store_id: str, rows: list[ViewLine]) -> dict[str, str]:
        if self.photos is None:
            return {}
        wanted = {row.product_id for row in rows if row.product_id}
        wanted.update(choice[0] for row in rows for choice in row.choices)
        if not wanted:
            return {}
        found = await self.photos.primaries(store_id, sorted(wanted))
        return {product_id: photo.id for product_id, photo in found.items()}

    async def delivery(self, customer_id: str, subtotal: int) -> tuple[int | None, bool, bool]:
        options = await self.placement.options(CartOwner(user_id=customer_id))
        address = options.default_address
        if address is None:
            return None, False, True
        try:
            quote = await self.placement.quote(address.store_id, address, subtotal)
        except DomainError:
            return None, True, False
        return quote.fee, False, False

    async def choose(
        self, store_id: str, customer_id: str, proposal_id: str, line_id: str, product_id: str
    ) -> Proposal:
        proposal = await self.owned_open(store_id, customer_id, proposal_id)
        line = next((x for x in proposal.lines if x.line_id == line_id), None)
        if line is None or line.status != "choice":
            raise ProposalBadChoice(fields={"line_id": "unknown"})
        candidate = next((c for c in line.candidates if c.product_id == product_id), None)
        if candidate is None:
            raise ProposalBadChoice(fields={"product_id": "not_offered"})
        product = await self.products.get(store_id, product_id)
        step = product.step if product else candidate.step
        chosen = replace(
            line, status="sure", product_id=product_id, qty=line_qty(line, step), candidates=()
        )
        swapped = [chosen if x.line_id == line_id else x for x in proposal.lines]
        steps = await self.steps(store_id, swapped)
        lines = merge_lines((), swapped, steps)
        await self.audit.record(
            "voice.proposal_choice",
            "voice_proposal",
            proposal.id,
            after={"line_id": line_id, "product_id": product_id},
            store_id=store_id,
            actor_id=customer_id,
        )
        await self.remember_choice(store_id, proposal.voice_request_id, line.phrase, product_id)
        return await self.update_lines(proposal, lines)

    async def remember_choice(
        self, store_id: str, request_id: str, phrase: str, product_id: str
    ) -> None:
        request = await self.requests.get(store_id, request_id)
        if request is None:
            return
        parsed = dict(request.parsed or {})
        choices = [
            c
            for c in parsed.get(CHOICE_FIXES) or []
            if isinstance(c, dict) and c.get("phrase") != phrase
        ]
        choices.append({"phrase": phrase, "product_id": product_id})
        parsed[CHOICE_FIXES] = choices[-MAX_CHOICE_FIXES:]
        await self.requests.set_parsed(store_id, request_id, parsed, self.clock.now())

    async def learn_choices(self, proposal: Proposal, product_ids: set[str]) -> None:
        store_id = proposal.store_id
        if self.learning is None or not await self.settings.get(LEARN_CHOICE_KEY, store_id):
            return
        for request_id in self.request_ids(proposal):
            request = await self.requests.get(store_id, request_id)
            choices = (request.parsed or {}).get(CHOICE_FIXES) if request else None
            fixes = [
                c
                for c in choices or []
                if isinstance(c, dict) and c.get("product_id") in product_ids
            ]
            await self.learning.learn_safely(
                store_id, fixes, proposal.customer_id, request_id, decrement=False
            )

    async def remove_line(
        self, store_id: str, customer_id: str, proposal_id: str, line_id: str
    ) -> Proposal:
        proposal = await self.owned_open(store_id, customer_id, proposal_id)
        lines = tuple(x for x in proposal.lines if x.line_id != line_id)
        if len(lines) == len(proposal.lines):
            raise ProposalBadChoice(fields={"line_id": "unknown"})
        return await self.update_lines(proposal, lines)

    async def confirm(
        self,
        store_id: str,
        customer_id: str,
        proposal_id: str,
        expected_total: int | None = None,
        revision: str | None = None,
    ) -> ConfirmResult:
        proposal = await self.owned(store_id, customer_id, proposal_id)
        owner = CartOwner(user_id=customer_id)
        if proposal.status == "confirmed" and proposal.order_id is not None:
            order = await self.placement.get(owner, proposal.order_id)
            return ConfirmResult(proposal, order.id, order.number, order.total, False)
        if proposal.status != OPEN or proposal.expires_at <= self.clock.now():
            raise ProposalClosed(fields={"status": proposal.status})
        if revision is not None and revision != proposal.revision:
            raise ProposalStale()
        view = await self.render(proposal)
        if view.unresolved:
            raise ProposalChoicePending()
        resolved = [x for x in view.lines if x.status == "sure" and x.product_id]
        if not resolved:
            raise ProposalEmpty()
        options = await self.placement.options(owner)
        if options.default_address is None:
            raise ProposalAddressRequired()
        if expected_total is None:
            raise ProposalTotalUnseen()
        cart = self.placement.cart
        cart_id = await cart.find_cart(store_id, owner)
        kept: list[tuple[str, Decimal]] = []
        if cart_id is not None:
            await cart.carts.lock(store_id, cart_id)
            kept = [(p.id, q) for p, q in await cart.carts.lines(store_id, cart_id)]
            await cart.carts.clear(cart_id, self.clock.now())
        products = {
            x.product_id: await self.products.get(store_id, x.product_id or "") for x in resolved
        }
        await cart.add_requested(
            store_id,
            owner,
            [(x.product_id or "", products[x.product_id], x.qty or Decimal(1)) for x in resolved],
            check_available=False,
        )
        try:
            order, created = await self.placement.place(
                owner,
                PlaceRequest(
                    client_id=proposal.client_id or proposal.id,
                    address_id=options.default_address.id,
                    substitution_policy=SubstitutionPolicy.CALL_ME,
                    payment_method=OrderPayment.CASH,
                    source="voice",
                    expected_total=expected_total,
                    note=unknown_note(view),
                ),
            )
        except DomainError as error:
            await self.restore_cart(store_id, owner, kept)
            raise ProposalRefused(fields={"reason": error.code, **(error.fields or {})}) from error
        await self.restore_cart(store_id, owner, kept)
        now = self.clock.now()
        confirmed = replace(proposal, status="confirmed", order_id=order.id, updated_at=now)
        await self.proposals.save(confirmed)
        await self.move_requests(proposal, VoiceStatus.CONFIRMED)
        await self.learn_choices(confirmed, {x.product_id for x in resolved if x.product_id})
        await self.audit.record(
            "voice.proposal_confirmed",
            "voice_proposal",
            proposal.id,
            before={"status": proposal.status},
            after={"status": "confirmed", "order_id": order.id, "total": order.total},
            store_id=store_id,
            actor_id=customer_id,
        )
        await self.send(confirmed)
        return ConfirmResult(confirmed, order.id, order.number, order.total, created)

    async def restore_cart(
        self, store_id: str, owner: CartOwner, kept: list[tuple[str, Decimal]]
    ) -> None:
        cart = self.placement.cart
        cart_id = await cart.find_cart(store_id, owner)
        if cart_id is None:
            return
        now = self.clock.now()
        await cart.carts.clear(cart_id, now)
        for product_id, qty in kept:
            await cart.carts.upsert(store_id, cart_id, product_id, qty, now)

    async def edit(self, store_id: str, customer_id: str, proposal_id: str) -> EditResult:
        proposal = await self.owned_open(store_id, customer_id, proposal_id)
        owner = CartOwner(user_id=customer_id)
        resolved = [x for x in proposal.lines if x.product_id]
        rows = [
            (
                x.product_id or "",
                await self.products.get(store_id, x.product_id or ""),
                x.qty or Decimal(1),
            )
            for x in resolved
        ]
        added = skipped = 0
        if rows:
            outcome = await self.placement.cart.add_requested(store_id, owner, rows)
            added, skipped = len(outcome.added), len(outcome.skipped)
        await self.close(proposal, "edited", VoiceStatus.CONFIRMED, customer_id)
        base = str(await self.settings.get(WEBAPP_KEY, store_id) or "").strip().rstrip("/")
        return EditResult(f"{base}/cart" if base else None, added, skipped)

    async def cancel(self, store_id: str, customer_id: str, proposal_id: str) -> Proposal:
        proposal = await self.owned_open(store_id, customer_id, proposal_id)
        return await self.close(proposal, "cancelled", VoiceStatus.DISCARDED, customer_id)

    async def expire(self, store_id: str, proposal_id: str) -> Proposal | None:
        proposal = await self.proposals.get(store_id, proposal_id, lock=True)
        if proposal is None or proposal.status != OPEN:
            return None
        if proposal.expires_at > self.clock.now():
            await self.jobs.enqueue(
                VOICE_PROPOSAL_EXPIRE,
                {"proposal_id": proposal.id},
                store_id,
                run_at=proposal.expires_at,
                dedupe_key=f"voice.proposal_expire:{proposal.id}",
            )
            return None
        return await self.close(proposal, "expired", VoiceStatus.DISCARDED, None)

    async def close(
        self,
        proposal: Proposal,
        status: ProposalStatus,
        request_status: VoiceStatus,
        actor_id: str | None,
    ) -> Proposal:
        now = self.clock.now()
        closed = replace(proposal, status=status, updated_at=now)
        await self.proposals.save(closed)
        await self.move_requests(proposal, request_status)
        await self.audit.record(
            f"voice.proposal_{status}",
            "voice_proposal",
            proposal.id,
            before={"status": proposal.status},
            after={"status": status},
            store_id=proposal.store_id,
            actor_id=actor_id,
        )
        await self.send(closed)
        return closed

    async def bump(self, store_id: str, proposal_id: str) -> Proposal | None:
        proposal = await self.proposals.get(store_id, proposal_id, lock=True)
        if proposal is None or proposal.status != OPEN:
            return None
        bumped = replace(proposal, updated_at=self.touched(proposal))
        await self.proposals.save(bumped)
        return bumped

    async def check_revision(
        self, store_id: str, customer_id: str, proposal_id: str, revision: str | None
    ) -> None:
        proposal = await self.owned(store_id, customer_id, proposal_id, lock=False)
        if revision is not None and proposal.status == OPEN and revision != proposal.revision:
            raise ProposalStale()

    async def to_operator(self, store_id: str, customer_id: str, proposal_id: str) -> Proposal:
        proposal = await self.owned_open(store_id, customer_id, proposal_id)
        closed = await self.close(proposal, "cancelled", VoiceStatus.NEEDS_OPERATOR, customer_id)
        await self.move_requests(proposal, VoiceStatus.NEEDS_OPERATOR, CUSTOMER_ASKED)
        for request_id in self.request_ids(proposal):
            await self.jobs.enqueue(
                VOICE_OPERATOR_ALERT,
                {"request_id": request_id},
                store_id,
                dedupe_key=f"{VOICE_OPERATOR_ALERT}:{request_id}",
            )
        return closed

    async def set_message(self, store_id: str, proposal_id: str, message_id: int) -> None:
        proposal = await self.proposals.get(store_id, proposal_id, lock=True)
        if proposal is not None and proposal.message_id != message_id:
            await self.proposals.save(replace(proposal, message_id=message_id))
