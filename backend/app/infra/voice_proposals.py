from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from app.core.audit.entities import AuditContext
from app.core.clock import Clock
from app.core.jobs.entities import JobContext
from app.core.jobs.registry import Handler
from app.core.jobs.service import JobsService
from app.core.messaging.ports import Messenger
from app.core.storage.ports import FileStorage
from app.core.telegram.service import CallbackService
from app.core.voice.app_intake import AppVoiceService
from app.core.voice.operator import OperatorAlerts, OperatorConsole
from app.core.voice.proposal_message import ProposalMessageService, ProposalTapService
from app.core.voice.proposals import ProposalService
from app.core.voice.readback import ReadbackService, SpokenAudio, TtsSelector
from app.infra.accounts import (
    audit_service_factory,
    flags_service_factory,
    settings_service_factory,
)
from app.infra.catalog import alias_learning_factory
from app.infra.db.repos.catalog import SqlProductPhotoRepo, SqlProductRepo
from app.infra.db.repos.jobs import SqlJobRepo
from app.infra.db.repos.telegram import SqlCallbackRepo, SqlTelegramUsers
from app.infra.db.repos.voice import SqlVoiceRequestRepo
from app.infra.db.repos.voice_operator import SqlOperatorRepo
from app.infra.db.repos.voice_proposals import SqlProposalRepo


def proposal_service_factory(clock: Clock) -> Callable[[Any], ProposalService]:
    from app.infra.order_placement import order_placement_service_factory

    placement = order_placement_service_factory(clock)
    settings = settings_service_factory(clock)
    audit = audit_service_factory(clock)
    learning = alias_learning_factory(clock)

    def build(session: Any) -> ProposalService:
        return ProposalService(
            SqlProposalRepo(session),
            SqlVoiceRequestRepo(session),
            SqlProductRepo(session),
            placement(session),
            settings(session),
            JobsService(SqlJobRepo(session), clock),
            audit(session),
            clock,
            learning(session),
            SqlProductPhotoRepo(session),
        )

    return build


def proposal_expire_job(clock: Clock) -> Handler:
    build = proposal_service_factory(clock)

    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        proposal_id = payload.get("proposal_id")
        if not isinstance(proposal_id, str) or context.unit_of_work is None:
            return
        async with context.unit_of_work() as session:
            await build(session).expire(context.store_id, proposal_id)

    return handle


async def store_of(session: Any) -> str:
    from app.infra.picking import main_store_id

    store_id = await main_store_id(session)
    if store_id is None:
        raise RuntimeError("store not seeded")
    return store_id


def proposal_send_job(clock: Clock, messenger: Messenger) -> Handler:
    build = proposal_service_factory(clock)

    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        proposal_id = payload.get("proposal_id")
        if not isinstance(proposal_id, str) or context.unit_of_work is None:
            return
        async with context.unit_of_work() as session:
            await ProposalMessageService(
                build(session),
                CallbackService(SqlCallbackRepo(session), clock, context.store_id),
                SqlTelegramUsers(session),
                messenger,
                context.store_id,
                settings_service_factory(clock)(session),
            ).send(
                proposal_id,
                fresh=bool(payload.get("fresh")),
                notice=payload.get("notice") if isinstance(payload.get("notice"), str) else None,
            )

    return handle


def proposal_tap_scope(unit_of_work: Any, clock: Clock, store_id: str | None = None) -> Any:
    build = proposal_service_factory(clock)

    @asynccontextmanager
    async def scope() -> AsyncIterator[ProposalTapService]:
        async with unit_of_work() as session:
            store = store_id or await store_of(session)
            yield ProposalTapService(
                build(session),
                CallbackService(SqlCallbackRepo(session), clock, store),
                SqlTelegramUsers(session),
                store,
                settings_service_factory(clock)(session),
            )

    return scope


def operator_console_factory(
    clock: Clock, storage: FileStorage | None = None
) -> Callable[..., OperatorConsole]:
    proposals = proposal_service_factory(clock)
    settings = settings_service_factory(clock)
    audit = audit_service_factory(clock)
    learning = alias_learning_factory(clock)

    def build(session: Any, context: AuditContext | None = None) -> OperatorConsole:
        return OperatorConsole(
            SqlOperatorRepo(session),
            SqlVoiceRequestRepo(session),
            SqlProductRepo(session),
            proposals(session),
            settings(session, context),
            JobsService(SqlJobRepo(session), clock),
            audit(session, context),
            clock,
            storage,
            learning(session, context),
        )

    return build


def operator_alert_job(clock: Clock, messenger: Messenger) -> Handler:
    settings = settings_service_factory(clock)

    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        request_id = payload.get("request_id")
        if not isinstance(request_id, str) or context.unit_of_work is None:
            return
        async with context.unit_of_work() as session:
            await OperatorAlerts(
                SqlOperatorRepo(session),
                SqlVoiceRequestRepo(session),
                settings(session),
                messenger,
            ).alert(context.store_id, request_id)

    return handle


def operator_dismissed_job(clock: Clock, messenger: Messenger) -> Handler:
    settings = settings_service_factory(clock)

    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        request_id = payload.get("request_id")
        if not isinstance(request_id, str) or context.unit_of_work is None:
            return
        async with context.unit_of_work() as session:
            await OperatorAlerts(
                SqlOperatorRepo(session),
                SqlVoiceRequestRepo(session),
                settings(session),
                messenger,
            ).dismissed(context.store_id, request_id)

    return handle


def operator_reply_job(clock: Clock, messenger: Messenger) -> Handler:
    settings = settings_service_factory(clock)

    async def handle(payload: dict[str, Any], context: JobContext) -> None:
        request_id = payload.get("request_id")
        text = payload.get("text")
        if not isinstance(request_id, str) or not isinstance(text, str):
            return
        if context.unit_of_work is None:
            return
        async with context.unit_of_work() as session:
            await OperatorAlerts(
                SqlOperatorRepo(session),
                SqlVoiceRequestRepo(session),
                settings(session),
                messenger,
            ).answered(context.store_id, request_id, text, payload.get("keep_open") is True)

    return handle


def app_voice_factory(clock: Clock, storage: FileStorage) -> Callable[[Any], AppVoiceService]:
    proposals = proposal_service_factory(clock)
    settings = settings_service_factory(clock)
    audit = audit_service_factory(clock)
    flags = flags_service_factory(clock)

    def build(session: Any) -> AppVoiceService:
        return AppVoiceService(
            SqlVoiceRequestRepo(session),
            settings(session),
            JobsService(SqlJobRepo(session), clock),
            audit(session),
            storage,
            clock,
            proposals(session),
            SqlProposalRepo(session),
            flags(session),
        )

    return build


def readback_service_factory(clock: Clock, select: TtsSelector) -> Callable[[Any], ReadbackService]:
    proposals = proposal_service_factory(clock)
    settings = settings_service_factory(clock)
    cache: dict[tuple[str, str, str], SpokenAudio] = {}

    def build(session: Any) -> ReadbackService:
        return ReadbackService(proposals(session), settings(session), select, cache)

    return build
