from app.core.errors import ValidationFailed


class ReportRangeInvalid(ValidationFailed):
    code = "report.range_invalid"
    default_message = "Pick a valid date range of at most 366 days with from not after to."


class ReportCursorInvalid(ValidationFailed):
    code = "report.cursor_invalid"
    default_message = "The page cursor is not valid."
