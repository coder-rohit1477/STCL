"""Ride domain operations.

Business rules live here rather than in views so that the same guarantees apply
however a ride is created or accepted (API, management command, future admin
action).
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import DriverProfile, StudentProfile
from core import domain
from engagement.models import Notification
from rides.models import Ride


class RideUnavailable(ValidationError):
    """The ride can no longer be accepted — someone else took it, or it moved on.

    A 400-family response is correct here: the request was well-formed but the
    ride is no longer in an acceptable state.
    """

    default_code = "ride_unavailable"


def notify(
    recipient,
    *,
    kind: str,
    title: str,
    body: str,
    ride: Ride | None = None,
) -> Notification:
    """Persist an in-app notification.

    This writes a database row only. No push is sent — Firebase Cloud Messaging
    is a later phase, and `Notification.pushed_at` stays null until then. Clients
    surface state changes by re-fetching.
    """
    return Notification.objects.create(
        recipient=recipient,
        kind=kind,
        title=title,
        body=body,
        ride=ride,
    )


@transaction.atomic
def create_ride(
    *,
    student: StudentProfile,
    ride_type: str,
    pickup_address: str,
    pickup_latitude,
    pickup_longitude,
    dropoff_address: str,
    dropoff_latitude,
    dropoff_longitude,
    scheduled_for=None,
    fare_amount,
) -> Ride:
    """Create a ride in REQUESTED state.

    The fare is computed by the caller (the serializer, from `rides.fares`) and
    stored on the record, so the amount the student confirmed is the amount
    persisted — it is never recalculated later.
    """
    ride = Ride.objects.create(
        student=student,
        ride_type=ride_type,
        state=domain.RIDE_REQUESTED,
        pickup_address=pickup_address,
        pickup_latitude=pickup_latitude,
        pickup_longitude=pickup_longitude,
        dropoff_address=dropoff_address,
        dropoff_latitude=dropoff_latitude,
        dropoff_longitude=dropoff_longitude,
        scheduled_for=scheduled_for,
        fare_amount=fare_amount,
    )

    notify(
        student.user,
        kind="RIDE_UPDATE",
        title="Ride requested",
        body=(f"Looking for a driver from {ride.pickup_address} to {ride.dropoff_address}."),
        ride=ride,
    )
    return ride


def available_rides_for(driver: DriverProfile):
    """Requested, unassigned rides a verified online driver may accept.

    Ordered soonest-first so the driver sees the most urgent request at the top.
    """
    return (
        Ride.objects.filter(state=domain.RIDE_REQUESTED, driver__isnull=True)
        .select_related("student", "student__user")
        .order_by("scheduled_for", "created_at")
    )


def assert_driver_can_accept(driver: DriverProfile) -> None:
    """Guard the two SRS preconditions for accepting work."""
    if not driver.is_verified:
        raise PermissionDenied(
            "Your documents are still pending admin verification, so you cannot accept rides yet."
        )
    if not driver.is_online:
        raise PermissionDenied("Go online before accepting rides.")


@transaction.atomic
def accept_ride(*, ride_id: int, driver: DriverProfile) -> Ride:
    """Assign `ride` to `driver` and move REQUESTED -> ACCEPTED.

    Concurrency: the row is re-read under `SELECT ... FOR UPDATE` before any
    check, so two drivers racing on the same ride serialise. The loser sees the
    ride already assigned and gets a clear error rather than silently stealing
    it.
    """
    assert_driver_can_accept(driver)

    ride = (
        Ride.objects.select_for_update().select_related("student", "student__user").get(pk=ride_id)
    )

    if ride.driver_id is not None:
        if ride.driver_id == driver.pk:
            raise RideUnavailable("You have already accepted this ride.")
        raise RideUnavailable("Another driver has already accepted this ride.")

    if ride.state != domain.RIDE_REQUESTED:
        raise RideUnavailable(f"This ride is no longer open for acceptance (it is {ride.state}).")

    ride.driver = driver
    ride.vehicle = driver.vehicles.filter(is_active=True).first()
    ride.transition_to(domain.RIDE_ACCEPTED, save=False)
    ride.save(
        update_fields=[
            "driver",
            "vehicle",
            "state",
            "accepted_at",
            "updated_at",
        ]
    )

    notify(
        ride.student.user,
        kind="RIDE_UPDATE",
        title="Driver assigned",
        body=(f"{driver.user.full_name} has accepted your ride to {ride.dropoff_address}."),
        ride=ride,
    )
    return ride


def active_rides_for(driver: DriverProfile):
    """Rides assigned to this driver that are still in flight."""
    return (
        Ride.objects.filter(driver=driver)
        .exclude(state__in=domain.TERMINAL_RIDE_STATES)
        .select_related("student", "student__user", "vehicle")
        .order_by("scheduled_for", "created_at")
    )


def validate_schedule(ride_type: str, scheduled_for):
    """Normalise and validate the pickup time for a booking type.

    NOW rides carry no `scheduled_for` — their pickup time is `created_at`,
    exposed through `Ride.pickup_at`. SCHEDULED rides require a future time.
    """
    if ride_type == domain.RIDE_TYPE_SCHEDULED:
        if scheduled_for is None:
            raise ValidationError(
                {"scheduled_for": "A pickup date and time is required for a scheduled ride."}
            )
        if scheduled_for <= timezone.now():
            raise ValidationError({"scheduled_for": "Pickup time must be in the future."})
        return scheduled_for

    if ride_type == domain.RIDE_TYPE_NOW:
        # Ignore any value the client sent; a Book Now ride departs immediately.
        return None

    raise ValidationError({"ride_type": f"{ride_type} bookings are not supported in this phase."})
