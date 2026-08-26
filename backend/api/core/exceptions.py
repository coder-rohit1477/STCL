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
