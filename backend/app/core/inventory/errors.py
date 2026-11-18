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
