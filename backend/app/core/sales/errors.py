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
