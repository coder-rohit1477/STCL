"""Loads the canonical STCL domain contract shared across all three apps.

The contract lives at packages/shared/domain.json. Reading it here (rather than
re-declaring the enums in Python) guarantees the backend, the Flutter app and the
React admin panel can never disagree about role names or ride states.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_CONTRACT_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent / "packages" / "shared" / "domain.json"
)


@lru_cache(maxsize=1)
def contract() -> dict:
    """Parsed domain.json. Cached — the contract is static at runtime."""
    return json.loads(_CONTRACT_PATH.read_text())


def choices(key: str) -> list[tuple[str, str]]:
    """Django `choices` tuples for a {value,label} group in the contract."""
    return [(entry["value"], entry["label"]) for entry in contract()[key]]


def values(key: str) -> list[str]:
    return [entry["value"] for entry in contract()[key]]


# --- Roles -----------------------------------------------------------------
ROLE_CHOICES = choices("roles")
ROLE_STUDENT = "STUDENT"
ROLE_DRIVER = "DRIVER"
ROLE_ADMIN = "ADMIN"
ROLE_GUARDIAN = "GUARDIAN"

# --- Ride state machine ----------------------------------------------------
RIDE_STATE_CHOICES = choices("rideStates")
RIDE_REQUESTED = "REQUESTED"
RIDE_ACCEPTED = "ACCEPTED"
RIDE_DRIVER_ARRIVING = "DRIVER_ARRIVING"
RIDE_IN_PROGRESS = "IN_PROGRESS"
RIDE_COMPLETED = "COMPLETED"
RIDE_CANCELLED = "CANCELLED"

RIDE_TRANSITIONS: dict[str, list[str]] = contract()["rideTransitions"]
TERMINAL_RIDE_STATES: list[str] = [
    entry["value"] for entry in contract()["rideStates"] if entry["terminal"]
]

# --- Booking types ---------------------------------------------------------
RIDE_TYPE_CHOICES = choices("rideTypes")
RIDE_TYPE_NOW = "NOW"
RIDE_TYPE_SCHEDULED = "SCHEDULED"
RIDE_TYPE_SUBSCRIPTION = "SUBSCRIPTION"

# --- Other enum groups -----------------------------------------------------
VERIFICATION_STATE_CHOICES = choices("verificationStates")
PAYMENT_STATE_CHOICES = choices("paymentStates")
PAYMENT_METHOD_CHOICES = choices("paymentMethods")
SUBSCRIPTION_STATE_CHOICES = choices("subscriptionStates")
NOTIFICATION_KIND_CHOICES = choices("notificationKinds")
SOS_STATE_CHOICES = choices("sosStates")
COMPLAINT_STATE_CHOICES = choices("complaintStates")


def can_transition(current: str, target: str) -> bool:
    """True if `current -> target` is a legal ride state transition."""
    return target in RIDE_TRANSITIONS.get(current, [])


def allowed_transitions(current: str) -> list[str]:
    return list(RIDE_TRANSITIONS.get(current, []))
