"""Ride domain operations.

Business rules live here rather than in views so that the same guarantees apply
however a ride is created or accepted (API, management command, future admin
action).
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import OuterRef, Subquery
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from accounts.models import DriverProfile, StudentProfile
from core import domain
from engagement import services as engagement
from engagement.models import Notification, Rating
from rides import broadcast, tracking
from rides.models import Ride, RideLocationPing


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
    """Persist an in-app notification for one user.

    Delegates to `engagement.services` so there is a single writer of
    `Notification` rows. No push is sent — Firebase Cloud Messaging is a later
    phase and `pushed_at` stays null until then; clients re-fetch.
    """
    return engagement.notify(recipient, kind=kind, title=title, body=body, ride=ride)


def notify_ride_parties(
    ride: Ride,
    *,
    title: str,
    body: str,
    guardian_body: str | None = None,
) -> None:
    """Tell the student about a ride event, and their guardians too.

    Guardian fan-out lives here rather than inside `Ride`, so the lifecycle code
    stays unaware of what a guardian is and the state machine is untouched.
    Guardians who turned ride notifications off are skipped, and an unauthorised
    link is ignored entirely.
    """
    notify(
        ride.student.user,
        kind=domain.NOTIFICATION_RIDE_UPDATE,
        title=title,
        body=body,
        ride=ride,
    )
    engagement.notify_guardians_of_ride(
        ride.student,
        title=title,
        body=guardian_body or body,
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
        kind=domain.NOTIFICATION_RIDE_UPDATE,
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
    ride.save(update_fields=["driver", "vehicle", *Ride.TRANSITION_FIELDS, "updated_at"])
    broadcast.announce_changed(ride)

    notify_ride_parties(
        ride,
        title="Driver assigned",
        body=(f"{driver.user.full_name} has accepted your ride to {ride.dropoff_address}."),
        guardian_body=(
            f"{driver.user.full_name} has accepted "
            f"{ride.student.user.full_name}'s ride to {ride.dropoff_address}."
        ),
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


#: How many past trips the driver's history returns. A driver does a handful
#: of trips a day, so this is months of history in one bounded query.
DRIVER_HISTORY_LIMIT = 100


def trip_history_for(driver: DriverProfile, *, rater):
    """This driver's finished trips, newest first, each annotated with the
    score *this driver* gave the student (`my_rating_score`), or null.

    One query however many trips: the score is a subquery, not a lookup per
    row, and filtered by rater so a student's rating of the driver is never
    mistaken for the driver's own.
    """
    mine = Rating.objects.filter(ride=OuterRef("pk"), rated_by=rater)
    return (
        Ride.objects.filter(driver=driver, state__in=domain.TERMINAL_RIDE_STATES)
        .select_related("student", "student__user", "vehicle")
        .annotate(my_rating_score=Subquery(mine.values("score")[:1]))
        .order_by("-created_at")[:DRIVER_HISTORY_LIMIT]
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


# ---------------------------------------------------------------- lifecycle
#
# Every driver action below re-reads the ride under SELECT ... FOR UPDATE and
# re-checks ownership and state inside the transaction, so a stale client cannot
# advance a ride twice or act on one that moved on. The transition itself always
# goes through `Ride.transition_to`, which refuses anything the shared contract
# does not allow — these functions never write `state` directly.


def _locked_ride(ride_id: int) -> Ride:
    """Fetch a ride with its row locked for the rest of the transaction.

    `of=("self",)` locks only `rides_ride`. Without it, `select_related` on the
    nullable `driver` FK makes a LEFT OUTER JOIN and PostgreSQL rejects
    `FOR UPDATE` on the nullable side of an outer join.
    """
    return (
        Ride.objects.select_for_update(of=("self",))
        .select_related("student", "student__user", "driver", "driver__user")
        .get(pk=ride_id)
    )


def _assert_assigned_driver(ride: Ride, driver: DriverProfile) -> None:
    """The acting driver must be the one this ride is assigned to."""
    if ride.driver_id != driver.pk:
        # 404-style wording: a driver should not learn about others' rides.
        raise NotFound("No such ride.")


def _advance(
    *,
    ride_id: int,
    driver: DriverProfile,
    target: str,
    extra_fields: tuple[str, ...] = (),
) -> Ride:
    """Shared body for the driver's state-advancing actions."""
    ride = _locked_ride(ride_id)
    _assert_assigned_driver(ride, driver)
    ride.transition_to(target, save=False)
    ride.save(update_fields=[*Ride.TRANSITION_FIELDS, *extra_fields, "updated_at"])
    broadcast.announce_changed(ride)
    return ride


@transaction.atomic
def mark_arriving(*, ride_id: int, driver: DriverProfile) -> Ride:
    """Driver sets off towards the pickup point: ACCEPTED -> DRIVER_ARRIVING."""
    ride = _advance(ride_id=ride_id, driver=driver, target=domain.RIDE_DRIVER_ARRIVING)
    notify_ride_parties(
        ride,
        title="Driver on the way",
        body=f"{ride.driver.user.full_name} is heading to {ride.pickup_address}.",
    )
    return ride


@transaction.atomic
def mark_arrived(*, ride_id: int, driver: DriverProfile) -> Ride:
    """Driver reached the pickup point and is waiting.

    This stamps `arrived_at` and does **not** change `state`: the ride stays in
    DRIVER_ARRIVING. The six-state machine in the shared contract has no ARRIVED
    state, and arrival is a milestone within the approach rather than a new
    phase of the ride.
    """
    ride = _locked_ride(ride_id)
    _assert_assigned_driver(ride, driver)

    if ride.state != domain.RIDE_DRIVER_ARRIVING:
        raise RideUnavailable(
            "You can only mark arrival while you are on the way to the pickup "
            f"point (this ride is {ride.state})."
        )
    if ride.arrived_at is not None:
        raise RideUnavailable("You have already marked this ride as arrived.")

    ride.arrived_at = timezone.now()
    ride.save(update_fields=["arrived_at", "updated_at"])
    broadcast.announce_changed(ride)

    notify_ride_parties(
        ride,
        title="Your driver has arrived",
        body=f"{ride.driver.user.full_name} is waiting at {ride.pickup_address}.",
        guardian_body=(
            f"{ride.driver.user.full_name} has arrived to collect {ride.student.user.full_name}."
        ),
    )
    return ride


@transaction.atomic
def start_trip(*, ride_id: int, driver: DriverProfile) -> Ride:
    """Student is on board: DRIVER_ARRIVING -> IN_PROGRESS."""
    ride = _advance(ride_id=ride_id, driver=driver, target=domain.RIDE_IN_PROGRESS)
    notify_ride_parties(
        ride,
        title="Trip started",
        body=f"You are on your way to {ride.dropoff_address}.",
        guardian_body=(f"{ride.student.user.full_name} is on the way to {ride.dropoff_address}."),
    )
    return ride


@transaction.atomic
def complete_trip(*, ride_id: int, driver: DriverProfile) -> Ride:
    """Destination reached: IN_PROGRESS -> COMPLETED."""
    ride = _advance(ride_id=ride_id, driver=driver, target=domain.RIDE_COMPLETED)
    notify_ride_parties(
        ride,
        title="Ride complete",
        body=(f"You have arrived at {ride.dropoff_address}. Fare: INR {ride.fare_amount}."),
        guardian_body=(
            f"{ride.student.user.full_name} has arrived safely at {ride.dropoff_address}."
        ),
    )
    return ride


# ------------------------------------------------------------- cancellation


#: States a student may cancel from. IN_PROGRESS is deliberately absent — the
#: contract has no IN_PROGRESS -> CANCELLED edge, so a trip under way must be
#: completed rather than cancelled.
STUDENT_CANCELLABLE = (
    domain.RIDE_REQUESTED,
    domain.RIDE_ACCEPTED,
    domain.RIDE_DRIVER_ARRIVING,
)

#: A driver can only drop a ride they have taken on; an unassigned REQUESTED
#: ride is not theirs to cancel.
DRIVER_CANCELLABLE = (domain.RIDE_ACCEPTED, domain.RIDE_DRIVER_ARRIVING)


@transaction.atomic
def cancel_ride(*, ride_id: int, actor, reason: str = "") -> Ride:
    """Cancel a ride on behalf of its student or its assigned driver.

    Authorization is by relationship, not just role: a student may cancel only
    their own ride, and a driver only a ride assigned to them. Anyone else gets
    a 404 rather than a 403, so a stranger cannot probe for ride ids.
    """
    ride = _locked_ride(ride_id)

    if actor.is_student:
        student = getattr(actor, "student_profile", None)
        if student is None or ride.student_id != student.pk:
            raise NotFound("No such ride.")
        allowed = STUDENT_CANCELLABLE
        who = "student"
    elif actor.is_driver:
        driver = getattr(actor, "driver_profile", None)
        if driver is None or ride.driver_id != driver.pk:
            raise NotFound("No such ride.")
        allowed = DRIVER_CANCELLABLE
        who = "driver"
    else:
        raise PermissionDenied("Only a student or the assigned driver can cancel a ride.")

    if ride.state not in allowed:
        if ride.is_terminal:
            raise RideUnavailable(
                f"This ride is already {ride.state.lower()} and cannot be cancelled."
            )
        raise RideUnavailable(
            f"A {who} cannot cancel a ride that is {ride.state}. "
            f"Cancellable states: {', '.join(allowed)}."
        )

    ride.cancelled_by = actor
    ride.transition_to(domain.RIDE_CANCELLED, reason=reason, save=False)
    ride.save(update_fields=[*Ride.TRANSITION_FIELDS, "cancelled_by", "updated_at"])
    broadcast.announce_changed(ride)

    # Tell the other party, when there is one.
    if who == "student" and ride.driver_id is not None:
        notify(
            ride.driver.user,
            kind=domain.NOTIFICATION_RIDE_UPDATE,
            title="Ride cancelled",
            body=f"{ride.student.user.full_name} cancelled the ride to {ride.dropoff_address}.",
            ride=ride,
        )
    elif who == "driver":
        notify(
            ride.student.user,
            kind=domain.NOTIFICATION_RIDE_UPDATE,
            title="Driver cancelled",
            body="Your driver cancelled. You can book another ride.",
            ride=ride,
        )
    return ride


# ---------------------------------------------------------------- tracking


def _assert_trackable(ride: Ride) -> None:
    if not ride.is_trackable:
        raise RideUnavailable(
            f"Location can only be recorded while a ride is under way (this ride is {ride.state})."
        )


@transaction.atomic
def record_location(
    *,
    ride_id: int,
    driver: DriverProfile,
    latitude,
    longitude,
    is_simulated: bool = False,
) -> RideLocationPing:
    """Persist one driver location sample.

    This is the path a real device uses. The simulated feed calls it too, with
    `is_simulated=True`, so both produce identical rows and the student app
    cannot tell them apart — which is the point.
    """
    ride = _locked_ride(ride_id)
    _assert_assigned_driver(ride, driver)
    _assert_trackable(ride)

    ping = RideLocationPing.objects.create(
        ride=ride,
        latitude=latitude,
        longitude=longitude,
        recorded_at=timezone.now(),
        is_simulated=is_simulated,
    )
    broadcast.announce_changed(ride)
    return ping


@transaction.atomic
def simulate_next_location(*, ride_id: int, driver: DriverProfile) -> RideLocationPing:
    """Advance the controlled simulated feed by one deterministic step.

    The next point is a pure function of the ride's route and the number of
    simulated pings already recorded on this leg, so a demo replays identically
    every time. The row is written to the database like any other ping.
    """
    ride = _locked_ride(ride_id)
    _assert_assigned_driver(ride, driver)
    _assert_trackable(ride)

    steps_taken = simulated_steps_on_current_leg(ride)
    latitude, longitude, _ = tracking.next_simulated_point(ride, steps_taken)

    ping = RideLocationPing.objects.create(
        ride=ride,
        latitude=latitude,
        longitude=longitude,
        recorded_at=timezone.now(),
        is_simulated=True,
    )
    broadcast.announce_changed(ride)
    return ping


def simulated_steps_on_current_leg(ride: Ride) -> int:
    """How many simulated pings belong to the ride's current leg.

    Legs are separated by the moment the ride entered its current state, so the
    approach trail does not inflate progress once the trip itself begins.
    """
    since = {
        domain.RIDE_DRIVER_ARRIVING: ride.arriving_at,
        domain.RIDE_IN_PROGRESS: ride.started_at,
    }.get(ride.state)

    pings = RideLocationPing.objects.filter(ride=ride, is_simulated=True)
    if since is not None:
        pings = pings.filter(recorded_at__gte=since)
    return pings.count()


def latest_location(ride: Ride) -> RideLocationPing | None:
    """Most recent ping for a ride, or None if it has never reported."""
    return RideLocationPing.objects.filter(ride=ride).order_by("-recorded_at").first()


def location_trail(ride: Ride, limit: int = 25):
    """Recent pings, oldest first, so a client can draw the path travelled."""
    recent = list(RideLocationPing.objects.filter(ride=ride).order_by("-recorded_at")[:limit])
    return list(reversed(recent))
