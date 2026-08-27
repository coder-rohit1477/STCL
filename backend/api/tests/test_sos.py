"""SOS: fan-out, its own state machine, and the ride-lifecycle invariant.

The single most important assertion in this file is
`test_sos_does_not_touch_the_ride`: an emergency must never move a ride through
its state machine.
"""

from __future__ import annotations

import pytest

from core import domain
from rides.models import Ride
from safety.models import SOSAlert, SOSEvent

TRIGGER = "/api/v1/sos/trigger/"
SOS_LIST = "/api/v1/sos/"
ADMIN_QUEUE = "/api/v1/admin/sos/"
CONTACTS = "/api/v1/sos/contacts/"

HERE = {"latitude": "26.838500", "longitude": "75.552000"}


def detail(event: SOSEvent) -> str:
    return f"/api/v1/sos/{event.public_id}/"


def acknowledge(event: SOSEvent) -> str:
    return f"/api/v1/sos/{event.public_id}/acknowledge/"


def resolve(event: SOSEvent) -> str:
    return f"/api/v1/sos/{event.public_id}/resolve/"


# ------------------------------------------------------ the ride invariant


def test_sos_does_not_touch_the_ride(api, student, in_progress_ride):
    """An emergency runs alongside the ride, never through it."""
    before = Ride.objects.get(pk=in_progress_ride.pk)
    snapshot = {
        "state": before.state,
        "accepted_at": before.accepted_at,
        "arriving_at": before.arriving_at,
        "arrived_at": before.arrived_at,
        "started_at": before.started_at,
        "completed_at": before.completed_at,
        "cancelled_at": before.cancelled_at,
        "driver_id": before.driver_id,
    }

    response = api.login_as(student).post(TRIGGER, HERE)
    assert response.status_code == 201

    after = Ride.objects.get(pk=in_progress_ride.pk)
    for field, value in snapshot.items():
        assert getattr(after, field) == value, f"SOS changed ride.{field}"


def test_acknowledging_and_resolving_do_not_touch_the_ride(
    api, student, admin_user, in_progress_ride
):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    api.logout_user().login_as(admin_user)
    api.post(acknowledge(event))
    api.post(resolve(event))

    ride = Ride.objects.get(pk=in_progress_ride.pk)
    assert ride.state == domain.RIDE_IN_PROGRESS


def test_the_ride_lifecycle_still_advances_after_an_sos(
    api, student, verified_online_driver, in_progress_ride
):
    api.login_as(student).post(TRIGGER, HERE)

    api.logout_user().login_as(verified_online_driver)
    response = api.post(f"/api/v1/driver/rides/{in_progress_ride.public_id}/complete/")

    assert response.status_code == 200
    assert response.json()["state"] == domain.RIDE_COMPLETED


def test_ride_transitions_map_is_unchanged_by_phase_3():
    """The six-state contract must be exactly what Phase 0 locked in."""
    assert domain.RIDE_TRANSITIONS == {
        "REQUESTED": ["ACCEPTED", "CANCELLED"],
        "ACCEPTED": ["DRIVER_ARRIVING", "CANCELLED"],
        "DRIVER_ARRIVING": ["IN_PROGRESS", "CANCELLED"],
        "IN_PROGRESS": ["COMPLETED"],
        "COMPLETED": [],
        "CANCELLED": [],
    }
    assert domain.values("rideStates") == [
        "REQUESTED",
        "ACCEPTED",
        "DRIVER_ARRIVING",
        "IN_PROGRESS",
        "COMPLETED",
        "CANCELLED",
    ]


def test_sos_and_ride_state_machines_are_disjoint():
    assert set(domain.SOS_TRANSITIONS) & set(domain.RIDE_TRANSITIONS) == set()


# --------------------------------------------------------------- triggering


def test_student_raises_an_sos(api, student):
    response = api.login_as(student).post(TRIGGER, {**HERE, "note": "Driver took a wrong turn"})

    assert response.status_code == 201, response.content
    body = response.json()
    assert body["state"] == domain.SOS_TRIGGERED
    assert body["is_open"] is True
    assert body["note"] == "Driver took a wrong turn"
    assert body["student_name"] == "Sarah Student"
    assert body["triggered_at"] is not None
    assert body["resolved_at"] is None

    event = SOSEvent.objects.get(public_id=body["id"])
    assert event.raised_by_id == student.pk
    assert event.student_id == student.student_profile.pk
    assert str(event.latitude) == HERE["latitude"]


def test_triggered_at_mirrors_created_at(api, student):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)
    assert event.triggered_at == event.created_at


def test_sos_attaches_the_active_ride_automatically(api, student, in_progress_ride):
    body = api.login_as(student).post(TRIGGER, HERE).json()

    assert body["ride_id"] == str(in_progress_ride.public_id)
    assert body["ride_state"] == domain.RIDE_IN_PROGRESS
    assert body["dropoff_address"] == in_progress_ride.dropoff_address


def test_sos_can_be_raised_outside_a_ride(api, student):
    body = api.login_as(student).post(TRIGGER, HERE).json()
    assert body["ride_id"] is None
    assert body["ride_state"] is None


def test_attaching_the_active_ride_can_be_declined(api, student, in_progress_ride):
    body = api.login_as(student).post(TRIGGER, {**HERE, "attach_active_ride": False}).json()
    assert body["ride_id"] is None


def test_cannot_raise_an_sos_against_someone_elses_ride(api, other_student, in_progress_ride):
    response = api.login_as(other_student).post(
        TRIGGER, {**HERE, "ride_id": str(in_progress_ride.public_id)}
    )
    assert response.status_code == 404
    assert SOSEvent.objects.count() == 0


def test_coordinates_are_required(api, student):
    response = api.login_as(student).post(TRIGGER, {"note": "help"})
    assert response.status_code == 400
    assert "latitude" in response.json()


def test_only_students_can_raise_an_sos(api, verified_online_driver, admin_user):
    for user in (verified_online_driver, admin_user):
        api.logout_user().login_as(user)
        assert api.post(TRIGGER, HERE).status_code == 403


def test_unauthenticated_cannot_raise_an_sos(api):
    assert api.post(TRIGGER, HERE).status_code == 401


# ------------------------------------------------------------------ fan-out


def test_fan_out_reaches_contacts_guardians_and_admins(
    api, student, guardian_link, admin_user, emergency_contact
):
    body = api.login_as(student).post(TRIGGER, HERE).json()
    event = SOSEvent.objects.get(public_id=body["id"])

    alerts = SOSAlert.objects.filter(event=event)
    assert alerts.count() == 3

    kinds = {row["recipient_kind"] for row in body["alerts"]}
    assert kinds == {"EMERGENCY_CONTACT", "GUARDIAN", "ADMIN"}


def test_alerts_are_honest_about_not_being_delivered(
    api, student, guardian_link, admin_user, emergency_contact
):
    """No channel is integrated, so nothing may claim delivery."""
    body = api.login_as(student).post(TRIGGER, HERE).json()

    for alert in body["alerts"]:
        assert alert["delivered"] is False
        assert alert["delivered_at"] is None
        assert "prototype" in alert["failure_reason"]


def test_emergency_contacts_are_alerted_by_sms_channel(api, student, emergency_contact):
    body = api.login_as(student).post(TRIGGER, HERE).json()
    contact_alert = next(
        row for row in body["alerts"] if row["recipient_kind"] == "EMERGENCY_CONTACT"
    )
    assert contact_alert["channel"] == domain.ALERT_CHANNEL_SMS
    assert contact_alert["recipient_name"] == "Meera Sharma"


def test_guardians_who_opted_out_are_not_alerted(api, student, guardian_link):
    guardian_link.receives_sos_alerts = False
    guardian_link.save(update_fields=["receives_sos_alerts"])

    body = api.login_as(student).post(TRIGGER, HERE).json()
    kinds = {row["recipient_kind"] for row in body["alerts"]}
    assert "GUARDIAN" not in kinds


def test_unauthorised_guardians_are_not_alerted(api, student, unauthorised_guardian_link):
    body = api.login_as(student).post(TRIGGER, HERE).json()
    assert all(row["recipient_kind"] != "GUARDIAN" for row in body["alerts"])


def test_fan_out_creates_notifications(api, student, guardian_link, admin_user, emergency_contact):
    from engagement.models import Notification

    api.login_as(student).post(TRIGGER, HERE)

    sos_notifications = Notification.objects.filter(kind=domain.NOTIFICATION_SOS)
    recipients = set(sos_notifications.values_list("recipient__role", flat=True))
    assert recipients == {
        domain.ROLE_STUDENT,
        domain.ROLE_GUARDIAN,
        domain.ROLE_ADMIN,
    }
    # Still no push in this phase.
    assert all(row.pushed_at is None for row in sos_notifications)


def test_the_raiser_gets_a_confirmation(api, student, emergency_contact):
    from engagement.models import Notification

    api.login_as(student).post(TRIGGER, HERE)

    confirmation = Notification.objects.get(recipient=student, title="Emergency alert sent")
    assert "1 contact" in confirmation.body


def test_an_sos_with_no_audience_still_records(api, student):
    """No contacts, no guardians, no admins — the event must still exist."""
    body = api.login_as(student).post(TRIGGER, HERE).json()

    assert body["alert_count"] == 0
    assert SOSEvent.objects.filter(public_id=body["id"]).exists()


# ------------------------------------------------------- the SOS lifecycle


def test_admin_acknowledges_then_resolves(api, student, admin_user):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    api.logout_user().login_as(admin_user)

    acked = api.post(acknowledge(event))
    assert acked.status_code == 200
    assert acked.json()["state"] == domain.SOS_ACKNOWLEDGED
    assert acked.json()["acknowledged_by_name"] == "Asha Admin"

    resolved = api.post(resolve(event))
    assert resolved.json()["state"] == domain.SOS_RESOLVED
    assert resolved.json()["is_open"] is False

    event.refresh_from_db()
    assert event.acknowledged_at is not None
    assert event.resolved_at is not None
    assert event.acknowledged_by_id == admin_user.pk


def test_a_triggered_alert_can_be_resolved_directly(api, student, admin_user):
    """TRIGGERED -> RESOLVED is legal; acknowledgement is not mandatory."""
    assert domain.can_transition_sos(domain.SOS_TRIGGERED, domain.SOS_RESOLVED)

    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    api.logout_user().login_as(admin_user)
    assert api.post(resolve(event)).json()["state"] == domain.SOS_RESOLVED


def test_the_raiser_can_stand_down_their_own_alert(api, student):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    response = api.post(resolve(event), {"note": "False alarm"})
    assert response.status_code == 200
    assert response.json()["state"] == domain.SOS_RESOLVED

    event.refresh_from_db()
    assert "False alarm" in event.note


def test_a_student_cannot_acknowledge(api, student):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    assert api.post(acknowledge(event)).status_code == 403
    event.refresh_from_db()
    assert event.state == domain.SOS_TRIGGERED


def test_cannot_acknowledge_twice(api, student, admin_user):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    api.logout_user().login_as(admin_user)
    assert api.post(acknowledge(event)).status_code == 200

    again = api.post(acknowledge(event))
    assert again.status_code == 400
    assert "already" in str(again.json()).lower()


def test_cannot_resolve_twice(api, student):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    assert api.post(resolve(event)).status_code == 200
    assert api.post(resolve(event)).status_code == 400


def test_cannot_acknowledge_a_resolved_alert(api, student, admin_user):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)
    api.post(resolve(event))

    api.logout_user().login_as(admin_user)
    assert api.post(acknowledge(event)).status_code == 400


def test_another_student_cannot_resolve_your_alert(api, student, other_student):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    api.logout_user().login_as(other_student)
    assert api.post(resolve(event)).status_code == 404

    event.refresh_from_db()
    assert event.state == domain.SOS_TRIGGERED


@pytest.mark.parametrize(
    ("source", "target", "legal"),
    [
        ("TRIGGERED", "ACKNOWLEDGED", True),
        ("TRIGGERED", "RESOLVED", True),
        ("ACKNOWLEDGED", "RESOLVED", True),
        ("ACKNOWLEDGED", "TRIGGERED", False),
        ("RESOLVED", "TRIGGERED", False),
        ("RESOLVED", "ACKNOWLEDGED", False),
        ("TRIGGERED", "TRIGGERED", False),
    ],
)
def test_sos_transition_matrix(source, target, legal):
    assert domain.can_transition_sos(source, target) is legal


def test_illegal_sos_transition_raises(db, student):
    from core.exceptions import InvalidStateTransition

    event = SOSEvent.objects.create(
        raised_by=student,
        student=student.student_profile,
        latitude="26.8",
        longitude="75.5",
        state=domain.SOS_RESOLVED,
    )
    with pytest.raises(InvalidStateTransition):
        event.transition_to(domain.SOS_ACKNOWLEDGED)


# ------------------------------------------------------------- visibility


def test_student_sees_only_their_own_alerts(api, student, other_student):
    api.login_as(student).post(TRIGGER, HERE)

    assert len(api.get(SOS_LIST).json()) == 1
    assert api.logout_user().login_as(other_student).get(SOS_LIST).json() == []


def test_guardian_sees_their_students_alerts(api, student, guardian_link):
    api.login_as(student).post(TRIGGER, HERE)

    rows = api.logout_user().login_as(guardian_link.user).get(SOS_LIST).json()
    assert len(rows) == 1
    assert rows[0]["student_name"] == "Sarah Student"


def test_guardian_without_sos_permission_sees_nothing(api, student, guardian_link):
    guardian_link.receives_sos_alerts = False
    guardian_link.save(update_fields=["receives_sos_alerts"])

    api.login_as(student).post(TRIGGER, HERE)
    assert api.logout_user().login_as(guardian_link.user).get(SOS_LIST).json() == []


def test_unlinked_guardian_sees_nothing(api, student, other_guardian_user):
    api.login_as(student).post(TRIGGER, HERE)
    assert api.logout_user().login_as(other_guardian_user).get(SOS_LIST).json() == []


def test_driver_has_no_sos_access(api, student, verified_online_driver):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    api.logout_user().login_as(verified_online_driver)
    assert api.get(SOS_LIST).status_code == 403
    assert api.get(detail(event)).status_code == 403


def test_admin_sees_every_alert(api, student, other_student, admin_user):
    api.login_as(student).post(TRIGGER, HERE)
    api.logout_user().login_as(other_student).post(TRIGGER, HERE)

    rows = api.logout_user().login_as(admin_user).get(SOS_LIST).json()
    assert len(rows) == 2


# ------------------------------------------------------------ admin queue


def test_admin_queue_lists_open_alerts_with_context(api, student, admin_user, in_progress_ride):
    api.login_as(student).post(TRIGGER, HERE)

    rows = api.logout_user().login_as(admin_user).get(ADMIN_QUEUE).json()
    assert len(rows) == 1
    row = rows[0]
    assert row["state"] == domain.SOS_TRIGGERED
    assert row["student_name"] == "Sarah Student"
    assert row["university_id"] == "MUJ2427010001"
    assert row["ride_state"] == domain.RIDE_IN_PROGRESS
    assert row["latitude"] == HERE["latitude"]


def test_acknowledged_alerts_stay_in_the_queue(api, student, admin_user):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)

    api.logout_user().login_as(admin_user)
    api.post(acknowledge(event))

    rows = api.get(ADMIN_QUEUE).json()
    assert len(rows) == 1
    assert rows[0]["state"] == domain.SOS_ACKNOWLEDGED


def test_resolved_alerts_leave_the_queue(api, student, admin_user):
    event_id = api.login_as(student).post(TRIGGER, HERE).json()["id"]
    event = SOSEvent.objects.get(public_id=event_id)
    api.post(resolve(event))

    assert api.logout_user().login_as(admin_user).get(ADMIN_QUEUE).json() == []


def test_only_admins_reach_the_queue(api, student, verified_online_driver, guardian_link):
    for user in (student, verified_online_driver, guardian_link.user):
        api.logout_user().login_as(user)
        assert api.get(ADMIN_QUEUE).status_code == 403, user.role


def test_unauthenticated_cannot_reach_the_queue(api):
    assert api.get(ADMIN_QUEUE).status_code == 401


# ------------------------------------------------------ emergency contacts


def test_student_manages_emergency_contacts(api, student):
    created = api.login_as(student).post(
        CONTACTS,
        {"name": "Meera Sharma", "phone": "+919000000505", "relationship": "Mother"},
    )
    assert created.status_code == 201

    rows = api.get(CONTACTS).json()
    assert len(rows) == 1
    assert rows[0]["name"] == "Meera Sharma"

    deleted = api.delete(f"{CONTACTS}{rows[0]['id']}/")
    assert deleted.status_code == 204
    assert api.get(CONTACTS).json() == []


def test_contacts_are_listed_in_priority_order(api, student):
    api.login_as(student)
    api.post(CONTACTS, {"name": "Second", "phone": "+912", "priority": 2})
    api.post(CONTACTS, {"name": "First", "phone": "+911", "priority": 1})

    assert [row["name"] for row in api.get(CONTACTS).json()] == ["First", "Second"]


def test_contacts_are_private_to_their_owner(api, student, other_student):
    api.login_as(student).post(CONTACTS, {"name": "Mine", "phone": "+911"})
    assert api.logout_user().login_as(other_student).get(CONTACTS).json() == []


def test_cannot_delete_another_students_contact(api, student, other_student):
    contact_id = (
        api.login_as(student).post(CONTACTS, {"name": "Mine", "phone": "+911"}).json()["id"]
    )

    api.logout_user().login_as(other_student)
    assert api.delete(f"{CONTACTS}{contact_id}/").status_code == 404
