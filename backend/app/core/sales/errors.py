from app.core.errors import Conflict, NotFound, ValidationFailed


class SaleNotFound(NotFound):
    code = "sale.not_found"
    default_message = "Sale not found."


class SaleEmpty(ValidationFailed):
    code = "sale.empty"
    default_message = "Add at least one line to complete a sale."


class SaleTooManyLines(ValidationFailed):
    code = "sale.too_many_lines"
    default_message = "A sale can have at most 200 lines."


class SaleQtyInvalid(ValidationFailed):
    code = "sale.qty_invalid"
    default_message = "Quantities must be positive with at most three decimal places."


class SaleQtyStep(ValidationFailed):
    code = "sale.qty_step"
    default_message = "The quantity must be a multiple of the product's step."


class SaleProductInactive(ValidationFailed):
    code = "sale.product_inactive"
    default_message = "This product is not on sale."


class SalePaymentInvalid(ValidationFailed):
    code = "sale.payment_invalid"
    default_message = "Payment method must be cash or card."


class SaleTotalTooLarge(ValidationFailed):
    code = "sale.total_too_large"
    default_message = "The sale total is too large."


class SaleReasonInvalid(ValidationFailed):
    code = "sale.reason_invalid"
    default_message = "A void reason of 3 to 500 characters is required."


class SaleNotCompleted(Conflict):
    code = "sale.not_completed"
    default_message = "Only a completed sale can be voided."


class SaleVoidTooLate(Conflict):
    code = "sale.void_too_late"
    default_message = "A sale can be voided only on the day it was made."


class SaleClientIdTaken(Conflict):
    code = "sale.client_id_taken"
    default_message = "This sale was already submitted; reload and try again."


class SalePaymentsMismatch(ValidationFailed):
    code = "sale.payments_mismatch"
    default_message = "Payment amounts must be positive and add up to the sale total."


class SaleTenderedInvalid(ValidationFailed):
    code = "sale.tendered_invalid"
    default_message = "Cash tendered must cover the cash part of the payment."


class PosShiftRequired(Conflict):
    code = "pos.shift_required"
    default_message = "Open a shift before selling."


class PosShiftAlreadyOpen(Conflict):
    code = "pos.shift_already_open"
    default_message = "You already have an open shift."


class PosShiftNotFound(NotFound):
    code = "pos.shift_not_found"
    default_message = "Shift not found."


class PosShiftClosed(Conflict):
    code = "pos.shift_closed"
    default_message = "This shift is already closed."


class PosCashInvalid(ValidationFailed):
    code = "pos.cash_invalid"
    default_message = "Cash amounts must be whole so'm from 0 up to the limit."


class SaleHasReturns(Conflict):
    code = "sale.has_returns"
    default_message = "A sale with returns cannot be voided."


class SaleReturnExceeds(Conflict):
    code = "sale.return_exceeds"
    default_message = "You cannot return more than was sold and not yet returned."


class SaleReturnTooLate(Conflict):
    code = "sale.return_too_late"
    default_message = "The return period for this sale has passed."


class SaleReturnVoided(Conflict):
    code = "sale.return_voided"
    default_message = "A voided sale cannot be returned."


class SaleReturnLineInvalid(ValidationFailed):
    code = "sale.return_line_invalid"
    default_message = "Each returned line must belong to the sale."


class SaleReturnNotFound(NotFound):
    code = "sale.return_not_found"
    default_message = "Return not found."
