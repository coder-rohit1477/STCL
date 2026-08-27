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

# --- SOS lifecycle ---------------------------------------------------------
# Deliberately separate from the ride state machine: raising or resolving an SOS
# never moves a ride, and a ride reaching a terminal state never closes an SOS.
SOS_STATE_CHOICES = choices("sosStates")
SOS_TRIGGERED = "TRIGGERED"
SOS_ACKNOWLEDGED = "ACKNOWLEDGED"
SOS_RESOLVED = "RESOLVED"

SOS_TRANSITIONS: dict[str, list[str]] = contract()["sosTransitions"]
TERMINAL_SOS_STATES: list[str] = [
    state for state, targets in SOS_TRANSITIONS.items() if not targets
]
#: An SOS still needing attention — what the admin queue shows.
OPEN_SOS_STATES: list[str] = [
    state for state in SOS_TRANSITIONS if state not in TERMINAL_SOS_STATES
]

ALERT_CHANNEL_CHOICES = choices("alertChannels")
ALERT_CHANNEL_PUSH = "PUSH"
ALERT_CHANNEL_SMS = "SMS"
ALERT_CHANNEL_CALL = "CALL"


def can_transition_sos(current: str, target: str) -> bool:
    """True if `current -> target` is a legal SOS transition."""
    return target in SOS_TRANSITIONS.get(current, [])


def allowed_sos_transitions(current: str) -> list[str]:
    return list(SOS_TRANSITIONS.get(current, []))


# --- Notification kinds ----------------------------------------------------
NOTIFICATION_KIND_CHOICES = choices("notificationKinds")
NOTIFICATION_RIDE_UPDATE = "RIDE_UPDATE"
NOTIFICATION_PAYMENT = "PAYMENT"
NOTIFICATION_VERIFICATION = "VERIFICATION"
NOTIFICATION_SOS = "SOS"
NOTIFICATION_ANNOUNCEMENT = "ANNOUNCEMENT"

# --- Payment lifecycle -----------------------------------------------------
# Independent of the ride machine: a payment outcome never moves a ride.
PAYMENT_STATE_CHOICES = choices("paymentStates")
PAYMENT_PENDING = "PENDING"
PAYMENT_PAID = "PAID"
PAYMENT_FAILED = "FAILED"
PAYMENT_REFUNDED = "REFUNDED"

PAYMENT_TRANSITIONS: dict[str, list[str]] = contract()["paymentTransitions"]
TERMINAL_PAYMENT_STATES: list[str] = [
    state for state, targets in PAYMENT_TRANSITIONS.items() if not targets
]

PAYMENT_METHOD_CHOICES = choices("paymentMethods")
PAYMENT_METHOD_UPI = "UPI"
PAYMENT_METHOD_CARD = "CARD"
PAYMENT_METHOD_WALLET = "WALLET"
PAYMENT_METHOD_SUBSCRIPTION = "SUBSCRIPTION"


def can_transition_payment(current: str, target: str) -> bool:
    return target in PAYMENT_TRANSITIONS.get(current, [])


def allowed_payment_transitions(current: str) -> list[str]:
    return list(PAYMENT_TRANSITIONS.get(current, []))


# --- Subscription lifecycle ------------------------------------------------
SUBSCRIPTION_STATE_CHOICES = choices("subscriptionStates")
SUBSCRIPTION_PENDING = "PENDING"
SUBSCRIPTION_ACTIVE = "ACTIVE"
SUBSCRIPTION_EXPIRED = "EXPIRED"
SUBSCRIPTION_CANCELLED = "CANCELLED"

SUBSCRIPTION_TRANSITIONS: dict[str, list[str]] = contract()["subscriptionTransitions"]
TERMINAL_SUBSCRIPTION_STATES: list[str] = [
    state for state, targets in SUBSCRIPTION_TRANSITIONS.items() if not targets
]


def can_transition_subscription(current: str, target: str) -> bool:
    return target in SUBSCRIPTION_TRANSITIONS.get(current, [])


def allowed_subscription_transitions(current: str) -> list[str]:
    return list(SUBSCRIPTION_TRANSITIONS.get(current, []))


# --- Schedules and maps ----------------------------------------------------
WEEKDAY_CHOICES = choices("weekdays")
WEEKDAY_VALUES: list[str] = values("weekdays")

MAP_MODE_CHOICES = choices("mapModes")
MAP_MODE_GOOGLE_STATIC = "GOOGLE_STATIC"
MAP_MODE_CANVAS = "CANVAS"

# --- Document verification -------------------------------------------------
# Driver documents are reviewed by an admin. This machine is independent of the
# ride machine: verifying or rejecting a driver never moves a ride.
VERIFICATION_STATE_CHOICES = choices("verificationStates")
VERIFICATION_PENDING = "PENDING"
VERIFICATION_VERIFIED = "VERIFIED"
VERIFICATION_REJECTED = "REJECTED"

VERIFICATION_TRANSITIONS: dict[str, list[str]] = contract()["verificationTransitions"]
TERMINAL_VERIFICATION_STATES: list[str] = [
    state for state, targets in VERIFICATION_TRANSITIONS.items() if not targets
]


def can_transition_verification(current: str, target: str) -> bool:
    return target in VERIFICATION_TRANSITIONS.get(current, [])


def allowed_verification_transitions(current: str) -> list[str]:
    return list(VERIFICATION_TRANSITIONS.get(current, []))


# --- Complaints ------------------------------------------------------------
# Also independent of the ride machine: resolving a complaint never moves the
# ride it is about.
COMPLAINT_STATE_CHOICES = choices("complaintStates")
COMPLAINT_OPEN = "OPEN"
COMPLAINT_IN_REVIEW = "IN_REVIEW"
COMPLAINT_RESOLVED = "RESOLVED"
COMPLAINT_DISMISSED = "DISMISSED"

COMPLAINT_TRANSITIONS: dict[str, list[str]] = contract()["complaintTransitions"]
TERMINAL_COMPLAINT_STATES: list[str] = [
    state for state, targets in COMPLAINT_TRANSITIONS.items() if not targets
]
#: A complaint still needing attention — what the admin queue shows.
OPEN_COMPLAINT_STATES: list[str] = [
    state for state in COMPLAINT_TRANSITIONS if state not in TERMINAL_COMPLAINT_STATES
]


def can_transition_complaint(current: str, target: str) -> bool:
    return target in COMPLAINT_TRANSITIONS.get(current, [])


def allowed_complaint_transitions(current: str) -> list[str]:
    return list(COMPLAINT_TRANSITIONS.get(current, []))


def can_transition(current: str, target: str) -> bool:
    """True if `current -> target` is a legal ride state transition."""
    return target in RIDE_TRANSITIONS.get(current, [])


def allowed_transitions(current: str) -> list[str]:
    return list(RIDE_TRANSITIONS.get(current, []))
