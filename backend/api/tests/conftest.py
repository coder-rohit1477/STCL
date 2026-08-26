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
