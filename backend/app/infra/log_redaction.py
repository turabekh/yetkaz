import logging
import re

REDACTED = "[redacted]"
BOT_URL_TOKEN = re.compile(r"bot\d+:[\w-]{20,}")


def redact(text: str, secrets: tuple[str, ...]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    return BOT_URL_TOKEN.sub(f"bot{REDACTED}", text)


class TokenRedactionFilter(logging.Filter):
    def __init__(self, secrets: tuple[str, ...]) -> None:
        super().__init__()
        self.secrets = tuple(s for s in secrets if s)
        self.formatter = logging.Formatter()

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage(), self.secrets)
        record.args = None
        if record.exc_info:
            record.exc_text = redact(self.formatter.formatException(record.exc_info), self.secrets)
            record.exc_info = None
        if record.stack_info:
            record.stack_info = redact(record.stack_info, self.secrets)
        return True


def install_token_redaction(
    secrets: tuple[str, ...], loggers: tuple[str, ...] = ("",)
) -> TokenRedactionFilter:
    redaction = TokenRedactionFilter(secrets)
    root = logging.getLogger()
    if "" in loggers and not root.handlers:
        root.addHandler(logging.StreamHandler())
    for name in loggers:
        for handler in logging.getLogger(name).handlers:
            handler.addFilter(redaction)
    return redaction
