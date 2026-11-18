from app.core.errors import Conflict, NotFound, ValidationFailed


class CategoryNotFound(NotFound):
    code = "category.not_found"
    default_message = "Category not found."


class CategoryNameTaken(Conflict):
    code = "category.name_taken"
    default_message = "A category with this name already exists here."


class CategoryCycle(ValidationFailed):
    code = "category.cycle"
    default_message = "A category cannot be moved under itself or its own subcategory."


class CategoryTooDeep(ValidationFailed):
    code = "category.too_deep"
    default_message = "Categories can be at most three levels deep."


class CategoryHasProducts(Conflict):
    code = "category.has_products"
    default_message = "This category has products. Move them first."


class CategoryHasChildren(Conflict):
    code = "category.has_children"
    default_message = "This category has subcategories. Move or delete them first."


class CategoryReorderMismatch(ValidationFailed):
    code = "category.reorder_mismatch"
    default_message = "The order must list every category on this level exactly once."


class CategoryNameInvalid(ValidationFailed):
    code = "category.name_invalid"
    default_message = "Both Uzbek and Russian names are required, up to 200 characters."
