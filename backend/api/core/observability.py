"""Request IDs, one access-log line per request, and the log formats.

Every request gets an id. It is returned in the `X-Request-ID` response header,
stamped on every log line written while the request runs, and attached to
error reports, so one user's "it failed" can be followed through the logs.

An id arriving from upstream (a proxy, or a client retrying) is kept when it
looks like an id, so a trace survives hops; anything else is replaced rather
than written into logs verbatim.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import time
import uuid
from datetime import UTC, datetime

REQUEST_ID_HEADER = "X-Request-ID"
_INCOMING_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

_request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

access_logger = logging.getLogger("stcl.access")

# Platform health probes arrive every few seconds; at INFO they would drown the
# lines worth reading. They are still logged at DEBUG.
_QUIET_PATHS = frozenset({"/api/v1/health/"})


def current_request_id() -> str:
    """The id of the request being served, or "-" outside one."""
    return _request_id.get()


def _resolve_request_id(incoming: str | None) -> str:
    if incoming and _INCOMING_ID.match(incoming):
        return incoming
    return uuid.uuid4().hex


class RequestContextMiddleware:
    """Assigns the request id and writes the access log line.

    Placed first in MIDDLEWARE so the id exists before anything else can log,
    and so the timing covers the whole stack.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = _resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        token = _request_id.set(request_id)
        request.request_id = request_id
        _tag_error_reports(request_id)
        started = time.perf_counter()
        try:
            response = self.get_response(request)
        finally:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        try:
            response[REQUEST_ID_HEADER] = request_id
            self._log(request, response, elapsed_ms)
        finally:
            _request_id.reset(token)
        return response

    @staticmethod
    def _log(request, response, elapsed_ms: float) -> None:
        # JWT authentication happens inside the DRF view, and DRF copies the
        # user it authenticated back onto this request, so it is set by now.
        user = getattr(request, "user", None)
        user_id = getattr(user, "pk", None) if getattr(user, "is_authenticated", False) else None

        level = logging.DEBUG if request.path in _QUIET_PATHS else logging.INFO
        if response.status_code >= 500:
            level = logging.ERROR
        access_logger.log(
            level,
            "%s %s %s %.1fms",
            request.method,
            request.path,
            response.status_code,
            elapsed_ms,
            extra={
                "http": {
                    "method": request.method,
                    "path": request.path,
                    "status": response.status_code,
                    "duration_ms": elapsed_ms,
                },
                "user_id": user_id,
            },
        )


def _tag_error_reports(request_id: str) -> None:
    """Put the request id on error reports, when error reporting is on."""
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover - sentry-sdk is a hard dependency
        return
    sentry_sdk.set_tag("request_id", request_id)


class RequestIDFilter(logging.Filter):
    """Stamps every record with the current request id."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = current_request_id()
        return True


# Attributes every LogRecord has; anything else on a record came from `extra=`.
_STANDARD_ATTRS = frozenset(
    vars(logging.LogRecord("", 0, "", 0, "", None, None)).keys()
    | {"message", "asctime", "request_id", "taskName"}
)


class JSONFormatter(logging.Formatter):
    """One JSON object per line: what log platforms index without a parser."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)
