from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed


class PickingOrderNotFound(NotFound):
    code = "picking.order_not_found"
    default_message = "This order is not in the picking queue."


class PickingAlreadyClaimed(Conflict):
    code = "picking.already_claimed"
    default_message = "Another picker has already claimed this order."


class PickingNotOpen(Conflict):
    code = "picking.not_open"
    default_message = "This order is not being picked."


class PickingNotClaimer(Forbidden):
    code = "picking.not_claimer"
    default_message = "Only the picker who claimed this order can change it."


class PickingReleaseForbidden(Forbidden):
    code = "picking.release_forbidden"
    default_message = "Only an operator or admin can release a claim."


class PickingItemNotFound(NotFound):
    code = "picking.item_not_found"
    default_message = "This line is not in the order."


class PickingBarcodeNotInOrder(NotFound):
    code = "picking.barcode_not_in_order"
    default_message = "No line waiting to be picked has this barcode."


class PickingActionConflict(Conflict):
    code = "picking.action_conflict"
    default_message = "This action id was already used for another line."


class PickingStockNegative(Conflict):
    code = "picking.stock_negative"
    default_message = "Picking this line would take stock below zero, which the store forbids."


class PickingWeightRequired(ValidationFailed):
    code = "picking.weight_required"
    default_message = "Enter the weight for this weighed line."


class PickingWeightNotAllowed(ValidationFailed):
    code = "picking.weight_not_allowed"
    default_message = "Only weighed lines take a weight."


class PickingWeightInvalid(ValidationFailed):
    code = "picking.weight_invalid"
    default_message = "The weight must be above zero with at most three decimals."


class PickingAwaitingCustomer(Conflict):
    code = "picking.awaiting_customer"
    default_message = "This line waits for the customer to approve the weight."


class ApprovalNotFound(NotFound):
    code = "approval.not_found"
    default_message = "This approval request was not found."


class ApprovalNotPending(Conflict):
    code = "approval.not_pending"
    default_message = "This approval request was already answered."


class PickingSubstitutionNotAllowed(Conflict):
    code = "picking.substitution_not_allowed"
    default_message = "The customer asked not to substitute; mark the line out instead."


class PickingLineNotPending(Conflict):
    code = "picking.line_not_pending"
    default_message = "Only a line still waiting to be picked can be marked out or substituted."


class PickingSubstituteInOrder(Conflict):
    code = "picking.substitute_in_order"
    default_message = "This product is already in the order; pick another substitute."


class PickingSubstituteUnavailable(NotFound):
    code = "picking.substitute_unavailable"
    default_message = "The substitute product was not found or is not active."


class PickingQtyInvalid(ValidationFailed):
    code = "picking.qty_invalid"
    default_message = "The quantity must be above zero and follow the product's step."


class PickingRequestExpired(Conflict):
    code = "picking.request_expired"
    default_message = "The time to answer this request has run out."


class PickingLinesUnresolved(Conflict):
    code = "picking.lines_unresolved"
    default_message = "Every line must be picked, substituted or marked out before packing."


class PickingBagCountInvalid(ValidationFailed):
    code = "picking.bag_count_invalid"
    default_message = "The bag count must be between 1 and 20."


class PickingNothingToPack(Conflict):
    code = "picking.nothing_to_pack"
    default_message = "At least one line must be picked or substituted before packing."


class PickingNotEmpty(Conflict):
    code = "picking.not_empty"
    default_message = "This order still has picked lines. Pack it instead of closing it."
