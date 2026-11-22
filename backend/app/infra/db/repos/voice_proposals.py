from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.attributes import flag_modified

from app.core.voice.proposals import (
    Proposal,
    ProposalCandidate,
    ProposalClosed,
    ProposalLine,
)
from app.infra.db.models import VoiceProposalRow

OPEN_UNIQUE = "uq_voice_proposals_open_customer"


def line_json(line: ProposalLine) -> dict[str, Any]:
    return {
        "line_id": line.line_id,
        "phrase": line.phrase,
        "status": line.status,
        "product_id": line.product_id,
        "qty": None if line.qty is None else str(line.qty),
        "candidates": [
            {
                "product_id": c.product_id,
                "name_uz": c.name_uz,
                "name_ru": c.name_ru,
                "unit": c.unit,
                "price": c.price,
                "step": str(c.step),
            }
            for c in line.candidates
        ],
    }


def line_from_json(data: dict[str, Any]) -> ProposalLine:
    qty = data.get("qty")
    return ProposalLine(
        str(data["line_id"]),
        str(data.get("phrase") or ""),
        str(data.get("status") or "unknown"),
        data.get("product_id"),
        None if qty is None else Decimal(str(qty)),
        tuple(
            ProposalCandidate(
                str(c["product_id"]),
                str(c.get("name_uz") or ""),
                str(c.get("name_ru") or ""),
                str(c.get("unit") or "piece"),
                int(c.get("price") or 0),
                Decimal(str(c.get("step") or "1")),
            )
            for c in data.get("candidates") or []
        ),
    )


def to_proposal(row: VoiceProposalRow) -> Proposal:
    return Proposal(
        id=row.id,
        store_id=row.store_id,
        voice_request_id=row.voice_request_id,
        customer_id=row.customer_id,
        status=row.status,
        lines=tuple(line_from_json(x) for x in row.lines or []),
        chat_id=row.chat_id,
        expires_at=row.expires_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        message_id=row.message_id,
        order_id=row.order_id,
        client_id=row.client_id,
        merged_request_ids=tuple(str(x) for x in row.merged_request_ids or []),
        channel=row.channel,
    )


class SqlProposalRepo:
    def __init__(self, session: Any) -> None:
        self.session = session

    async def add(self, proposal: Proposal) -> None:
        self.session.add(
            VoiceProposalRow(
                id=proposal.id,
                store_id=proposal.store_id,
                voice_request_id=proposal.voice_request_id,
                customer_id=proposal.customer_id,
                status=proposal.status,
                lines=[line_json(x) for x in proposal.lines],
                chat_id=proposal.chat_id,
                message_id=proposal.message_id,
                order_id=proposal.order_id,
                client_id=proposal.client_id or proposal.id,
                merged_request_ids=list(proposal.merged_request_ids),
                channel=proposal.channel,
                expires_at=proposal.expires_at,
                created_at=proposal.created_at,
                updated_at=proposal.updated_at,
            )
        )
        try:
            async with self.session.begin_nested():
                await self.session.flush()
        except IntegrityError as error:
            if OPEN_UNIQUE in str(error.orig):
                raise ProposalClosed(fields={"customer_id": "open_exists"}) from error
            raise

    async def get(self, store_id: str, proposal_id: str, lock: bool = False) -> Proposal | None:
        query = select(VoiceProposalRow).where(
            VoiceProposalRow.store_id == store_id, VoiceProposalRow.id == proposal_id
        )
        if lock:
            query = query.with_for_update()
        row = await self.session.scalar(query)
        return None if row is None else to_proposal(row)

    async def open_for(
        self, store_id: str, customer_id: str, lock: bool = False, channel: str = "telegram"
    ) -> Proposal | None:
        query = select(VoiceProposalRow).where(
            VoiceProposalRow.store_id == store_id,
            VoiceProposalRow.customer_id == customer_id,
            VoiceProposalRow.channel == channel,
            VoiceProposalRow.status == "open",
        )
        if lock:
            query = query.with_for_update()
        row = await self.session.scalar(query)
        return None if row is None else to_proposal(row)

    async def for_request(self, store_id: str, request_id: str) -> str | None:
        query = (
            select(VoiceProposalRow.id)
            .where(
                VoiceProposalRow.store_id == store_id,
                or_(
                    VoiceProposalRow.voice_request_id == request_id,
                    VoiceProposalRow.merged_request_ids.contains([request_id]),
                ),
            )
            .order_by(VoiceProposalRow.created_at.desc())
            .limit(1)
        )
        found = await self.session.scalar(query)
        return None if found is None else str(found)

    async def save(self, proposal: Proposal) -> None:
        row = await self.session.get(VoiceProposalRow, proposal.id)
        if row is None or row.store_id != proposal.store_id:
            return
        row.status = proposal.status
        row.lines = [line_json(x) for x in proposal.lines]
        row.message_id = proposal.message_id
        row.order_id = proposal.order_id
        row.merged_request_ids = list(proposal.merged_request_ids)
        row.updated_at = proposal.updated_at
        flag_modified(row, "updated_at")
        await self.session.flush()
