from app.core.errors import Conflict, NotFound, ValidationFailed


class InventoryNothingToPost(ValidationFailed):
    code = "inventory.nothing_to_post"
    default_message = "There are no stock lines to post."


class InventoryQuantityInvalid(ValidationFailed):
    code = "inventory.quantity_invalid"
    default_message = "Quantities need at most three decimal places and must fit the ledger."


class InventoryTypeInvalid(ValidationFailed):
    code = "inventory.type_invalid"
    default_message = "Unknown stock movement type."


class InventoryWrongSign(ValidationFailed):
    code = "inventory.wrong_sign"
    default_message = "The quantity sign does not match the movement type."


class InventoryCostInvalid(ValidationFailed):
    code = "inventory.cost_invalid"
    default_message = "Unit cost must be a whole, non-negative amount in so'm."


class InventoryProductNotFound(NotFound):
    code = "inventory.product_not_found"
    default_message = "Product not found."


class InventoryNegativeNotAllowed(Conflict):
    code = "inventory.negative_not_allowed"
    default_message = "This would take stock below zero, which the store settings forbid."


class SupplierNotFound(NotFound):
    code = "supplier.not_found"
    default_message = "Supplier not found."


class SupplierNameInvalid(ValidationFailed):
    code = "supplier.name_invalid"
    default_message = "Supplier name must be 1 to 200 characters."


class SupplierNameTaken(Conflict):
    code = "supplier.name_taken"
    default_message = "A supplier with this name already exists."


class ReceiptNotFound(NotFound):
    code = "receipt.not_found"
    default_message = "Receipt not found."


class ReceiptLineNotFound(NotFound):
    code = "receipt.line_not_found"
    default_message = "Receipt line not found."


class ReceiptNotDraft(Conflict):
    code = "receipt.not_draft"
    default_message = "Only a draft receipt can be changed or posted."


class ReceiptEmpty(ValidationFailed):
    code = "receipt.empty"
    default_message = "Add at least one line before posting."


class ReceiptNotReversible(Conflict):
    code = "receipt.not_reversible"
    default_message = "Only a posted receipt that is not yet reversed can be reversed."


class ReceiptQtyInvalid(ValidationFailed):
    code = "receipt.qty_invalid"
    default_message = "Quantity must be above zero with at most three decimal places."


class ReceiptCostInvalid(ValidationFailed):
    code = "receipt.cost_invalid"
    default_message = "Unit cost must be a whole, non-negative amount in so'm."


class ReceiptReasonInvalid(ValidationFailed):
    code = "receipt.reason_invalid"
    default_message = "A reason of 1 to 500 characters is required."


class ReceiptInvalidCursor(ValidationFailed):
    code = "receipt.invalid_cursor"
    default_message = "The page cursor is not valid."


class ReceiptInvalidDateRange(ValidationFailed):
    code = "receipt.invalid_date_range"
    default_message = "The start date is after the end date."


class SupplierFieldInvalid(ValidationFailed):
    code = "supplier.field_invalid"
    default_message = "A supplier field is too long."


class SupplierInactive(Conflict):
    code = "supplier.inactive"
    default_message = "This supplier is inactive and cannot be chosen."


class ReceiptFieldInvalid(ValidationFailed):
    code = "receipt.field_invalid"
    default_message = "A receipt field is too long."


class ReceiptProductInactive(Conflict):
    code = "receipt.product_inactive"
    default_message = "This product is archived and cannot be received."


class StockQtyInvalid(ValidationFailed):
    code = "stock.qty_invalid"
    default_message = "Quantity needs at most three decimal places and must not be zero."


class StockReasonInvalid(ValidationFailed):
    code = "stock.reason_invalid"
    default_message = "Choose a write-off reason: damaged, expired, lost or other."


class StockNoteRequired(ValidationFailed):
    code = "stock.note_required"
    default_message = "A note is required here."


class StockNoteTooLong(ValidationFailed):
    code = "stock.note_too_long"
    default_message = "The note can be at most 500 characters."


class StockInvalidCursor(ValidationFailed):
    code = "stock.invalid_cursor"
    default_message = "The page cursor is not valid."


class StocktakeNotFound(NotFound):
    code = "stocktake.not_found"
    default_message = "Stocktake not found."


class StocktakeCategoryNotFound(NotFound):
    code = "stocktake.category_not_found"
    default_message = "Category not found."


class StocktakeAlreadyOpen(Conflict):
    code = "stocktake.already_open"
    default_message = "Another stocktake is still being counted; post or cancel it first."


class StocktakeNotCounting(Conflict):
    code = "stocktake.not_counting"
    default_message = "Only a stocktake that is being counted can be changed, posted or cancelled."


class StocktakeProductOutOfScope(Conflict):
    code = "stocktake.product_out_of_scope"
    default_message = "This product is not part of this stocktake."


class StocktakeEmptyScope(ValidationFailed):
    code = "stocktake.empty_scope"
    default_message = "There are no active products to count in this scope."


class StocktakeQtyInvalid(ValidationFailed):
    code = "stocktake.qty_invalid"
    default_message = "Counted quantity must be zero or more with at most three decimal places."


class StocktakeScopeInvalid(ValidationFailed):
    code = "stocktake.scope_invalid"
    default_message = "Choose all products, or a category for a category count."


class StocktakeInvalidCursor(ValidationFailed):
    code = "stocktake.invalid_cursor"
    default_message = "The page cursor is not valid."


class StocktakeNegativeResult(Conflict):
    code = "stocktake.negative_result"
    default_message = "Posting would leave stock below zero; recount the marked products."
