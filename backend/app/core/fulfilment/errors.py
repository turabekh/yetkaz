from app.core.errors import Conflict, Forbidden, NotFound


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
