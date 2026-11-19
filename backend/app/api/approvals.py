from pydantic import BaseModel

from app.core.orders.placement import ApprovalRequest


class ApprovalOut(BaseModel):
    id: str
    proposed_qty: str
    proposed_line_total: int


def approval_out(request: ApprovalRequest | None) -> ApprovalOut | None:
    if request is None:
        return None
    return ApprovalOut(
        id=request.id,
        proposed_qty=str(request.proposed_qty),
        proposed_line_total=request.proposed_line_total,
    )
