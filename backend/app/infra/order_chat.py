from collections.abc import Callable
from typing import Any

from app.core.clock import Clock
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import ORDER_CHAT_ALERT, Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.notifications.chat_alerts import ChatAlertService, chat_alert_dedupe_key
from app.core.orders.chat import ChatMessage, OrderChatService
from app.core.storage.ports import FileStorage
from app.infra.accounts import settings_service_factory
from app.infra.db.repos.chat_alerts import SqlChatAlertRepo
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.order_chat import SqlOrderChatRepo


def order_chat_service_factory(
    clock: Clock, storage: FileStorage | None = None
) -> Callable[..., OrderChatService]:
    settings = settings_service_factory(clock)

    def build(session: Any) -> OrderChatService:
        jobs = JobsService(SqlJobRepo(session), clock)

        async def enqueue_alert(message: ChatMessage) -> None:
            await jobs.enqueue(
                ORDER_CHAT_ALERT,
                {"store_id": message.store_id, "message_id": message.id},
                message.store_id,
                dedupe_key=chat_alert_dedupe_key(message.id),
            )

        return OrderChatService(
            SqlOrderChatRepo(session),
            settings(session),
            clock,
            on_sent=enqueue_alert,
            storage=storage,
        )

    return build


def order_chat_alert_job(clock: Clock, messenger: Messenger) -> Handler:
    settings = settings_service_factory(clock)

    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        message_id = payload.get("message_id")
        if not isinstance(message_id, str) or context.unit_of_work is None:
            return
        async with context.unit_of_work() as session:
            await ChatAlertService(SqlChatAlertRepo(session), settings(session), messenger).alert(
                context.store_id, message_id
            )

    return handle
