import hashlib
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, Protocol

from app.core.audit.service import AuditService
from app.core.catalog.aliases import AliasLearning, fix_key
from app.core.catalog.ports import ProductRepo
from app.core.clock import Clock
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.ids import new_id
from app.core.jobs.registry import (
    VOICE_OPERATOR_ALERT,
    VOICE_OPERATOR_DISMISSED,
    VOICE_OPERATOR_REPLY,
)
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.orders.cart import line_cap
from app.core.settings.service import SettingsService
from app.core.storage.ports import FileStorage
from app.core.voice.entities import VoiceRequest, VoiceStatus
from app.core.voice.ports import VoiceRequestRepo
from app.core.voice.proposals import Proposal, ProposalEmpty, ProposalService

DismissReason = Literal["spam", "duplicate", "unclear", "called_customer"]
NOTIFIED_DISMISS_REASONS = frozenset({"duplicate", "unclear"})
DISMISS_PREFIX = "dismissed:"
ANSWERED_REASON = "answered"
CHAT_REASON = "chat_message"
REPLY_MAX_CHARS = 1000
CLAIM_KEY = "voice.operator_claim_minutes"
LEARNED_KEYS = "learned_fix_keys"
SOUND_KEY = "voice.operator_sound"
ATTENTION_KEY = "voice.operator_attention_minutes"
ALERT_KEY = "voice.operator_alert_enabled"


class VoiceClaimed(Conflict):
    code = "voice.claimed"
    default_message = "Another operator is working on this request."


class VoiceNotWaiting(Conflict):
    code = "voice.not_waiting"
    default_message = "This request no longer waits for an operator."


class VoiceAudioMissing(NotFound):
    code = "voice.audio_missing"
    default_message = "The voice recording is not available."


class VoiceLinesInvalid(ValidationFailed):
    code = "voice.lines_invalid"
    default_message = "Some lines are not valid."


class VoiceReplyNotChat(Conflict):
    code = "voice.reply_not_chat"
    default_message = "Only a chat message can be answered with a reply."


class VoiceReplyInvalid(ValidationFailed):
    code = "voice.reply_invalid"
    default_message = "The reply must be 1 to 1000 characters."


class OperatorRequestNotFound(NotFound):
    code = "voice.not_found"
    default_message = "Voice request not found."


@dataclass(frozen=True)
class QueueRow:
    request: VoiceRequest
    customer_name: str | None
    customer_phone: str | None
    customer_telegram_id: int | None
    previous_orders: int
    claimed_at: datetime | None
    operator_name: str | None


@dataclass(frozen=True)
class OperatorContact:
    telegram_id: int
    locale: str


@dataclass(frozen=True)
class OperatorLine:
    phrase: str | None
    product_id: str
    qty: Decimal


@dataclass(frozen=True)
class ConsoleConfig:
    sound: bool
    attention_minutes: int
    claim_minutes: int


@dataclass(frozen=True)
class SendResult:
    proposal: Proposal | None
    already_sent: bool


class OperatorRepo(Protocol):
    async def lock(self, store_id: str, request_id: str) -> None: ...

    async def queue(self, store_id: str) -> list[QueueRow]: ...

    async def version(self, store_id: str) -> tuple[str, int]: ...

    async def customer_locale(self, store_id: str, user_id: str) -> str | None: ...

    async def row(self, store_id: str, request_id: str) -> QueueRow | None: ...

    async def set_claim(
        self, store_id: str, request_id: str, operator_id: str | None, at: datetime | None
    ) -> None: ...

    async def set_parsed(
        self, store_id: str, request_id: str, parsed: dict[str, Any], now: datetime | None
    ) -> None: ...

    async def operators(self, store_id: str) -> list[OperatorContact]: ...


def unknown_count(request: VoiceRequest) -> int:
    lines = (request.parsed or {}).get("lines") or []
    return sum(1 for line in lines if line.get("status") != "sure")


def queue_version(count: int, latest: datetime | None, operators: str) -> str:
    stamp = latest.isoformat() if latest else ""
    return hashlib.sha256(f"{count}|{stamp}|{operators}".encode()).hexdigest()[:16]


def alert_dedupe_key(request_id: str) -> str:
    return f"{VOICE_OPERATOR_ALERT}:{request_id}"


async def enqueue_operator_alert(jobs: JobsService, store_id: str, request_id: str) -> None:
    await jobs.enqueue(
        VOICE_OPERATOR_ALERT,
        {"request_id": request_id},
        store_id,
        dedupe_key=alert_dedupe_key(request_id),
    )


def original_choice(parsed: dict[str, Any], phrase: str | None) -> tuple[bool, str | None]:
    if phrase is None:
        return False, None
    for line in parsed.get("lines") or []:
        item = line.get("item") or {}
        if str(item.get("phrase") or "") == phrase:
            chosen = line.get("chosen") if line.get("status") == "sure" else None
            return True, chosen
    return False, None


@dataclass
class OperatorConsole:
    repo: OperatorRepo
    requests: VoiceRequestRepo
    products: ProductRepo
    proposals: ProposalService
    settings: SettingsService
    jobs: JobsService
    audit: AuditService
    clock: Clock
    storage: FileStorage | None = None
    learning: AliasLearning | None = None

    async def config(self, store_id: str) -> ConsoleConfig:
        return ConsoleConfig(
            bool(await self.settings.get(SOUND_KEY, store_id)),
            int(await self.settings.get(ATTENTION_KEY, store_id)),
            int(await self.settings.get(CLAIM_KEY, store_id)),
        )

    async def queue(self, store_id: str) -> list[QueueRow]:
        return await self.repo.queue(store_id)

    async def version(self, store_id: str) -> tuple[str, int]:
        return await self.repo.version(store_id)

    async def detail(self, store_id: str, request_id: str) -> QueueRow:
        row = await self.repo.row(store_id, request_id)
        if row is None:
            raise OperatorRequestNotFound()
        return row

    async def audio(self, store_id: str, request_id: str) -> bytes:
        return (await self.audio_file(store_id, request_id))[0]

    async def audio_file(self, store_id: str, request_id: str) -> tuple[bytes, str]:
        row = await self.detail(store_id, request_id)
        key = row.request.audio_key
        stored = await self.storage.get(key) if key and self.storage else None
        if stored is None:
            raise VoiceAudioMissing()
        return stored[0], row.request.mime_type or "audio/ogg"

    def claim_active(self, row: QueueRow, minutes: int) -> bool:
        return (
            row.request.operator_id is not None
            and row.claimed_at is not None
            and row.claimed_at + timedelta(minutes=minutes) > self.clock.now()
        )

    async def waiting(self, store_id: str, request_id: str) -> QueueRow:
        await self.repo.lock(store_id, request_id)
        row = await self.detail(store_id, request_id)
        if row.request.status != VoiceStatus.NEEDS_OPERATOR:
            raise VoiceNotWaiting(fields={"status": row.request.status.value})
        return row

    async def ensure_holder(self, store_id: str, row: QueueRow, actor_id: str) -> None:
        minutes = int(await self.settings.get(CLAIM_KEY, store_id))
        if row.request.operator_id != actor_id and self.claim_active(row, minutes):
            raise VoiceClaimed(fields={"claimed_by": row.operator_name or ""})

    async def claim(
        self, store_id: str, actor_id: str, request_id: str, takeover: bool = False
    ) -> QueueRow:
        row = await self.waiting(store_id, request_id)
        minutes = int(await self.settings.get(CLAIM_KEY, store_id))
        held = self.claim_active(row, minutes) and row.request.operator_id != actor_id
        if held and not takeover:
            raise VoiceClaimed(fields={"claimed_by": row.operator_name or ""})
        await self.repo.set_claim(store_id, request_id, actor_id, self.clock.now())
        await self.audit.record(
            "voice.operator_takeover" if held else "voice.operator_claimed",
            "voice_request",
            request_id,
            before={"operator_id": row.request.operator_id},
            after={"operator_id": actor_id},
            store_id=store_id,
            actor_id=actor_id,
        )
        return await self.detail(store_id, request_id)

    async def validated(self, store_id: str, lines: list[OperatorLine]) -> None:
        max_lines = int(await self.settings.get("cart.max_lines", store_id))
        max_qty = Decimal(str(await self.settings.get("cart.max_line_qty", store_id)))
        errors: dict[str, str] = {}
        if len(lines) > max_lines:
            errors["lines"] = "too_many"
        seen: set[str] = set()
        for index, line in enumerate(lines):
            product = await self.products.get(store_id, line.product_id)
            key = f"lines.{index}"
            if product is None or not product.active:
                errors[key] = "product_unavailable"
            elif line.product_id in seen:
                errors[key] = "duplicate"
            elif line.qty <= 0 or line.qty % product.step != 0:
                errors[key] = "qty_step"
            elif line.qty > line_cap(product.step, max_qty):
                errors[key] = "qty_max"
            seen.add(line.product_id)
        if errors:
            raise VoiceLinesInvalid(fields=errors)

    async def save_lines(
        self, store_id: str, actor_id: str, request_id: str, lines: list[OperatorLine]
    ) -> QueueRow:
        row = await self.waiting(store_id, request_id)
        await self.ensure_holder(store_id, row, actor_id)
        await self.store_lines(store_id, actor_id, row, lines)
        return await self.detail(store_id, request_id)

    async def store_lines(
        self, store_id: str, actor_id: str, row: QueueRow, lines: list[OperatorLine]
    ) -> dict[str, Any]:
        await self.validated(store_id, lines)
        parsed = dict(row.request.parsed or {})
        fixes = []
        for line in lines:
            known, chosen = original_choice(parsed, line.phrase)
            if known and chosen != line.product_id:
                fixes.append(
                    {
                        "phrase": line.phrase,
                        "product_id": line.product_id,
                        "from_product_id": chosen,
                    }
                )
        parsed["operator_lines"] = [
            {"phrase": x.phrase, "product_id": x.product_id, "qty": str(x.qty)} for x in lines
        ]
        parsed["fixes"] = fixes
        await self.repo.set_parsed(store_id, row.request.id, parsed, None)
        await self.repo.set_claim(store_id, row.request.id, actor_id, self.clock.now())
        return parsed

    async def send(
        self,
        store_id: str,
        actor_id: str,
        request_id: str,
        lines: list[OperatorLine] | None = None,
    ) -> SendResult:
        await self.repo.lock(store_id, request_id)
        row = await self.detail(store_id, request_id)
        parsed = row.request.parsed or {}
        if parsed.get("operator_sent_at") and row.request.status in (
            VoiceStatus.PROPOSED,
            VoiceStatus.CONFIRMED,
        ):
            return SendResult(
                await self.proposals.open_for(store_id, row.request.user_id, row.request.channel),
                already_sent=True,
            )
        if row.request.status != VoiceStatus.NEEDS_OPERATOR:
            raise VoiceNotWaiting(fields={"status": row.request.status.value})
        await self.ensure_holder(store_id, row, actor_id)
        if lines is not None:
            parsed = await self.store_lines(store_id, actor_id, row, lines)
        operator_lines = parsed.get("operator_lines") or []
        if not operator_lines:
            raise ProposalEmpty()
        sure = {
            "intent": "order",
            "lines": [
                {
                    "item": {"phrase": x.get("phrase") or ""},
                    "status": "sure",
                    "chosen": x["product_id"],
                    "qty": x["qty"],
                }
                for x in operator_lines
            ],
        }
        proposal = await self.proposals.create_from_match(replace(row.request, parsed=sure))
        now = self.clock.now()
        stamped = {**parsed, "operator_sent_at": now.isoformat()}
        fixes = parsed.get("fixes")
        if self.learning is not None and isinstance(fixes, list):
            done = set(parsed.get(LEARNED_KEYS) or [])
            fresh = [f for f in fixes if (key := fix_key(f)) is not None and key not in done]
            if fresh:
                await self.learning.learn_safely(store_id, fresh, actor_id, request_id)
                done.update(key for f in fresh if (key := fix_key(f)) is not None)
                stamped[LEARNED_KEYS] = sorted(done)
        await self.repo.set_parsed(store_id, request_id, stamped, now)
        await self.audit.record(
            "voice.operator_sent",
            "voice_request",
            request_id,
            before={"status": row.request.status.value},
            after={"proposal_id": proposal.id, "lines": len(operator_lines)},
            store_id=store_id,
            actor_id=actor_id,
        )
        return SendResult(proposal, already_sent=False)

    async def release(self, store_id: str, actor_id: str, request_id: str) -> QueueRow:
        row = await self.waiting(store_id, request_id)
        if row.request.operator_id != actor_id:
            raise VoiceClaimed(fields={"claimed_by": row.operator_name or ""})
        await self.repo.set_claim(store_id, request_id, None, None)
        return await self.detail(store_id, request_id)

    async def dismiss(
        self, store_id: str, actor_id: str, request_id: str, reason: DismissReason
    ) -> QueueRow:
        row = await self.waiting(store_id, request_id)
        await self.ensure_holder(store_id, row, actor_id)
        await self.requests.set_status(
            store_id,
            request_id,
            VoiceStatus.DISCARDED,
            f"{DISMISS_PREFIX}{reason}",
            self.clock.now(),
        )
        if reason in NOTIFIED_DISMISS_REASONS:
            await self.remember_dismiss(store_id, row.request)
            await self.jobs.enqueue(
                VOICE_OPERATOR_DISMISSED,
                {"request_id": request_id},
                store_id,
                dedupe_key=f"{VOICE_OPERATOR_DISMISSED}:{request_id}",
            )
        await self.audit.record(
            "voice.operator_dismissed",
            "voice_request",
            request_id,
            before={"status": row.request.status.value},
            after={"status": VoiceStatus.DISCARDED.value, "reason": reason},
            store_id=store_id,
            actor_id=actor_id,
        )
        return await self.detail(store_id, request_id)

    async def remember_message(self, store_id: str, request: VoiceRequest, text: str) -> None:
        now = self.clock.now()
        parsed = dict((await self.requests.get(store_id, request.id) or request).parsed or {})
        parsed["operator_message"] = {"text": text, "at": now.isoformat()}
        await self.requests.set_parsed(store_id, request.id, parsed, now)

    async def remember_dismiss(self, store_id: str, request: VoiceRequest) -> None:
        locale = await self.repo.customer_locale(store_id, request.user_id)
        locale = locale if locale in ("uz", "ru") else "uz"
        text = str(await self.settings.get(f"voice.operator_dismiss_text_{locale}", store_id) or "")
        if text:
            await self.remember_message(store_id, request, text)

    async def reply(self, store_id: str, actor_id: str, request_id: str, text: str) -> QueueRow:
        body = text.strip()
        if not body or len(body) > REPLY_MAX_CHARS:
            raise VoiceReplyInvalid(fields={"max_chars": str(REPLY_MAX_CHARS)})
        row = await self.waiting(store_id, request_id)
        await self.ensure_holder(store_id, row, actor_id)
        if row.request.error != CHAT_REASON:
            raise VoiceReplyNotChat(fields={"reason": row.request.error or ""})
        keep_open = bool((row.request.parsed or {}).get("items"))
        if keep_open:
            reply_id = new_id()
            payload: dict[str, Any] = {"request_id": request_id, "text": body, "keep_open": True}
            dedupe_key = f"{VOICE_OPERATOR_REPLY}:{request_id}:{reply_id}"
            status = VoiceStatus.NEEDS_OPERATOR
        else:
            await self.requests.set_status(
                store_id,
                request_id,
                VoiceStatus.DISCARDED,
                f"{DISMISS_PREFIX}{ANSWERED_REASON}",
                self.clock.now(),
            )
            payload = {"request_id": request_id, "text": body}
            dedupe_key = f"{VOICE_OPERATOR_REPLY}:{request_id}"
            status = VoiceStatus.DISCARDED
        await self.remember_message(store_id, row.request, body)
        await self.jobs.enqueue(VOICE_OPERATOR_REPLY, payload, store_id, dedupe_key=dedupe_key)
        await self.audit.record(
            "voice.operator_replied",
            "voice_request",
            request_id,
            before={"status": row.request.status.value},
            after={
                "status": status.value,
                "reason": ANSWERED_REASON,
                "chars": len(body),
                "kept_open": keep_open,
            },
            store_id=store_id,
            actor_id=actor_id,
        )
        return await self.detail(store_id, request_id)


@dataclass
class OperatorAlerts:
    repo: OperatorRepo
    requests: VoiceRequestRepo
    settings: SettingsService
    messenger: Messenger

    async def alert(self, store_id: str, request_id: str) -> int:
        request = await self.requests.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.NEEDS_OPERATOR:
            return 0
        if not bool(await self.settings.get(ALERT_KEY, store_id)):
            return 0
        sent = 0
        for operator in await self.repo.operators(store_id):
            locale = operator.locale if operator.locale in ("uz", "ru") else "uz"
            text = str(await self.settings.get(f"voice.operator_alert_{locale}", store_id) or "")
            if text:
                await self.messenger.send(operator.telegram_id, text)
                sent += 1
        return sent

    async def answered(
        self, store_id: str, request_id: str, text: str, keep_open: bool = False
    ) -> bool:
        request = await self.requests.get(store_id, request_id)
        if request is None or not text or request.telegram_chat_id is None:
            return False
        if keep_open:
            await self.messenger.send(request.telegram_chat_id, text)
            return True
        if request.status != VoiceStatus.DISCARDED:
            return False
        if request.error != f"{DISMISS_PREFIX}{ANSWERED_REASON}" or not text:
            return False
        await self.messenger.send(request.telegram_chat_id, text)
        return True

    async def dismissed(self, store_id: str, request_id: str) -> bool:
        request = await self.requests.get(store_id, request_id)
        if request is None or request.status != VoiceStatus.DISCARDED:
            return False
        if request.telegram_chat_id is None:
            return False
        reason = (request.error or "").removeprefix(DISMISS_PREFIX)
        if reason not in NOTIFIED_DISMISS_REASONS:
            return False
        locale = await self.repo.customer_locale(store_id, request.user_id)
        locale = locale if locale in ("uz", "ru") else "uz"
        text = str(await self.settings.get(f"voice.operator_dismiss_text_{locale}", store_id) or "")
        if not text:
            return False
        await self.messenger.send(request.telegram_chat_id, text)
        return True
