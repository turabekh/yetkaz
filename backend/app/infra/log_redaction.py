import logging
import re

REDACTED = "[redacted]"
UNFORMATTABLE = "log record could not be formatted"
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

    def redact_argument(self, value: object) -> object:
        text = str(value)
        cleaned = redact(text, self.secrets)
        return value if cleaned == text else cleaned

    def redact_message(self, record: logging.LogRecord) -> None:
        try:
            rendered = record.getMessage()
        except Exception:
            record.msg = UNFORMATTABLE
            record.args = None
            return
        cleaned = redact(rendered, self.secrets)
        if cleaned == rendered:
            return
        original = (record.msg, record.args)
        try:
            record.msg = redact(str(record.msg), self.secrets)
            if isinstance(record.args, dict):
                record.args = {k: self.redact_argument(v) for k, v in record.args.items()}
            elif record.args:
                record.args = tuple(self.redact_argument(v) for v in record.args)
            kept = record.getMessage()
            if redact(kept, self.secrets) == kept:
                return
        except Exception:
            record.msg, record.args = original
        record.msg = cleaned
        record.args = None

    def filter(self, record: logging.LogRecord) -> bool:
        self.redact_message(record)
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
