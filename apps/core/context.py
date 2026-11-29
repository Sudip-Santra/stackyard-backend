"""
Per-request context (request id, client IP, device, session reference).

Set by RequestContextMiddleware / token authentication and read by
`record_activity()`, so services never have to pass HTTP details around.
Uses contextvars, so it is safe under both WSGI threads and ASGI tasks.
"""

from contextvars import ContextVar
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class RequestContext:
    request_id: str = ""
    ip: str = ""
    device: str = ""
    session_ref: str = ""


_current: ContextVar[RequestContext] = ContextVar("request_context", default=RequestContext())


def get_context() -> RequestContext:
    return _current.get()


def set_context(ctx: RequestContext):
    return _current.set(ctx)


def reset_context(token) -> None:
    _current.reset(token)


def update_context(**changes) -> None:
    _current.set(replace(_current.get(), **changes))
