from app.core.errors import ValidationFailed


class InvalidCursor(ValidationFailed):
    code = "audit.invalid_cursor"
    default_message = "The page cursor is not valid."

    def __init__(self) -> None:
        super().__init__(fields={"cursor": "invalid"})


class InvalidDateRange(ValidationFailed):
    code = "audit.invalid_date_range"
    default_message = "The start date is after the end date."

    def __init__(self) -> None:
        super().__init__(fields={"date_from": "after_date_to"})
