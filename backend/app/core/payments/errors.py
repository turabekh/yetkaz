from app.core.errors import Conflict, DomainError, Forbidden, NotFound, ValidationFailed


class PaymentNotFound(NotFound):
    code = "payment.not_found"
    default_message = "Payment not found."


class PaymentForbidden(Forbidden):
    code = "payment.forbidden"
    default_message = "Only operators and admins handle payments."


class PaymentAlreadyPaid(Conflict):
    code = "payment.already_paid"
    default_message = "This order is already paid."


class PaymentNotTransfer(Conflict):
    code = "payment.not_transfer"
    default_message = "This order is not paid by transfer."


class PaymentOrderCancelled(Conflict):
    code = "payment.order_cancelled"
    default_message = "This order is cancelled."


class PaymentAlreadyVoided(Conflict):
    code = "payment.already_voided"
    default_message = "This payment is already voided."


class PaymentInvalid(ValidationFailed):
    code = "payment.invalid"
    default_message = "Some payment fields are invalid."


class PaymentAmountMismatch(Conflict):
    code = "payment.amount_mismatch"
    default_message = "The amount differs from the amount due; add a note explaining why."


class PaymentVoidNotAllowed(Conflict):
    code = "payment.void_not_allowed"
    default_message = "Only transfer payments can be voided."


class CashCourierInvalid(ValidationFailed):
    code = "cash.courier_invalid"
    default_message = "Choose a courier."


class CashDayInvalid(ValidationFailed):
    code = "cash.day_invalid"
    default_message = "The day cannot be in the future."


class CashHandoverLocked(Conflict):
    code = "cash.handover_locked"
    default_message = "A handover can only be changed on the same day."


class PaymentRefundNotAllowed(Conflict):
    code = "payment.refund_not_allowed"
    default_message = "Refunds are recorded only for cancelled orders with money to return."


class PaymentRefundTooLarge(Conflict):
    code = "payment.refund_too_large"
    default_message = "The refund is larger than the amount to return."


class ClickRequestTooLarge(ValidationFailed):
    code = "click.request_too_large"
    status = 413
    default_message = "The Click request is too large."


class ClickThrottled(DomainError):
    code = "click.too_many_requests"
    status = 429
    default_message = "Too many Click requests; try again later."


class ClickUnavailable(Conflict):
    code = "payment.click_unavailable"
    default_message = "Click payment is not available for this order."


class PaymeUnavailable(Conflict):
    code = "payment.payme_unavailable"
    default_message = "Payme payment is not available for this order."


class PaymeRequestTooLarge(ValidationFailed):
    code = "payme.request_too_large"
    status = 413
    default_message = "The Payme request is too large."


class PaymeThrottled(DomainError):
    code = "payme.too_many_requests"
    status = 429
    default_message = "Too many Payme requests; try again later."
