from app.core.errors import Conflict, DomainError, NotFound, ValidationFailed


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


class ProductNotFound(NotFound):
    code = "product.not_found"
    default_message = "Product not found."


class ProductNameTaken(Conflict):
    code = "product.name_taken"
    default_message = "A product with this Uzbek name already exists."


class ProductNameInvalid(ValidationFailed):
    code = "product.name_invalid"
    default_message = "Both Uzbek and Russian names are required, up to 200 characters."


class ProductUnitInvalid(ValidationFailed):
    code = "product.unit_invalid"
    default_message = "Unit must be piece, kg, l or pack."


class ProductStepInvalid(ValidationFailed):
    code = "product.step_invalid"
    default_message = "Step must be greater than zero with at most three decimals."


class ProductWeighedUnit(ValidationFailed):
    code = "product.weighed_unit"
    default_message = "Only products sold by kg or litre can be weighed."


class ProductPriceInvalid(ValidationFailed):
    code = "product.price_invalid"
    default_message = "Price must be a whole number of so'm, zero or more."


class ProductThresholdInvalid(ValidationFailed):
    code = "product.threshold_invalid"
    default_message = "Low stock threshold must be zero or more with at most three decimals."


class ProductShelfInvalid(ValidationFailed):
    code = "product.shelf_invalid"
    default_message = "Shelf location can be at most 64 characters."


class ProductCategoryNotFound(ValidationFailed):
    code = "product.category_not_found"
    default_message = "The chosen category does not exist."


class ProductAliasInvalid(ValidationFailed):
    code = "product.alias_invalid"
    default_message = "Aliases must be 1 to 200 characters, at most 50 per product."


class ProductFieldInvalid(ValidationFailed):
    code = "product.field_invalid"
    default_message = "This field cannot be empty."


class ProductBarcodeInvalid(ValidationFailed):
    code = "product.barcode_invalid"
    default_message = "Barcodes must be 1 to 64 printable characters without spaces, at most 50."


class ProductBarcodeTaken(Conflict):
    code = "product.barcode_taken"
    default_message = "This barcode is already on another product."


class BarcodeNotFound(NotFound):
    code = "barcode.not_found"
    default_message = "No product has this barcode."


class ProductPhotoInvalid(ValidationFailed):
    code = "product.photo_invalid"
    default_message = "The file must be a JPEG, PNG or WebP image."


class ProductPhotoTooLarge(ValidationFailed):
    code = "product.photo_too_large"
    status = 413
    default_message = "The photo can be at most 10 MB."


class ProductPhotoLimit(Conflict):
    code = "product.photo_limit"
    default_message = "A product can have at most 8 photos."


class ProductPhotoNotFound(NotFound):
    code = "product.photo_not_found"
    default_message = "Photo not found."


class ProductPhotoReorderMismatch(ValidationFailed):
    code = "product.photo_reorder_mismatch"
    default_message = "The order must list every photo of this product exactly once."


class ImportFileTooLarge(ValidationFailed):
    code = "import.too_large"
    status = 413
    default_message = "The import file can be at most 2 MB."


class ImportFinished(ValidationFailed):
    code = "import.checked"
    status = 200
    default_message = "The file was checked; nothing was saved."

    def __init__(self, report: dict, code: str | None = None, message: str | None = None) -> None:
        super().__init__(code=code, message=message)
        self.report = report


class ImportHasErrors(ImportFinished):
    code = "import.has_errors"
    status = 422
    default_message = "The file has errors; nothing was imported."


class CatalogCategoryNotFound(NotFound):
    code = "catalog.category_not_found"
    default_message = "Category not found."


class CatalogProductNotFound(NotFound):
    code = "catalog.product_not_found"
    default_message = "Product not found."


class CatalogCursorInvalid(ValidationFailed):
    code = "catalog.cursor_invalid"
    default_message = "The page cursor is invalid."


class CatalogTooManySearches(DomainError):
    code = "catalog.too_many_searches"
    status = 429
    default_message = "Too many searches. Try again in a minute."


class CatalogSearchQueryTooLong(ValidationFailed):
    code = "catalog.search_query_too_long"
    default_message = "The search text is too long."
