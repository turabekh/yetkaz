from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

http_request_active: ContextVar[bool] = ContextVar("http_request_active", default=False)


class StoreNotBound(RuntimeError):
    def __init__(self, where: str) -> None:
        super().__init__(
            f"{where} was called inside an HTTP request without the request's store; "
            "bind the store or pass store_id instead of falling back to the default shop"
        )


def forbid_default_store(where: str) -> None:
    if http_request_active.get():
        raise StoreNotBound(where)


@contextmanager
def http_request() -> Iterator[None]:
    token = http_request_active.set(True)
    try:
        yield
    finally:
        http_request_active.reset(token)
