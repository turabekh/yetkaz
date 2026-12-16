from app.core.errors import NotFound, ValidationFailed


class BrandInvalid(ValidationFailed):
    code = "brand.invalid"
    default_message = "Some branding values are not valid."


class BrandLogoInvalid(ValidationFailed):
    code = "brand.logo_invalid"
    default_message = "The file must be a JPEG, PNG or WebP image."


class BrandLogoTooLarge(ValidationFailed):
    code = "brand.logo_too_large"
    status = 413
    default_message = "The logo can be at most 2 MB."


class BrandLogoNotFound(NotFound):
    code = "brand.logo_not_found"
    default_message = "This shop has no logo."
