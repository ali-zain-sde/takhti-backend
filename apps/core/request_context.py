from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RequestContext:
    request_id: str
    ip_address: str | None = None
    user_agent: str = ""


_current_request: ContextVar[RequestContext | None] = ContextVar("current_request", default=None)


def current_request_context() -> RequestContext | None:
    return _current_request.get()


@contextmanager
def request_context(context: RequestContext) -> Iterator[RequestContext]:
    token = _current_request.set(context)
    try:
        yield context
    finally:
        _current_request.reset(token)
