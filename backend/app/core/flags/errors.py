from app.core.errors import NotFound


class UnknownFlag(NotFound):
    code = "flags.unknown_key"
    default_message = "This feature flag does not exist."

    def __init__(self, key: str) -> None:
        super().__init__(fields={key: "unknown_key"})
