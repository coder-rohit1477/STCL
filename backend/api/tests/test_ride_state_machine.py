"""The Ride entity must refuse illegal state transitions."""

from __future__ import annotations

import pytest

from core import domain
from core.exceptions import InvalidStateTransition


def test_ride_starts_as_requested(ride):
    assert ride.state == domain.RIDE_REQUESTED
    assert not ride.is_terminal


def test_happy_path_to_completion(ride):
    for target in (
        domain.RIDE_ACCEPTED,
        domain.RIDE_DRIVER_ARRIVING,
        domain.RIDE_IN_PROGRESS,
        domain.RIDE_COMPLETED,
    ):
        ride.transition_to(target)
        assert ride.state == target

    ride.refresh_from_db()
    assert ride.state == domain.RIDE_COMPLETED
    assert ride.is_terminal
    assert ride.accepted_at is not None
    assert ride.started_at is not None
    assert ride.completed_at is not None


def test_cannot_skip_states(ride):
    with pytest.raises(InvalidStateTransition):
        ride.transition_to(domain.RIDE_IN_PROGRESS)
    ride.refresh_from_db()
    assert ride.state == domain.RIDE_REQUESTED, "illegal transition must not persist"


def test_cannot_leave_a_terminal_state(ride):
    ride.transition_to(domain.RIDE_CANCELLED, reason="Student changed plans")
    assert ride.state == domain.RIDE_CANCELLED
    assert ride.cancellation_reason == "Student changed plans"

    with pytest.raises(InvalidStateTransition):
        ride.transition_to(domain.RIDE_ACCEPTED)


def test_in_progress_ride_cannot_be_cancelled(ride):
    ride.transition_to(domain.RIDE_ACCEPTED)
    ride.transition_to(domain.RIDE_DRIVER_ARRIVING)
    ride.transition_to(domain.RIDE_IN_PROGRESS)

    with pytest.raises(InvalidStateTransition):
        ride.transition_to(domain.RIDE_CANCELLED)


def test_unknown_state_rejected(ride):
    from django.core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        ride.transition_to("TELEPORTED")
