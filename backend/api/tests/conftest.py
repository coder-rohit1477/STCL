"""Shared fixtures for the STCL backend test suite."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model

from accounts.models import DriverProfile, StudentProfile
from core import domain

User = get_user_model()


@pytest.fixture
def student(db):
    user = User.objects.create_user(
        phone="+919000000001",
        password="demo-pass-1234",
        full_name="Sarah Student",
        role=domain.ROLE_STUDENT,
    )
    StudentProfile.objects.create(user=user, university_id="MUJ2427010001")
    return user


@pytest.fixture
def driver(db):
    user = User.objects.create_user(
        phone="+919000000002",
        password="demo-pass-1234",
        full_name="David Driver",
        role=domain.ROLE_DRIVER,
    )
    DriverProfile.objects.create(user=user, licence_number="RJ14-2026-0001")
    return user


@pytest.fixture
def ride(db, student, driver):
    from rides.models import Ride

    return Ride.objects.create(
        student=student.student_profile,
        driver=driver.driver_profile,
        pickup_address="Manipal University Jaipur, Gate 1",
        pickup_latitude="26.843100",
        pickup_longitude="75.565100",
        dropoff_address="Vaishali Nagar, Jaipur",
        dropoff_latitude="26.909700",
        dropoff_longitude="75.742500",
        fare_amount="150.00",
    )


@pytest.fixture
def verified_online_driver(driver):
    """A driver who satisfies both SRS preconditions for accepting rides."""
    from django.utils import timezone

    profile = driver.driver_profile
    profile.verification_state = "VERIFIED"
    profile.verified_at = timezone.now()
    profile.is_online = True
    profile.save(update_fields=["verification_state", "verified_at", "is_online"])
    return driver


@pytest.fixture
def second_driver(db):
    """A second verified, online driver — used for the acceptance race test."""
    from django.utils import timezone

    user = User.objects.create_user(
        phone="+919000000003",
        password="demo-pass-1234",
        full_name="Rival Driver",
        role=domain.ROLE_DRIVER,
    )
    DriverProfile.objects.create(
        user=user,
        licence_number="RJ14-2026-0002",
        verification_state="VERIFIED",
        verified_at=timezone.now(),
        is_online=True,
    )
    return user


@pytest.fixture
def other_student(db):
    """A second student, for cross-tenant isolation tests."""
    user = User.objects.create_user(
        phone="+919000000004",
        password="demo-pass-1234",
        full_name="Other Student",
        role=domain.ROLE_STUDENT,
    )
    StudentProfile.objects.create(user=user, university_id="MUJ2427010004")
    return user


@pytest.fixture
def vehicle(db, verified_online_driver):
    from fleet.models import Vehicle

    return Vehicle.objects.create(
        driver=verified_online_driver.driver_profile,
        registration_number="RJ14-CA-9999",
        make="Maruti Suzuki",
        model="Dzire",
        colour="White",
        verification_state="VERIFIED",
        is_active=True,
    )


@pytest.fixture
def api():
    """An unauthenticated DRF client with a helper to sign in as a user."""
    from rest_framework.test import APIClient

    class Client(APIClient):
        def login_as(self, user):
            response = self.post(
                "/api/v1/auth/token/",
                {"phone": user.phone, "password": "demo-pass-1234"},
            )
            assert response.status_code == 200, response.content
            self.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['access']}")
            return self

        def logout_user(self):
            self.credentials()
            return self

    return Client()


TRIP = {
    "pickup_address": "MUJ Gate 1",
    "pickup_latitude": "26.843100",
    "pickup_longitude": "75.565100",
    "dropoff_address": "Vaishali Nagar, Jaipur",
    "dropoff_latitude": "26.909700",
    "dropoff_longitude": "75.742500",
}


@pytest.fixture
def trip():
    """Reusable pickup/drop-off payload."""
    return dict(TRIP)


@pytest.fixture
def requested_ride(db, student, trip, api):
    """A ride created through the API, left in REQUESTED."""
    response = api.login_as(student).post("/api/v1/rides/", {"ride_type": "NOW", **trip})
    assert response.status_code == 201, response.content
    api.logout_user()
    from rides.models import Ride

    return Ride.objects.get(public_id=response.json()["id"])


# --- Phase 2 lifecycle fixtures -------------------------------------------
#
# Each builds on the previous one through the real service functions, so a
# fixture can never place a ride in a state the state machine forbids.


@pytest.fixture
def accepted_ride(db, requested_ride, verified_online_driver, vehicle):
    from rides import services

    return services.accept_ride(
        ride_id=requested_ride.pk, driver=verified_online_driver.driver_profile
    )


@pytest.fixture
def arriving_ride(db, accepted_ride, verified_online_driver):
    from rides import services

    return services.mark_arriving(
        ride_id=accepted_ride.pk, driver=verified_online_driver.driver_profile
    )


@pytest.fixture
def in_progress_ride(db, arriving_ride, verified_online_driver):
    from rides import services

    return services.start_trip(
        ride_id=arriving_ride.pk, driver=verified_online_driver.driver_profile
    )


@pytest.fixture
def completed_ride(db, in_progress_ride, verified_online_driver):
    from rides import services

    return services.complete_trip(
        ride_id=in_progress_ride.pk, driver=verified_online_driver.driver_profile
    )


# --- Phase 3 fixtures ------------------------------------------------------


@pytest.fixture
def admin_user(db):
    """An admin who works the SOS queue."""
    return User.objects.create_user(
        phone="+919000000005",
        password="demo-pass-1234",
        full_name="Asha Admin",
        role=domain.ROLE_ADMIN,
        is_staff=True,
    )


@pytest.fixture
def guardian_user(db):
    """A registered guardian account with no links yet."""
    return User.objects.create_user(
        phone="+919000000006",
        password="demo-pass-1234",
        full_name="Meera Guardian",
        role=domain.ROLE_GUARDIAN,
    )


@pytest.fixture
def other_guardian_user(db):
    """A second guardian, for isolation tests."""
    return User.objects.create_user(
        phone="+919000000007",
        password="demo-pass-1234",
        full_name="Nosy Guardian",
        role=domain.ROLE_GUARDIAN,
    )


@pytest.fixture
def guardian_link(db, student, guardian_user):
    """An authorised link between `guardian_user` and `student`."""
    from django.utils import timezone

    from accounts.models import Guardian

    return Guardian.objects.create(
        user=guardian_user,
        student=student.student_profile,
        relationship="Mother",
        can_view_live_location=True,
        receives_ride_notifications=True,
        receives_sos_alerts=True,
        authorised_at=timezone.now(),
    )


@pytest.fixture
def unauthorised_guardian_link(db, student, other_guardian_user):
    """A link that was never authorised — it must confer nothing."""
    from accounts.models import Guardian

    return Guardian.objects.create(
        user=other_guardian_user,
        student=student.student_profile,
        relationship="Uncle",
        authorised_at=None,
    )


@pytest.fixture
def emergency_contact(db, student):
    from safety.models import EmergencyContact

    return EmergencyContact.objects.create(
        user=student,
        name="Meera Sharma",
        phone="+919000000505",
        relationship="Mother",
        priority=1,
    )
