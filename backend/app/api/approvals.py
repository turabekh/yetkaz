from datetime import datetime

from pydantic import BaseModel

from app.core.orders.placement import ApprovalRequest


class SubstituteOut(BaseModel):
    product_id: str
    name_uz: str
    name_ru: str
    unit: str
    qty: str
    price: int
    line_total: int


class ApprovalOut(BaseModel):
    id: str
    kind: str
    proposed_qty: str
    proposed_line_total: int
    expires_at: datetime | None
    substitute: SubstituteOut | None


def substitute_out(request: ApprovalRequest) -> SubstituteOut | None:
    if request.kind != "substitute" or request.substitute_product_id is None:
        return None
    return SubstituteOut(
        product_id=request.substitute_product_id,
        name_uz=request.substitute_name_uz or "",
        name_ru=request.substitute_name_ru or "",
        unit=request.substitute_unit or "",
        qty=str(request.proposed_qty),
        price=request.substitute_unit_price or 0,
        line_total=request.proposed_line_total,
    )


def approval_out(request: ApprovalRequest | None) -> ApprovalOut | None:
    if request is None:
        return None
    return ApprovalOut(
        id=request.id,
        kind=request.kind,
        proposed_qty=str(request.proposed_qty),
        proposed_line_total=request.proposed_line_total,
        expires_at=request.expires_at,
        substitute=substitute_out(request),
    )
