"""Complaint handling.

The SRS requires that a user can report an issue and an administrator work it to
a resolution. The lifecycle is OPEN -> IN_REVIEW -> RESOLVED (or DISMISSED), and
the invariant that matters most is at the bottom of this file: **a complaint
never moves the ride it is about.**
"""

from __future__ import annotations

import pytest

from core import domain
from engagement.models import Complaint
from rides.models import Ride

COMPLAINTS = "/api/v1/complaints/"
ADMIN_COMPLAINTS = "/api/v1/admin/complaints/"


def _state_url(complaint) -> str:
    return f"{ADMIN_COMPLAINTS}{complaint.public_id}/state/"


# ----------------------------------------------------------------- raising


def test_a_student_files_a_complaint_about_their_ride(api, student, completed_ride):
    api.login_as(student)

    response = api.post(
        COMPLAINTS,
        {
            "subject": "Driver took a long detour",
            "description": "We went the long way round.",
            "ride_id": str(completed_ride.public_id),
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["state"] == "OPEN"
    assert body["ride_id"] == str(completed_ride.public_id)
    assert body["raised_by_name"] == student.full_name
    assert body["admin_response"] == ""


def test_a_complaint_can_be_filed_without_a_ride(api, student):
    api.login_as(student)

    response = api.post(
        COMPLAINTS,
        {"subject": "The app logged me out", "description": "Three times today."},
    )

    assert response.status_code == 201
    assert response.json()["ride_id"] is None


def test_a_driver_can_also_complain(api, verified_online_driver, accepted_ride):
    api.login_as(verified_online_driver)

    response = api.post(
        COMPLAINTS,
        {
            "subject": "Student was not at the pickup point",
            "description": "Waited fifteen minutes.",
            "ride_id": str(accepted_ride.public_id),
        },
    )

    assert response.status_code == 201
    assert response.json()["raised_by_role"] == "DRIVER"


def test_a_student_cannot_attach_a_complaint_to_someone_elses_ride(
    api, other_student, completed_ride
):
    """404, not 403 — a stranger should not learn that the ride exists."""
    api.login_as(other_student)

    response = api.post(
        COMPLAINTS,
        {
            "subject": "Prying",
            "description": "Not my ride.",
            "ride_id": str(completed_ride.public_id),
        },
    )

    assert response.status_code == 404
    assert Complaint.objects.count() == 0


def test_a_complaint_starts_open_whatever_the_client_sends(api, student):
    api.login_as(student)

    response = api.post(
        COMPLAINTS,
        {"subject": "X", "description": "Y", "state": "RESOLVED"},
    )

    assert response.json()["state"] == "OPEN"


def test_subject_and_description_are_required(api, student):
    api.login_as(student)

    assert api.post(COMPLAINTS, {"subject": "Only a subject"}).status_code == 400
    assert api.post(COMPLAINTS, {"description": "Only a body"}).status_code == 400


# -------------------------------------------------------------- who sees what


def test_a_student_sees_only_their_own_complaints(api, api_factory, student, other_student):
    api.login_as(student).post(COMPLAINTS, {"subject": "Mine", "description": "."})
    other = api_factory().login_as(other_student)
    other.post(COMPLAINTS, {"subject": "Theirs", "description": "."})

    assert [row["subject"] for row in api.get(COMPLAINTS).json()] == ["Mine"]
    assert [row["subject"] for row in other.get(COMPLAINTS).json()] == ["Theirs"]


def test_an_admin_sees_every_complaint(admin_api, api, api_factory, student, other_student):
    api.login_as(student).post(COMPLAINTS, {"subject": "Mine", "description": "."})
    api_factory().login_as(other_student).post(
        COMPLAINTS, {"subject": "Theirs", "description": "."}
    )

    assert len(admin_api.get(ADMIN_COMPLAINTS).json()) == 2


def test_a_student_cannot_read_another_students_complaint(api, api_factory, student, other_student):
    filed = api.login_as(student).post(COMPLAINTS, {"subject": "Mine", "description": "."}).json()

    nosy = api_factory().login_as(other_student)
    assert nosy.get(f"{COMPLAINTS}{filed['id']}/").status_code == 404


def test_a_student_cannot_reach_the_admin_complaint_queue(api, student, complaint):
    assert api.login_as(student).get(ADMIN_COMPLAINTS).status_code == 403


def test_a_student_cannot_move_their_own_complaint(api, student, complaint):
    api.login_as(student)

    response = api.post(_state_url(complaint), {"state": "RESOLVED", "response": "Fine now."})

    assert response.status_code == 403
    complaint.refresh_from_db()
    assert complaint.state == "OPEN"


# ------------------------------------------------------------ the admin flow


def test_the_admin_moves_a_complaint_through_its_lifecycle(admin_api, api, student, complaint):
    in_review = admin_api.post(_state_url(complaint), {"state": "IN_REVIEW"})
    assert in_review.status_code == 200
    assert in_review.json()["state"] == "IN_REVIEW"
    assert in_review.json()["is_open"] is True

    resolved = admin_api.post(
        _state_url(complaint),
        {"state": "RESOLVED", "response": "We have spoken to the driver."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["state"] == "RESOLVED"
    assert resolved.json()["is_open"] is False
    assert resolved.json()["admin_response"] == "We have spoken to the driver."
    assert resolved.json()["resolved_at"]

    # The student sees the response on their own copy.
    mine = api.login_as(student).get(f"{COMPLAINTS}{complaint.public_id}/").json()
    assert mine["admin_response"] == "We have spoken to the driver."


def test_the_admin_who_handled_it_is_recorded(admin_api, admin_user, complaint):
    body = admin_api.post(_state_url(complaint), {"state": "RESOLVED", "response": "Done."}).json()

    assert body["handled_by_name"] == admin_user.full_name


def test_a_complaint_can_be_resolved_straight_from_open(admin_api, complaint):
    response = admin_api.post(
        _state_url(complaint), {"state": "RESOLVED", "response": "Nothing to fix."}
    )

    assert response.status_code == 200
    assert response.json()["state"] == "RESOLVED"


def test_a_complaint_can_be_dismissed(admin_api, complaint):
    response = admin_api.post(
        _state_url(complaint), {"state": "DISMISSED", "response": "Not a platform issue."}
    )

    assert response.status_code == 200
    assert response.json()["state"] == "DISMISSED"
    assert response.json()["is_open"] is False


def test_closing_a_complaint_requires_a_response(admin_api, complaint):
    """ "RESOLVED" with no explanation tells the student nothing."""
    assert admin_api.post(_state_url(complaint), {"state": "RESOLVED"}).status_code == 400
    assert (
        admin_api.post(_state_url(complaint), {"state": "DISMISSED", "response": ""}).status_code
        == 400
    )

    complaint.refresh_from_db()
    assert complaint.state == "OPEN"


def test_moving_to_in_review_does_not_require_a_response(admin_api, complaint):
    assert admin_api.post(_state_url(complaint), {"state": "IN_REVIEW"}).status_code == 200


def test_a_resolved_complaint_cannot_be_moved_again(admin_api, complaint):
    admin_api.post(_state_url(complaint), {"state": "RESOLVED", "response": "Done."})

    again = admin_api.post(_state_url(complaint), {"state": "IN_REVIEW"})

    assert again.status_code == 400
    complaint.refresh_from_db()
    assert complaint.state == "RESOLVED"


def test_a_complaint_cannot_be_reopened(admin_api, complaint):
    """OPEN is not offered as a target — nothing reopens a complaint in this phase."""
    admin_api.post(_state_url(complaint), {"state": "RESOLVED", "response": "Done."})

    assert admin_api.post(_state_url(complaint), {"state": "OPEN"}).status_code == 400


def test_an_unknown_state_is_refused(admin_api, complaint):
    assert admin_api.post(_state_url(complaint), {"state": "BANANA"}).status_code == 400


def test_an_unknown_complaint_is_404(admin_api):
    path = f"{ADMIN_COMPLAINTS}00000000-0000-0000-0000-000000000000/state/"

    assert admin_api.post(path, {"state": "IN_REVIEW"}).status_code == 404


# ---------------------------------------------------------------- filtering


def test_the_queue_can_be_filtered_by_state(admin_api, api, student, complaint):
    api.login_as(student).post(COMPLAINTS, {"subject": "Second", "description": "."})
    admin_api.post(_state_url(complaint), {"state": "IN_REVIEW"})

    assert len(admin_api.get(f"{ADMIN_COMPLAINTS}?state=OPEN").json()) == 1
    assert len(admin_api.get(f"{ADMIN_COMPLAINTS}?state=IN_REVIEW").json()) == 1
    assert admin_api.get(f"{ADMIN_COMPLAINTS}?state=RESOLVED").json() == []


def test_open_only_spans_both_unresolved_states(admin_api, api, student, complaint):
    api.login_as(student).post(COMPLAINTS, {"subject": "Second", "description": "."})
    admin_api.post(_state_url(complaint), {"state": "IN_REVIEW"})

    rows = admin_api.get(f"{ADMIN_COMPLAINTS}?state=OPEN_ONLY").json()

    assert {row["state"] for row in rows} == {"OPEN", "IN_REVIEW"}


def test_open_only_excludes_closed_complaints(admin_api, complaint):
    admin_api.post(_state_url(complaint), {"state": "RESOLVED", "response": "Done."})

    assert admin_api.get(f"{ADMIN_COMPLAINTS}?state=OPEN_ONLY").json() == []


# ------------------------------------------------ notifications and context


def test_filing_a_complaint_notifies_every_admin(api, student, admin_user):
    from engagement.models import Notification

    api.login_as(student).post(COMPLAINTS, {"subject": "Something", "description": "."})

    assert Notification.objects.filter(recipient=admin_user, title="New complaint").exists()


def test_resolving_a_complaint_notifies_the_student(admin_api, student, complaint):
    from engagement.models import Notification

    admin_api.post(_state_url(complaint), {"state": "RESOLVED", "response": "Sorted."})

    assert Notification.objects.filter(recipient=student, body="Sorted.").exists()


def test_a_complaint_carries_its_ride_context_for_the_admin(admin_api, complaint):
    row = admin_api.get(ADMIN_COMPLAINTS).json()[0]

    assert row["ride_summary"] == (
        f"{complaint.ride.pickup_address} → {complaint.ride.dropoff_address}"
    )
    assert row["ride_state"] == "COMPLETED"
    assert row["reference"] == str(complaint.public_id).split("-")[0].upper()


# ------------------------------------------------------------- the invariant


def test_a_complaint_never_moves_the_ride_it_is_about(admin_api, complaint):
    """The complaint machine is independent of the ride machine."""
    before = Ride.objects.get(pk=complaint.ride_id)

    admin_api.post(_state_url(complaint), {"state": "IN_REVIEW"})
    admin_api.post(_state_url(complaint), {"state": "RESOLVED", "response": "Done."})

    after = Ride.objects.get(pk=complaint.ride_id)
    assert after.state == before.state == "COMPLETED"
    assert after.updated_at == before.updated_at
    assert after.completed_at == before.completed_at


def test_dismissing_a_complaint_about_a_cancelled_ride_leaves_it_cancelled(
    admin_api, api, student, requested_ride
):
    api.login_as(student).post(
        f"/api/v1/rides/{requested_ride.public_id}/cancel/", {"reason": "Changed my mind."}
    )
    filed = api.post(
        COMPLAINTS,
        {
            "subject": "Charged for a cancelled ride",
            "description": ".",
            "ride_id": str(requested_ride.public_id),
        },
    ).json()

    admin_api.post(
        f"{ADMIN_COMPLAINTS}{filed['id']}/state/",
        {"state": "DISMISSED", "response": "No charge was made."},
    )

    requested_ride.refresh_from_db()
    assert requested_ride.state == "CANCELLED"


# ------------------------------------------------- the state machine itself


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("OPEN", "IN_REVIEW"),
        ("OPEN", "RESOLVED"),
        ("OPEN", "DISMISSED"),
        ("IN_REVIEW", "RESOLVED"),
        ("IN_REVIEW", "DISMISSED"),
    ],
)
def test_legal_complaint_transitions(source, target):
    assert domain.can_transition_complaint(source, target)


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("RESOLVED", "OPEN"),
        ("RESOLVED", "IN_REVIEW"),
        ("DISMISSED", "OPEN"),
        ("IN_REVIEW", "OPEN"),
    ],
)
def test_illegal_complaint_transitions_rejected(source, target):
    assert not domain.can_transition_complaint(source, target)


def test_every_complaint_state_has_a_transition_entry():
    for state in domain.values("complaintStates"):
        assert state in domain.COMPLAINT_TRANSITIONS


def test_terminal_complaint_states_have_no_way_out():
    assert set(domain.TERMINAL_COMPLAINT_STATES) == {"RESOLVED", "DISMISSED"}
    assert set(domain.OPEN_COMPLAINT_STATES) == {"OPEN", "IN_REVIEW"}


def test_an_illegal_transition_raises_rather_than_persisting(db, complaint):
    from core.exceptions import InvalidStateTransition

    complaint.transition_to("RESOLVED", response="Done.")

    with pytest.raises(InvalidStateTransition):
        complaint.transition_to("IN_REVIEW")

    complaint.refresh_from_db()
    assert complaint.state == "RESOLVED"
