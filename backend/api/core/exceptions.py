"""Domain-level exceptions shared across STCL apps."""

from __future__ import annotations

from rest_framework.exceptions import APIException


class InvalidStateTransition(APIException):
    """Raised when a caller attempts an illegal ride state transition."""

    status_code = 409
    default_code = "invalid_state_transition"

    def __init__(self, current: str, target: str, allowed: list[str]) -> None:
        allowed_text = ", ".join(allowed) if allowed else "none (terminal state)"
        super().__init__(
            detail=(
                f"Cannot move ride from {current} to {target}. "
                f"Allowed from {current}: {allowed_text}."
            )
        )


def api_exception_handler(exc, context):
    """DRF's handler, with a plain-language message for a rate limit."""
    from rest_framework.exceptions import Throttled
    from rest_framework.views import exception_handler

    response = exception_handler(exc, context)
    if response is not None and isinstance(exc, Throttled):
        wait = f" in {int(exc.wait)} seconds" if exc.wait else " shortly"
        response.data = {"detail": f"Too many attempts. Please try again{wait}."}
    return response


def server_error(request, *args, **kwargs):
    """JSON in place of Django's HTML 500 page, carrying the request id.

    The id is what a person quotes when they report the failure; the same id is
    on the log line and the error report, so the three can be matched.
    """
    from django.http import JsonResponse

    from core.observability import current_request_id

    return JsonResponse(
        {
            "detail": "The STCL server had a problem. Please try again.",
            "request_id": current_request_id(),
        },
        status=500,
    )
