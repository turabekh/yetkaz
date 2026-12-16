from collections.abc import Awaitable, Callable
from typing import Any

from app.core.jobs.entities import JobContext
from app.core.jobs.errors import JobHandlerNotWired

Handler = Callable[[dict[str, Any], JobContext], Awaitable[None]]

DAILY_ALERTS = "inventory.daily_alerts"
PRUNE_GUEST_CARTS = "cart.prune_guest_carts"
ORDER_NOTIFY = "order.notify"
ORDER_STAFF_ALERT = "order.staff_alert"
ORDER_CHAT_ALERT = "order.chat_alert"
SUBSTITUTION_EXPIRE = "substitution.expire"
SUBSTITUTION_NOTIFY = "substitution.notify"
COURIER_CARD = "courier.card"
VOICE_PROCESS = "voice.process"
VOICE_PROPOSAL_SEND = "voice.proposal_send"
VOICE_PROPOSAL_EXPIRE = "voice.proposal_expire"
VOICE_OPERATOR_ALERT = "voice.operator_alert"
VOICE_OPERATOR_DISMISSED = "voice.operator_dismissed"
VOICE_OPERATOR_REPLY = "voice.operator_reply"
VOICE_RETENTION = "voice.retention"
VOICE_STUCK_SWEEP = "voice.stuck_sweep"
YANDEX_TRACKING = "yandex.tracking"
YANDEX_BOOK = "yandex.book"
YANDEX_POLL = "yandex.poll"
YANDEX_CANCEL = "yandex.cancel"
DISPATCH_AUTO = "dispatch.auto"
DISPATCH_SWEEP = "dispatch.sweep"
DISPATCH_SWEEP_KICK_KEY = f"{DISPATCH_SWEEP}:kick"


async def noop(payload: dict[str, Any], context: JobContext) -> None:
    return None


async def unwired(payload: dict[str, Any], context: JobContext) -> None:
    raise JobHandlerNotWired(fields={"kind": "not_wired"})


PERIODIC_KINDS = frozenset(
    {
        DAILY_ALERTS,
        PRUNE_GUEST_CARTS,
        VOICE_RETENTION,
        VOICE_STUCK_SWEEP,
        YANDEX_POLL,
        DISPATCH_SWEEP,
    }
)

HANDLERS: dict[str, Handler] = {
    "system.noop": noop,
    DAILY_ALERTS: unwired,
    PRUNE_GUEST_CARTS: unwired,
    ORDER_NOTIFY: unwired,
    ORDER_STAFF_ALERT: unwired,
    ORDER_CHAT_ALERT: unwired,
    SUBSTITUTION_EXPIRE: unwired,
    SUBSTITUTION_NOTIFY: unwired,
    COURIER_CARD: noop,
    VOICE_PROCESS: unwired,
    VOICE_PROPOSAL_SEND: noop,
    VOICE_PROPOSAL_EXPIRE: unwired,
    VOICE_OPERATOR_ALERT: unwired,
    VOICE_OPERATOR_DISMISSED: unwired,
    VOICE_OPERATOR_REPLY: unwired,
    VOICE_RETENTION: unwired,
    VOICE_STUCK_SWEEP: unwired,
    YANDEX_TRACKING: unwired,
    YANDEX_BOOK: unwired,
    YANDEX_POLL: unwired,
    YANDEX_CANCEL: unwired,
    DISPATCH_AUTO: unwired,
    DISPATCH_SWEEP: unwired,
}
