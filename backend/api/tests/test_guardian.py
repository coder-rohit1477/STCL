"""Guardian authorisation and read-only ride access.

Two properties matter most here:

1. access is granted by the **student** and is revocable at any moment
2. a guardian can **only read** — there is no path from a guardian token to a
   ride state change, a booking, a cancellation or a location write
"""

from __future__ import annotations

import pytest

from accounts.models import Guardian
from core import domain
from rides.models import Ride

GUARDIANS = "/api/v1/guardians/"
MY_STUDENTS = "/api/v1/guardian/students/"
GUARDIAN_ACTIVE = "/api/v1/guardian/rides/active/"

TRIP = {
    "ride_type": "NOW",
    "pickup_address": "MUJ Gate 1",
    "pickup_latitude": "26.843100",
    "pickup_longitude": "75.565100",
    "dropoff_address": "Vaishali Nagar",
    "dropoff_latitude": "26.909700",
    "dropoff_longitude": "75.742500",
}


def link_url(link: Guardian) -> str:
    return f"{GUARDIANS}{link.public_id}/"


def detail(ride: Ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/"


def track(ride: Ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/track/"


# ------------------------------------------------------------ authorisation


def test_student_authorises_a_guardian_by_phone(api, student, guardian_user):
    response = api.login_as(student).post(
        GUARDIANS, {"phone": guardian_user.phone, "relationship": "Mother"}
    )

    assert response.status_code == 201, response.content
    body = response.json()
    assert body["full_name"] == "Meera Guardian"
    assert body["relationship"] == "Mother"
    assert body["is_authorised"] is True

    link = Guardian.objects.get(user=guardian_user, student=student.student_profile)
    assert link.authorised_at is not None
    assert link.can_view_live_location is True


def test_authorising_notifies_the_guardian(api, student, guardian_user):
    from engagement.models import Notification

    api.login_as(student).post(GUARDIANS, {"phone": guardian_user.phone})

    notification = Notification.objects.get(recipient=guardian_user)
    assert notification.title == "You can now follow a student"
    assert notification.pushed_at is None


def test_cannot_authorise_an_unknown_phone(api, student):
    response = api.login_as(student).post(GUARDIANS, {"phone": "+910000000000"})
    assert response.status_code == 400
    assert "phone" in response.json()


def test_cannot_authorise_a_non_guardian_account(api, student, verified_online_driver):
    response = api.login_as(student).post(GUARDIANS, {"phone": verified_online_driver.phone})
    assert response.status_code == 400
    assert "not registered as a guardian" in str(response.json())


def test_cannot_authorise_yourself(api, student):
    response = api.login_as(student).post(GUARDIANS, {"phone": student.phone})
    assert response.status_code == 400


def test_cannot_authorise_the_same_guardian_twice(api, student, guardian_link):
    response = api.login_as(student).post(GUARDIANS, {"phone": guardian_link.user.phone})
    assert response.status_code == 400
    assert "already linked" in str(response.json())


def test_one_guardian_may_follow_several_students(api, student, other_student, guardian_user):
    """`Guardian.user` is an FK, not a OneToOne, so siblings are expressible."""
    api.login_as(student).post(GUARDIANS, {"phone": guardian_user.phone})
    api.logout_user().login_as(other_student).post(GUARDIANS, {"phone": guardian_user.phone})

    assert Guardian.objects.filter(user=guardian_user).count() == 2

    api.logout_user().login_as(guardian_user)
    assert len(api.get(MY_STUDENTS).json()) == 2


def test_student_lists_only_their_own_guardians(api, student, other_student, guardian_link):
    assert len(api.login_as(student).get(GUARDIANS).json()) == 1
    assert api.logout_user().login_as(other_student).get(GUARDIANS).json() == []


def test_guardian_cannot_authorise_anyone(api, guardian_user, student):
    response = api.login_as(guardian_user).post(GUARDIANS, {"phone": student.phone})
    assert response.status_code == 403


# --------------------------------------------------------------- permissions


def test_student_can_change_a_guardians_permissions(api, student, guardian_link):
    response = api.login_as(student).patch(
        link_url(guardian_link), {"can_view_live_location": False}
    )

    assert response.status_code == 200
    assert response.json()["can_view_live_location"] is False

    guardian_link.refresh_from_db()
    assert guardian_link.can_view_live_location is False
    # Untouched flags stay as they were.
    assert guardian_link.receives_ride_notifications is True


def test_guardian_cannot_change_their_own_permissions(api, guardian_link):
    response = api.login_as(guardian_link.user).patch(
        link_url(guardian_link), {"can_view_live_location": True}
    )
    assert response.status_code == 403


def test_another_student_cannot_touch_your_guardian_link(api, other_student, guardian_link):
    response = api.login_as(other_student).patch(
        link_url(guardian_link), {"can_view_live_location": False}
    )
    assert response.status_code == 404


def test_empty_permission_update_is_rejected(api, student, guardian_link):
    response = api.login_as(student).patch(link_url(guardian_link), {})
    assert response.status_code == 400


def test_student_can_revoke_a_guardian(api, student, guardian_link):
    response = api.login_as(student).delete(link_url(guardian_link))

    assert response.status_code == 204
    assert not Guardian.objects.filter(pk=guardian_link.pk).exists()


def test_revoking_notifies_the_guardian(api, student, guardian_link):
    from engagement.models import Notification

    guardian_user = guardian_link.user
    api.login_as(student).delete(link_url(guardian_link))

    assert Notification.objects.filter(recipient=guardian_user, title="Access removed").exists()


# -------------------------------------------------------- read-only access


def test_guardian_sees_their_students(api, guardian_link, student):
    rows = api.login_as(guardian_link.user).get(MY_STUDENTS).json()

    assert len(rows) == 1
    assert rows[0]["full_name"] == student.full_name
    assert rows[0]["relationship"] == "Mother"


def test_guardian_sees_the_students_active_ride(
    api, guardian_link, verified_online_driver, arriving_ride
):
    rows = api.login_as(guardian_link.user).get(GUARDIAN_ACTIVE).json()

    assert len(rows) == 1
    assert rows[0]["id"] == str(arriving_ride.public_id)
    assert rows[0]["state"] == domain.RIDE_DRIVER_ARRIVING
    # A guardian needs the driver and vehicle to be reassured.
    assert rows[0]["driver"]["full_name"] == "David Driver"


def test_guardian_can_read_ride_detail(api, guardian_link, arriving_ride):
    response = api.login_as(guardian_link.user).get(detail(arriving_ride))

    assert response.status_code == 200
    assert response.json()["state"] == domain.RIDE_DRIVER_ARRIVING


def test_guardian_can_track_when_permitted(
    api, guardian_link, verified_online_driver, arriving_ride
):
    api.login_as(verified_online_driver).post(
        f"/api/v1/driver/rides/{arriving_ride.public_id}/location/simulate/"
    )

    api.logout_user().login_as(guardian_link.user)
    body = api.get(track(arriving_ride)).json()

    assert body["state"] == domain.RIDE_DRIVER_ARRIVING
    assert body["latest"] is not None


def test_guardian_cannot_track_when_live_location_is_off(api, guardian_link, arriving_ride):
    guardian_link.can_view_live_location = False
    guardian_link.save(update_fields=["can_view_live_location"])

    response = api.login_as(guardian_link.user).get(track(arriving_ride))
    assert response.status_code == 403
    assert "not permitted" in response.json()["detail"]

    # Ride detail is a separate permission and still works.
    assert api.get(detail(arriving_ride)).status_code == 200


def test_completed_rides_leave_the_guardians_active_list(api, guardian_link, completed_ride):
    assert api.login_as(guardian_link.user).get(GUARDIAN_ACTIVE).json() == []


def test_guardian_can_read_a_students_history(api, guardian_link, student, completed_ride):
    url = f"/api/v1/guardian/students/{student.student_profile.public_id}/rides/"
    rows = api.login_as(guardian_link.user).get(url).json()
    assert len(rows) == 1


def test_guardian_cannot_read_an_unlinked_students_history(api, guardian_link, other_student):
    url = f"/api/v1/guardian/students/{other_student.student_profile.public_id}/rides/"
    assert api.login_as(guardian_link.user).get(url).status_code == 404


# ------------------------------------------------------------- isolation


def test_an_unauthorised_link_confers_nothing(api, unauthorised_guardian_link, arriving_ride):
    """A row with `authorised_at=None` must be invisible everywhere."""
    api.login_as(unauthorised_guardian_link.user)

    assert api.get(MY_STUDENTS).json() == []
    assert api.get(GUARDIAN_ACTIVE).json() == []
    assert api.get(detail(arriving_ride)).status_code == 404
    assert api.get(track(arriving_ride)).status_code == 404


def test_unlinked_guardian_sees_nothing(api, other_guardian_user, arriving_ride):
    api.login_as(other_guardian_user)

    assert api.get(MY_STUDENTS).json() == []
    assert api.get(GUARDIAN_ACTIVE).json() == []
    assert api.get(detail(arriving_ride)).status_code == 404


def test_revoked_guardian_loses_access_immediately(api, student, guardian_link, arriving_ride):
    api.login_as(guardian_link.user)
    assert api.get(detail(arriving_ride)).status_code == 200

    api.logout_user().login_as(student).delete(link_url(guardian_link))

    api.logout_user().login_as(guardian_link.user)
    assert api.get(detail(arriving_ride)).status_code == 404
    assert api.get(GUARDIAN_ACTIVE).json() == []


def test_unauthenticated_guardian_endpoints_are_closed(api, guardian_link):
    for url in (GUARDIANS, MY_STUDENTS, GUARDIAN_ACTIVE):
        assert api.get(url).status_code == 401, url


# ------------------------------------------- a guardian can never mutate


@pytest.mark.parametrize(
    ("method", "path_for", "payload"),
    [
        ("post", lambda ride: "/api/v1/rides/", TRIP),
        ("post", lambda ride: f"/api/v1/rides/{ride.public_id}/cancel/", {}),
        ("post", lambda ride: "/api/v1/rides/quote/", TRIP),
        ("post", lambda ride: f"/api/v1/driver/rides/{ride.public_id}/arriving/", None),
        ("post", lambda ride: f"/api/v1/driver/rides/{ride.public_id}/arrived/", None),
        ("post", lambda ride: f"/api/v1/driver/rides/{ride.public_id}/start/", None),
        ("post", lambda ride: f"/api/v1/driver/rides/{ride.public_id}/complete/", None),
        (
            "post",
            lambda ride: f"/api/v1/driver/rides/{ride.public_id}/location/",
            {"latitude": "26.8", "longitude": "75.5"},
        ),
        (
            "post",
            lambda ride: f"/api/v1/driver/rides/{ride.public_id}/location/simulate/",
            None,
        ),
    ],
)
def test_guardian_cannot_mutate_a_ride(
    api, guardian_link, arriving_ride, method, path_for, payload
):
    """Every mutating ride endpoint must refuse a guardian token."""
    state_before = Ride.objects.get(pk=arriving_ride.pk).state

    request = getattr(api.login_as(guardian_link.user), method)
    url = path_for(arriving_ride)
    response = request(url, payload) if payload is not None else request(url)

    assert response.status_code == 403, f"{url} returned {response.status_code}"
    assert Ride.objects.get(pk=arriving_ride.pk).state == state_before


def test_guardian_cannot_raise_an_sos(api, guardian_link):
    response = api.login_as(guardian_link.user).post(
        "/api/v1/sos/trigger/", {"latitude": "26.8", "longitude": "75.5"}
    )
    assert response.status_code == 403


def test_guardian_cannot_reach_the_admin_queue(api, guardian_link):
    assert api.login_as(guardian_link.user).get("/api/v1/admin/sos/").status_code == 403
