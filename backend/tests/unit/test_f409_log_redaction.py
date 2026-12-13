import logging
import sys

from uvicorn.logging import AccessFormatter

from app.infra.log_redaction import TokenRedactionFilter

TOKEN = "123456789:" + "A" * 35
ACCESS_FORMAT = '%(client_addr)s - "%(request_line)s" %(status_code)s'
ACCESS_MESSAGE = '%s - "%s %s HTTP/%s" %d'


def access_record(path: str) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        ACCESS_MESSAGE,
        ("203.0.113.7:0", "GET", path, "1.1", 200),
        None,
    )


def render_access(record: logging.LogRecord) -> str:
    return AccessFormatter(fmt=ACCESS_FORMAT, use_colors=False).format(record)


def test_access_log_line_without_secrets_keeps_its_arguments_and_formats() -> None:
    record = access_record("/api/health")
    assert TokenRedactionFilter((TOKEN,)).filter(record) is True
    assert record.args == ("203.0.113.7:0", "GET", "/api/health", "1.1", 200)
    assert render_access(record) == '203.0.113.7:0 - "GET /api/health HTTP/1.1" 200 OK'


def test_access_log_line_with_a_token_in_the_path_is_redacted_and_still_formats() -> None:
    record = access_record(f"/api/x?token={TOKEN}")
    TokenRedactionFilter((TOKEN,)).filter(record)
    rendered = render_access(record)
    assert TOKEN not in rendered
    assert "[redacted]" in rendered
    assert rendered.endswith(" 200 OK")


def test_unknown_bot_token_split_between_template_and_argument_is_redacted() -> None:
    record = logging.LogRecord(
        "aiogram", logging.WARNING, __file__, 1, "calling /bot%s/getMe", (TOKEN,), None
    )
    TokenRedactionFilter(()).filter(record)
    assert TOKEN not in record.getMessage()
    assert "bot[redacted]" in record.getMessage()


def test_mapping_arguments_are_redacted() -> None:
    record = logging.LogRecord(
        "app", logging.INFO, __file__, 1, "value %(secret)s for %(name)s", None, None
    )
    record.args = {"secret": TOKEN, "name": "bot"}
    TokenRedactionFilter((TOKEN,)).filter(record)
    assert record.getMessage() == "value [redacted] for bot"


def test_split_bot_token_falls_back_to_a_preformatted_message_without_arguments() -> None:
    record = logging.LogRecord(
        "aiogram", logging.WARNING, __file__, 1, "calling /bot%s/getMe", (TOKEN,), None
    )
    TokenRedactionFilter(()).filter(record)
    assert record.args is None
    assert record.msg == "calling /bot[redacted]/getMe"


def test_secret_shown_only_through_repr_is_redacted() -> None:
    record = logging.LogRecord("app", logging.INFO, __file__, 1, "got %r", ({"k": TOKEN},), None)
    TokenRedactionFilter((TOKEN,)).filter(record)
    assert TOKEN not in record.getMessage()


def test_records_that_cannot_be_formatted_never_raise_and_show_no_arguments() -> None:
    class Explosive:
        def __str__(self) -> str:
            raise RuntimeError(TOKEN)

    redaction = TokenRedactionFilter((TOKEN,))
    mismatched = logging.LogRecord("app", logging.INFO, __file__, 1, "req %s %s", ("a",), None)
    wrong_type = logging.LogRecord("app", logging.INFO, __file__, 1, "req %d", (TOKEN,), None)
    explosive = logging.LogRecord("app", logging.INFO, __file__, 1, "req %s", (Explosive(),), None)
    for record in (mismatched, wrong_type, explosive):
        assert redaction.filter(record) is True
        assert record.args is None
        assert TOKEN not in logging.Formatter().format(record)


def test_traceback_text_is_redacted() -> None:
    try:
        raise RuntimeError(f"failed with {TOKEN}")
    except RuntimeError:
        record = logging.LogRecord("app", logging.ERROR, __file__, 1, "boom", None, sys.exc_info())
    TokenRedactionFilter((TOKEN,)).filter(record)
    rendered = logging.Formatter().format(record)
    assert TOKEN not in rendered
    assert "[redacted]" in rendered
