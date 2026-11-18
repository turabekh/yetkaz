from app.core.errors import NotFound


class DevPageUnavailable(NotFound):
    code = "dev.unavailable"
    default_message = "The developer page is not available."


class KitFileTooLarge(Exception):
    def __init__(self, relative: str) -> None:
        self.relative = relative
        super().__init__(relative)
