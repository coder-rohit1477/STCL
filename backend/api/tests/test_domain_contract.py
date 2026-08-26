"""The shared contract is the single source of truth — guard its shape."""

from __future__ import annotations

import pytest

from core import domain


def test_all_four_roles_present():
    assert set(domain.values("roles")) == {"STUDENT", "DRIVER", "ADMIN", "GUARDIAN"}


def test_ride_states_match_srs():
    assert domain.values("rideStates") == [
        "REQUESTED",
        "ACCEPTED",
        "DRIVER_ARRIVING",
        "IN_PROGRESS",
        "COMPLETED",
        "CANCELLED",
    ]


def test_every_ride_state_has_a_transition_entry():
    for state in domain.values("rideStates"):
        assert state in domain.RIDE_TRANSITIONS, f"{state} missing from rideTransitions"


def test_transition_targets_are_known_states():
    known = set(domain.values("rideStates"))
    for source, targets in domain.RIDE_TRANSITIONS.items():
        assert set(targets) <= known, f"{source} points at an unknown state"


def test_terminal_states_have_no_outgoing_transitions():
    for state in domain.TERMINAL_RIDE_STATES:
        assert domain.RIDE_TRANSITIONS[state] == []


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("REQUESTED", "ACCEPTED"),
        ("REQUESTED", "CANCELLED"),
        ("ACCEPTED", "DRIVER_ARRIVING"),
        ("DRIVER_ARRIVING", "IN_PROGRESS"),
        ("IN_PROGRESS", "COMPLETED"),
    ],
)
def test_legal_transitions(source, target):
    assert domain.can_transition(source, target)


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("REQUESTED", "IN_PROGRESS"),
        ("REQUESTED", "COMPLETED"),
        ("COMPLETED", "REQUESTED"),
        ("CANCELLED", "ACCEPTED"),
        ("IN_PROGRESS", "CANCELLED"),
        ("IN_PROGRESS", "ACCEPTED"),
    ],
)
def test_illegal_transitions_rejected(source, target):
    assert not domain.can_transition(source, target)
