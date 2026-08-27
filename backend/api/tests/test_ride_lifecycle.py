"""The ride lifecycle: every transition, every refusal, and cancellation.

The state machine is the authority. These tests drive it through the API so the
guarantees hold for a real client, not just for direct service calls.
"""

from __future__ import annotations

import pytest

from core import domain
from rides.models import Ride


def arriving(ride: Ride) -> str:
    return f"/api/v1/driver/rides/{ride.public_id}/arriving/"


def arrived(ride: Ride) -> str:
    return f"/api/v1/driver/rides/{ride.public_id}/arrived/"


def start(ride: Ride) -> str:
    return f"/api/v1/driver/rides/{ride.public_id}/start/"


def complete(ride: Ride) -> str:
    return f"/api/v1/driver/rides/{ride.public_id}/complete/"


def cancel(ride: Ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/cancel/"


ACTIONS = {
    domain.RIDE_DRIVER_ARRIVING: arriving,
    domain.RIDE_IN_PROGRESS: start,
    domain.RIDE_COMPLETED: complete,
}


# ------------------------------------------------------- the full lifecycle


def test_full_lifecycle_through_the_api(api, student, verified_online_driver, accepted_ride):
    """REQUESTED -> ACCEPTED -> DRIVER_ARRIVING -> IN_PROGRESS -> COMPLETED."""
    api.login_as(verified_online_driver)

    assert api.post(arriving(accepted_ride)).json()["state"] == domain.RIDE_DRIVER_ARRIVING
    assert api.post(arrived(accepted_ride)).status_code == 200
    assert api.post(start(accepted_ride)).json()["state"] == domain.RIDE_IN_PROGRESS
    assert api.post(complete(accepted_ride)).json()["state"] == domain.RIDE_COMPLETED

    ride = Ride.objects.get(pk=accepted_ride.pk)
    assert ride.state == domain.RIDE_COMPLETED
    assert ride.is_terminal


def test_every_transition_stamps_its_timestamp(api, verified_online_driver, accepted_ride):
    api.login_as(verified_online_driver)
    ride = Ride.objects.get(pk=accepted_ride.pk)
    assert ride.accepted_at is not None
    assert ride.arriving_at is None

    api.post(arriving(accepted_ride))
    ride.refresh_from_db()
    assert ride.arriving_at is not None
    assert ride.arrived_at is None

    api.post(arrived(accepted_ride))
    ride.refresh_from_db()
    assert ride.arrived_at is not None
    assert ride.started_at is None

    api.post(start(accepted_ride))
    ride.refresh_from_db()
    assert ride.started_at is not None
    assert ride.completed_at is None

    api.post(complete(accepted_ride))
    ride.refresh_from_db()
    assert ride.completed_at is not None
    assert ride.cancelled_at is None


def test_timestamps_are_monotonic(api, verified_online_driver, accepted_ride):
    api.login_as(verified_online_driver)
    for url in (arriving, arrived, start, complete):
        api.post(url(accepted_ride))

    ride = Ride.objects.get(pk=accepted_ride.pk)
    stamps = [
        ride.created_at,
        ride.accepted_at,
        ride.arriving_at,
        ride.arrived_at,
        ride.started_at,
        ride.completed_at,
    ]
    assert stamps == sorted(stamps), "lifecycle timestamps must not go backwards"


def test_state_labels_and_next_states_are_exposed(api, verified_online_driver, arriving_ride):
    body = api.login_as(verified_online_driver).post(arrived(arriving_ride)).json()
    assert body["state"] == domain.RIDE_DRIVER_ARRIVING
    assert body["state_label"] == "Driver arriving"
    assert body["has_arrived"] is True
    assert body["is_trackable"] is True
    assert body["allowed_transitions"] == ["IN_PROGRESS", "CANCELLED"]


# -------------------------------------------------------- mark arrived rules


def test_arrived_is_a_milestone_not_a_state(api, verified_online_driver, arriving_ride):
    """`arrived_at` is stamped while the ride stays in DRIVER_ARRIVING.

    The shared contract has six states and no ARRIVED among them, so arrival
    must not invent a seventh.
    """
    api.login_as(verified_online_driver).post(arrived(arriving_ride))

    ride = Ride.objects.get(pk=arriving_ride.pk)
    assert ride.state == domain.RIDE_DRIVER_ARRIVING
    assert ride.arrived_at is not None
    assert ride.has_arrived is True
    assert "ARRIVED" not in domain.values("rideStates")


def test_cannot_mark_arrived_twice(api, verified_online_driver, arriving_ride):
    api.login_as(verified_online_driver)
    assert api.post(arrived(arriving_ride)).status_code == 200

    again = api.post(arrived(arriving_ride))
    assert again.status_code == 400
    assert "already marked" in str(again.json()).lower()


def test_cannot_mark_arrived_before_setting_off(api, verified_online_driver, accepted_ride):
    response = api.login_as(verified_online_driver).post(arrived(accepted_ride))
    assert response.status_code == 400

    ride = Ride.objects.get(pk=accepted_ride.pk)
    assert ride.arrived_at is None


def test_trip_can_start_without_marking_arrived(api, verified_online_driver, arriving_ride):
    """Arrival is optional bookkeeping, not a gate on starting the trip."""
    response = api.login_as(verified_online_driver).post(start(arriving_ride))
    assert response.status_code == 200
    assert response.json()["state"] == domain.RIDE_IN_PROGRESS


# ---------------------------------------------------- invalid transitions


@pytest.mark.parametrize(
    ("fixture_name", "target"),
    [
        # Skipping ahead.
        ("accepted_ride", domain.RIDE_IN_PROGRESS),
        ("accepted_ride", domain.RIDE_COMPLETED),
        ("arriving_ride", domain.RIDE_COMPLETED),
        # Going backwards.
        ("arriving_ride", domain.RIDE_DRIVER_ARRIVING),
        ("in_progress_ride", domain.RIDE_DRIVER_ARRIVING),
        # Leaving a terminal state.
        ("completed_ride", domain.RIDE_DRIVER_ARRIVING),
        ("completed_ride", domain.RIDE_IN_PROGRESS),
        ("completed_ride", domain.RIDE_COMPLETED),
    ],
)
def test_invalid_transition_is_refused_with_409(
    api, verified_online_driver, request, fixture_name, target
):
    ride = request.getfixturevalue(fixture_name)
    state_before = Ride.objects.get(pk=ride.pk).state

    response = api.login_as(verified_online_driver).post(ACTIONS[target](ride))
    assert response.status_code == 409, response.content
    assert "Cannot move ride" in response.json()["detail"]

    # Nothing was written.
    assert Ride.objects.get(pk=ride.pk).state == state_before


def test_the_only_legal_paths_are_the_contract_paths(api, verified_online_driver, accepted_ride):
    """Cross-check the API against the shared contract, state by state."""
    api.login_as(verified_online_driver)
    ride = accepted_ride

    while True:
        current = Ride.objects.get(pk=ride.pk)
        allowed = domain.allowed_transitions(current.state)
        driver_targets = [t for t in allowed if t in ACTIONS]

        for target in ACTIONS:
            if target in driver_targets:
                continue
            response = api.post(ACTIONS[target](ride))
            assert response.status_code == 409, f"{current.state} -> {target} should be refused"

        if not driver_targets:
            break
        assert api.post(ACTIONS[driver_targets[0]](ride)).status_code == 200

    assert Ride.objects.get(pk=ride.pk).state == domain.RIDE_COMPLETED


# ------------------------------------------------ unauthorized transitions


@pytest.mark.parametrize("action", [arriving, arrived, start, complete])
def test_student_cannot_drive_the_lifecycle(api, student, arriving_ride, action):
    response = api.login_as(student).post(action(arriving_ride))
    assert response.status_code == 403


@pytest.mark.parametrize("action", [arriving, arrived, start, complete])
def test_unauthenticated_cannot_drive_the_lifecycle(api, arriving_ride, action):
    assert api.post(action(arriving_ride)).status_code == 401


@pytest.mark.parametrize("action", [arriving, arrived, start, complete])
def test_unassigned_driver_cannot_drive_another_drivers_ride(
    api, second_driver, arriving_ride, action
):
    response = api.login_as(second_driver).post(action(arriving_ride))
    # 404, not 403 — a driver should not learn that someone else's ride exists.
    assert response.status_code == 404


@pytest.mark.parametrize("action", [arriving, arrived, start, complete])
def test_driver_whose_verification_is_revoked_cannot_continue(
    api, verified_online_driver, arriving_ride, action
):
    """Verification is re-checked on every action, not just at acceptance.

    Revoking it mid-ride isolates the verification gate from the ownership
    gate: this driver still owns the ride, so a 403 can only come from
    `IsVerifiedDriver`.
    """
    profile = verified_online_driver.driver_profile
    profile.verification_state = "PENDING"
    profile.save(update_fields=["verification_state"])

    response = api.login_as(verified_online_driver).post(action(arriving_ride))
    assert response.status_code == 403

    assert Ride.objects.get(pk=arriving_ride.pk).state == domain.RIDE_DRIVER_ARRIVING


def test_state_is_unchanged_after_an_unauthorized_attempt(
    api, student, second_driver, arriving_ride
):
    api.login_as(student).post(start(arriving_ride))
    api.logout_user().login_as(second_driver).post(start(arriving_ride))

    assert Ride.objects.get(pk=arriving_ride.pk).state == domain.RIDE_DRIVER_ARRIVING


# ------------------------------------------------------------ cancellation


@pytest.mark.parametrize("fixture_name", ["requested_ride", "accepted_ride", "arriving_ride"])
def test_student_can_cancel_before_the_trip_starts(api, student, request, fixture_name):
    ride = request.getfixturevalue(fixture_name)
    response = api.login_as(student).post(cancel(ride), {"reason": "Changed plans"})

    assert response.status_code == 200
    assert response.json()["state"] == domain.RIDE_CANCELLED

    stored = Ride.objects.get(pk=ride.pk)
    assert stored.state == domain.RIDE_CANCELLED
    assert stored.cancellation_reason == "Changed plans"
    assert stored.cancelled_at is not None
    assert stored.cancelled_by_id == student.pk


@pytest.mark.parametrize("fixture_name", ["accepted_ride", "arriving_ride"])
def test_driver_can_cancel_a_ride_they_took_on(api, verified_online_driver, request, fixture_name):
    ride = request.getfixturevalue(fixture_name)
    response = api.login_as(verified_online_driver).post(
        cancel(ride), {"reason": "Vehicle trouble"}
    )

    assert response.status_code == 200
    stored = Ride.objects.get(pk=ride.pk)
    assert stored.state == domain.RIDE_CANCELLED
    assert stored.cancelled_by_id == verified_online_driver.pk


def test_driver_cannot_cancel_an_unassigned_request(api, verified_online_driver, requested_ride):
    response = api.login_as(verified_online_driver).post(cancel(requested_ride))
    assert response.status_code == 404

    assert Ride.objects.get(pk=requested_ride.pk).state == domain.RIDE_REQUESTED


def test_nobody_can_cancel_a_trip_under_way(api, student, verified_online_driver, in_progress_ride):
    """The contract has no IN_PROGRESS -> CANCELLED edge."""
    assert domain.can_transition(domain.RIDE_IN_PROGRESS, domain.RIDE_CANCELLED) is False

    student_attempt = api.login_as(student).post(cancel(in_progress_ride))
    assert student_attempt.status_code == 400

    api.logout_user().login_as(verified_online_driver)
    driver_attempt = api.post(cancel(in_progress_ride))
    assert driver_attempt.status_code == 400

    assert Ride.objects.get(pk=in_progress_ride.pk).state == domain.RIDE_IN_PROGRESS


def test_cannot_cancel_a_completed_ride(api, student, completed_ride):
    response = api.login_as(student).post(cancel(completed_ride))
    assert response.status_code == 400
    assert "already" in str(response.json()).lower()


def test_cannot_cancel_twice(api, student, accepted_ride):
    api.login_as(student)
    assert api.post(cancel(accepted_ride)).status_code == 200
    assert api.post(cancel(accepted_ride)).status_code == 400


def test_another_student_cannot_cancel_your_ride(api, other_student, accepted_ride):
    response = api.login_as(other_student).post(cancel(accepted_ride))
    assert response.status_code == 404

    assert Ride.objects.get(pk=accepted_ride.pk).state == domain.RIDE_ACCEPTED


def test_another_driver_cannot_cancel_your_ride(api, second_driver, accepted_ride):
    response = api.login_as(second_driver).post(cancel(accepted_ride))
    assert response.status_code == 404


def test_unauthenticated_cannot_cancel(api, accepted_ride):
    assert api.post(cancel(accepted_ride)).status_code == 401


def test_cancel_reason_is_optional(api, student, accepted_ride):
    response = api.login_as(student).post(cancel(accepted_ride), {})
    assert response.status_code == 200
    assert Ride.objects.get(pk=accepted_ride.pk).cancellation_reason == ""


def test_cancelled_ride_reports_who_cancelled(api, student, accepted_ride):
    api.login_as(student).post(cancel(accepted_ride))
    body = api.get(f"/api/v1/rides/{accepted_ride.public_id}/").json()
    assert body["cancelled_by_role"] == domain.ROLE_STUDENT


def test_cancelled_ride_leaves_the_drivers_active_list(
    api, verified_online_driver, student, accepted_ride
):
    api.login_as(verified_online_driver)
    assert len(api.get("/api/v1/driver/rides/active/").json()) == 1

    api.logout_user().login_as(student).post(cancel(accepted_ride))

    api.logout_user().login_as(verified_online_driver)
    assert api.get("/api/v1/driver/rides/active/").json() == []


def test_cancellation_notifies_the_other_party(api, student, verified_online_driver, accepted_ride):
    from engagement.models import Notification

    api.login_as(student).post(cancel(accepted_ride))

    driver_notifications = Notification.objects.filter(
        recipient=verified_online_driver, ride=accepted_ride
    )
    assert driver_notifications.count() == 1
    assert driver_notifications.first().title == "Ride cancelled"
    # Still no push — FCM is a later phase.
    assert driver_notifications.first().pushed_at is None


# ------------------------------------------------------------ notifications


def test_each_lifecycle_step_notifies_the_student(
    api, student, verified_online_driver, accepted_ride
):
    from engagement.models import Notification

    api.login_as(verified_online_driver)
    for url in (arriving, arrived, start, complete):
        api.post(url(accepted_ride))

    titles = list(
        Notification.objects.filter(recipient=student, ride=accepted_ride)
        .order_by("created_at")
        .values_list("title", flat=True)
    )
    assert titles == [
        "Ride requested",
        "Driver assigned",
        "Driver on the way",
        "Your driver has arrived",
        "Trip started",
        "Ride complete",
    ]
    assert all(
        n.pushed_at is None
        for n in Notification.objects.filter(recipient=student, ride=accepted_ride)
    )
