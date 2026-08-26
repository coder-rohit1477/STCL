"""The Phase 1 vertical slice, end to end and at its edges.

Student requests a ride -> driver sees it -> driver accepts -> student sees the
accepted state with driver details, re-read from the database.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from core import domain
from rides.models import Ride

RIDES = "/api/v1/rides/"
QUOTE = "/api/v1/rides/quote/"
ACTIVE = "/api/v1/rides/active/"
REQUESTS = "/api/v1/driver/requests/"
DRIVER_ACTIVE = "/api/v1/driver/rides/active/"
AVAILABILITY = "/api/v1/driver/availability/"


def detail(ride: Ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/"


def accept(ride: Ride) -> str:
    return f"/api/v1/driver/requests/{ride.public_id}/accept/"


# ----------------------------------------------------------- the happy path


def test_full_booking_flow(api, student, verified_online_driver, vehicle, trip):
    """The exact flow this phase exists to deliver."""
    # 1. Student books.
    created = api.login_as(student).post(RIDES, {"ride_type": "NOW", **trip})
    assert created.status_code == 201, created.content
    ride_id = created.json()["id"]
    assert created.json()["state"] == domain.RIDE_REQUESTED
    assert created.json()["driver"] is None

    # 2. Driver sees the open request.
    api.logout_user().login_as(verified_online_driver)
    listing = api.get(REQUESTS)
    assert listing.status_code == 200
    assert [row["id"] for row in listing.json()] == [ride_id]
    assert listing.json()[0]["student"]["full_name"] == "Sarah Student"

    # 3. Driver accepts.
    accepted = api.post(f"/api/v1/driver/requests/{ride_id}/accept/")
    assert accepted.status_code == 200, accepted.content
    assert accepted.json()["state"] == domain.RIDE_ACCEPTED

    # 4. The database — not the client — is the source of truth.
    ride = Ride.objects.get(public_id=ride_id)
    assert ride.state == domain.RIDE_ACCEPTED
    assert ride.driver_id == verified_online_driver.driver_profile.pk
    assert ride.vehicle_id == vehicle.pk
    assert ride.accepted_at is not None

    # 5. The student re-fetches and sees the driver.
    api.logout_user().login_as(student)
    fetched = api.get(f"/api/v1/rides/{ride_id}/")
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["state"] == domain.RIDE_ACCEPTED
    assert body["state_label"] == "Accepted"
    assert body["driver"]["full_name"] == "David Driver"
    assert body["vehicle"]["registration_number"] == "RJ14-CA-9999"
    assert body["allowed_transitions"] == ["DRIVER_ARRIVING", "CANCELLED"]


def test_accepted_ride_appears_in_driver_active_rides(api, verified_online_driver, requested_ride):
    api.login_as(verified_online_driver)
    assert api.get(DRIVER_ACTIVE).json() == []

    api.post(accept(requested_ride))

    active = api.get(DRIVER_ACTIVE).json()
    assert [row["id"] for row in active] == [str(requested_ride.public_id)]
    assert active[0]["state"] == domain.RIDE_ACCEPTED


def test_student_active_ride_reflects_acceptance(
    api, student, verified_online_driver, requested_ride
):
    api.login_as(verified_online_driver).post(accept(requested_ride))

    api.logout_user().login_as(student)
    body = api.get(ACTIVE).json()
    assert body["state"] == domain.RIDE_ACCEPTED
    assert body["driver"]["full_name"] == "David Driver"


# ------------------------------------------------------------ ride creation


def test_unauthenticated_user_cannot_create_ride(api, trip):
    assert api.post(RIDES, {"ride_type": "NOW", **trip}).status_code == 401


def test_student_can_create_ride_and_fare_is_stored(api, student, trip):
    quote = api.login_as(student).post(QUOTE, trip).json()
    created = api.post(RIDES, {"ride_type": "NOW", **trip})

    assert created.status_code == 201
    # The fare the student was quoted is the fare persisted.
    assert created.json()["fare_amount"] == quote["fare_amount"]
    ride = Ride.objects.get(public_id=created.json()["id"])
    assert ride.fare_amount == Decimal(quote["fare_amount"])


def test_book_now_ride_has_no_scheduled_time(api, student, trip):
    created = api.login_as(student).post(RIDES, {"ride_type": "NOW", **trip})
    ride = Ride.objects.get(public_id=created.json()["id"])
    assert ride.ride_type == domain.RIDE_TYPE_NOW
    assert ride.scheduled_for is None
    # pickup_at falls back to created_at for a Book Now ride.
    assert ride.pickup_at == ride.created_at


def test_scheduled_ride_stores_the_requested_time(api, student, trip):
    when = timezone.now() + timedelta(days=1)
    created = api.login_as(student).post(
        RIDES, {"ride_type": "SCHEDULED", "scheduled_for": when.isoformat(), **trip}
    )
    assert created.status_code == 201, created.content
    ride = Ride.objects.get(public_id=created.json()["id"])
    assert ride.ride_type == domain.RIDE_TYPE_SCHEDULED
    assert ride.scheduled_for is not None
    assert ride.pickup_at == ride.scheduled_for


def test_scheduled_ride_requires_a_time(api, student, trip):
    response = api.login_as(student).post(RIDES, {"ride_type": "SCHEDULED", **trip})
    assert response.status_code == 400
    assert "scheduled_for" in response.json()


def test_scheduled_ride_rejects_a_past_time(api, student, trip):
    past = timezone.now() - timedelta(hours=2)
    response = api.login_as(student).post(
        RIDES, {"ride_type": "SCHEDULED", "scheduled_for": past.isoformat(), **trip}
    )
    assert response.status_code == 400
    assert "future" in str(response.json()["scheduled_for"]).lower()


def test_subscription_booking_is_out_of_scope_this_phase(api, student, trip):
    response = api.login_as(student).post(RIDES, {"ride_type": "SUBSCRIPTION", **trip})
    assert response.status_code == 400
    assert "ride_type" in response.json()


def test_identical_pickup_and_destination_rejected(api, student, trip):
    trip["dropoff_latitude"] = trip["pickup_latitude"]
    trip["dropoff_longitude"] = trip["pickup_longitude"]
    response = api.login_as(student).post(RIDES, {"ride_type": "NOW", **trip})
    assert response.status_code == 400


def test_missing_required_fields_rejected(api, student):
    response = api.login_as(student).post(RIDES, {"ride_type": "NOW"})
    assert response.status_code == 400
    for field in ("pickup_address", "pickup_latitude", "dropoff_address"):
        assert field in response.json()


# ------------------------------------------------------- driver eligibility


def test_driver_can_see_eligible_requests(api, verified_online_driver, requested_ride):
    rows = api.login_as(verified_online_driver).get(REQUESTS).json()
    assert [row["id"] for row in rows] == [str(requested_ride.public_id)]


def test_offline_driver_sees_no_requests(api, verified_online_driver, requested_ride):
    profile = verified_online_driver.driver_profile
    profile.is_online = False
    profile.save(update_fields=["is_online"])

    assert api.login_as(verified_online_driver).get(REQUESTS).json() == []


def test_unverified_driver_cannot_list_requests(api, driver, requested_ride):
    assert api.login_as(driver).get(REQUESTS).status_code == 403


def test_unverified_driver_cannot_accept_ride(api, driver, requested_ride):
    response = api.login_as(driver).post(accept(requested_ride))
    assert response.status_code == 403

    requested_ride.refresh_from_db()
    assert requested_ride.state == domain.RIDE_REQUESTED
    assert requested_ride.driver_id is None


def test_offline_driver_cannot_accept_ride(api, verified_online_driver, requested_ride):
    profile = verified_online_driver.driver_profile
    profile.is_online = False
    profile.save(update_fields=["is_online"])

    response = api.login_as(verified_online_driver).post(accept(requested_ride))
    assert response.status_code == 403
    assert "online" in response.json()["detail"].lower()

    requested_ride.refresh_from_db()
    assert requested_ride.state == domain.RIDE_REQUESTED
    assert requested_ride.driver_id is None


def test_unverified_driver_cannot_go_online(api, driver):
    response = api.login_as(driver).post(AVAILABILITY, {"availability": "ONLINE"})
    assert response.status_code == 403

    driver.driver_profile.refresh_from_db()
    assert driver.driver_profile.is_online is False


def test_driver_can_toggle_availability(api, verified_online_driver):
    api.login_as(verified_online_driver)

    off = api.post(AVAILABILITY, {"availability": "OFFLINE"})
    assert off.status_code == 200
    assert off.json()["availability"] == "OFFLINE"
    assert off.json()["can_accept_rides"] is False

    on = api.post(AVAILABILITY, {"availability": "ONLINE"})
    assert on.json()["availability"] == "ONLINE"
    assert on.json()["can_accept_rides"] is True


# --------------------------------------------------------- acceptance races


def test_second_driver_cannot_accept_an_accepted_ride(
    api, verified_online_driver, second_driver, requested_ride
):
    first = api.login_as(verified_online_driver).post(accept(requested_ride))
    assert first.status_code == 200

    api.logout_user().login_as(second_driver)
    second = api.post(accept(requested_ride))
    assert second.status_code == 400
    assert "another driver" in str(second.json()).lower()

    requested_ride.refresh_from_db()
    assert requested_ride.driver_id == verified_online_driver.driver_profile.pk


def test_same_driver_cannot_accept_twice(api, verified_online_driver, requested_ride):
    api.login_as(verified_online_driver)
    assert api.post(accept(requested_ride)).status_code == 200

    again = api.post(accept(requested_ride))
    assert again.status_code == 400
    assert "already accepted" in str(again.json()).lower()


def test_accepted_ride_leaves_the_open_request_queue(
    api, verified_online_driver, second_driver, requested_ride
):
    api.login_as(verified_online_driver).post(accept(requested_ride))

    api.logout_user().login_as(second_driver)
    assert api.get(REQUESTS).json() == []


def test_cancelled_ride_cannot_be_accepted(api, verified_online_driver, requested_ride):
    requested_ride.transition_to(domain.RIDE_CANCELLED, reason="Student changed plans")

    response = api.login_as(verified_online_driver).post(accept(requested_ride))
    assert response.status_code == 400
    assert "no longer open" in str(response.json()).lower()


# -------------------------------------------------------------- authorization


def test_student_cannot_accept_a_ride(api, student, requested_ride):
    response = api.login_as(student).post(accept(requested_ride))
    assert response.status_code == 403

    requested_ride.refresh_from_db()
    assert requested_ride.state == domain.RIDE_REQUESTED


def test_driver_cannot_create_a_ride(api, verified_online_driver, trip):
    response = api.login_as(verified_online_driver).post(RIDES, {"ride_type": "NOW", **trip})
    assert response.status_code == 403
    assert Ride.objects.count() == 0


def test_student_cannot_read_another_students_ride(api, other_student, requested_ride):
    response = api.login_as(other_student).get(detail(requested_ride))
    # 404 rather than 403 — a stranger should not learn the ride exists.
    assert response.status_code == 404


def test_ride_list_is_scoped_to_the_calling_student(api, other_student, requested_ride):
    assert api.login_as(other_student).get(RIDES).json() == []


def test_driver_cannot_read_a_ride_assigned_to_another_driver(
    api, verified_online_driver, second_driver, requested_ride
):
    api.login_as(verified_online_driver).post(accept(requested_ride))

    api.logout_user().login_as(second_driver)
    assert api.get(detail(requested_ride)).status_code == 404


def test_driver_cannot_accept_a_ride_assigned_to_another_driver(
    api, verified_online_driver, second_driver, requested_ride
):
    api.login_as(verified_online_driver).post(accept(requested_ride))

    api.logout_user().login_as(second_driver)
    assert api.post(accept(requested_ride)).status_code == 400

    requested_ride.refresh_from_db()
    assert requested_ride.driver_id == verified_online_driver.driver_profile.pk


def test_offline_driver_cannot_inspect_an_open_request(api, verified_online_driver, requested_ride):
    profile = verified_online_driver.driver_profile
    profile.is_online = False
    profile.save(update_fields=["is_online"])

    assert api.login_as(verified_online_driver).get(detail(requested_ride)).status_code == 404


def test_unauthenticated_requests_are_rejected(api, requested_ride):
    for url in (RIDES, ACTIVE, REQUESTS, DRIVER_ACTIVE, AVAILABILITY):
        assert api.get(url).status_code == 401, url
    assert api.get(detail(requested_ride)).status_code == 401


# ------------------------------------------------------------- notifications


def test_notifications_are_persisted_without_claiming_a_push(
    api, student, verified_online_driver, requested_ride
):
    from engagement.models import Notification

    api.login_as(verified_online_driver).post(accept(requested_ride))

    notifications = Notification.objects.filter(recipient=student).order_by("created_at")
    assert [n.title for n in notifications] == ["Ride requested", "Driver assigned"]
    # FCM is a later phase: nothing has been pushed.
    assert all(n.pushed_at is None for n in notifications)
    assert all(n.kind == "RIDE_UPDATE" for n in notifications)


@pytest.mark.parametrize("state", [domain.RIDE_ACCEPTED, domain.RIDE_CANCELLED])
def test_ride_state_is_never_set_to_an_illegal_value_by_the_api(
    api, verified_online_driver, requested_ride, state
):
    """Acceptance only ever produces ACCEPTED; nothing else is reachable here."""
    api.login_as(verified_online_driver).post(accept(requested_ride))
    requested_ride.refresh_from_db()
    assert requested_ride.state == domain.RIDE_ACCEPTED
