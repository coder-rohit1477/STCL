"""Read-side queries for the admin panel.

The panel is a **monitoring** surface. Everything in this module is a read: the
counts on the dashboard, the driver and student registers, the ride list. The
three things an admin can actually change live in the owning apps' services, so
there is one writer per concern and this module cannot become a second one:

* driver verification — `accounts.verification.approve` / `.reject`
* complaints          — `engagement.complaints.set_state`
* emergency alerts    — `safety.services.acknowledge` / `.resolve`

The app holds no models. It exists so the admin panel's HTTP surface has one
obvious home rather than being scattered across six apps.
"""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Avg, Count, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from accounts.models import DriverProfile, StudentProfile
from commute.models import FeePayment
from core import domain
from engagement import complaints as complaint_service
from engagement.models import Complaint, Rating
from payments.models import Payment, Subscription
from rides.models import Ride
from safety.models import SOSEvent

#: Ride states that mean "happening right now". A REQUESTED ride is deliberately
#: excluded: nobody is driving anywhere yet, so counting it as active would
#: overstate what is on the road.
ACTIVE_RIDE_STATES = (
    domain.RIDE_ACCEPTED,
    domain.RIDE_DRIVER_ARRIVING,
    domain.RIDE_IN_PROGRESS,
)


def _tally(queryset, field: str, values: list[str]) -> dict[str, int]:
    """One count per known value of `field`, zero-filled.

    Zero-filling matters: a dashboard that omits "pending: 0" reads as missing
    data rather than as good news.
    """
    rows = {row[field]: row["total"] for row in queryset.values(field).annotate(total=Count("pk"))}
    return {value: rows.get(value, 0) for value in values}


# ---------------------------------------------------------------- dashboard


def dashboard() -> dict:
    """The overview the SRS asks of the admin dashboard: users, rides, revenue.

    Every number is a live aggregate. Nothing here is a constant, and nothing is
    computed on a client.
    """
    verification_states = domain.values("verificationStates")
    ride_states = domain.values("rideStates")

    students = _tally(StudentProfile.objects.all(), "verification_state", verification_states)
    drivers = _tally(DriverProfile.objects.all(), "verification_state", verification_states)
    rides = _tally(Ride.objects.all(), "state", ride_states)

    return {
        "students": {
            "total": sum(students.values()),
            "verified": students[domain.VERIFICATION_VERIFIED],
            "pending": students[domain.VERIFICATION_PENDING],
            "rejected": students[domain.VERIFICATION_REJECTED],
        },
        "drivers": {
            "total": sum(drivers.values()),
            "verified": drivers[domain.VERIFICATION_VERIFIED],
            "pending": drivers[domain.VERIFICATION_PENDING],
            "rejected": drivers[domain.VERIFICATION_REJECTED],
            "online": DriverProfile.objects.filter(is_online=True).count(),
            # What the verification queue actually holds — PENDING drivers who
            # have handed something in. A driver who registered and submitted
            # nothing is waiting on themselves, not on the admin.
            "awaiting_review": DriverProfile.objects.filter(
                verification_state=domain.VERIFICATION_PENDING,
                documents_submitted_at__isnull=False,
            ).count(),
        },
        "rides": {
            "total": sum(rides.values()),
            "requested": rides[domain.RIDE_REQUESTED],
            "active": sum(rides[state] for state in ACTIVE_RIDE_STATES),
            "completed": rides[domain.RIDE_COMPLETED],
            "cancelled": rides[domain.RIDE_CANCELLED],
            "by_state": rides,
        },
        "revenue": revenue(),
        "sos": sos_counts(),
        "complaints": complaint_service.counts(),
        "generated_at": timezone.now(),
    }


def revenue() -> dict:
    """Money that actually settled, and what it settled.

    Only PAID payments count. PENDING is not revenue, and REFUNDED is reported
    separately rather than netted silently — an admin should see both numbers.

    `is_sandbox` is on the payload on purpose: no real money moved in this
    prototype, and the dashboard says so instead of implying a bank balance.
    """
    paid = Payment.objects.filter(state=domain.PAYMENT_PAID)
    refunded = Payment.objects.filter(state=domain.PAYMENT_REFUNDED)

    collected = paid.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    returned = refunded.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    splits = paid.aggregate(
        rides=Sum("amount", filter=Q(ride__isnull=False)),
        subscriptions=Sum("amount", filter=Q(subscription__isnull=False)),
    )

    return {
        "currency": "INR",
        "collected": collected,
        "refunded": returned,
        "from_rides": splits["rides"] or Decimal("0.00"),
        "from_subscriptions": splits["subscriptions"] or Decimal("0.00"),
        "payments_paid": paid.count(),
        "payments_pending": Payment.objects.filter(state=domain.PAYMENT_PENDING).count(),
        "payments_failed": Payment.objects.filter(state=domain.PAYMENT_FAILED).count(),
        "active_subscriptions": Subscription.objects.filter(
            state=domain.SUBSCRIPTION_ACTIVE
        ).count(),
        # Every payment in this phase is sandbox. Stated, not implied.
        "is_sandbox": not Payment.objects.filter(is_sandbox=False).exists(),
    }


def sos_counts() -> dict:
    """Emergency alert counts, split by whether anyone still has to act."""
    tally = _tally(SOSEvent.objects.all(), "state", domain.values("sosStates"))
    return {
        "total": sum(tally.values()),
        "open": sum(tally[state] for state in domain.OPEN_SOS_STATES),
        "triggered": tally[domain.SOS_TRIGGERED],
        "acknowledged": tally[domain.SOS_ACKNOWLEDGED],
        "resolved": tally[domain.SOS_RESOLVED],
    }


# ------------------------------------------------------------------ registers


def students(*, verification_state: str | None = None, search: str = ""):
    """The student register, newest first."""
    # How drivers rate the student, computed from the rows (as the driver
    # figures are), in subqueries so the ride and guardian counts above are
    # not multiplied by a third join.
    received = Rating.objects.filter(rated_user=OuterRef("user")).order_by().values("rated_user")
    rows = StudentProfile.objects.select_related("user").annotate(
        ride_count=Count("rides", distinct=True),
        guardian_count=Count("guardians", distinct=True),
        average_rating=Subquery(received.annotate(a=Avg("score")).values("a")[:1]),
        ratings_count=Coalesce(Subquery(received.annotate(n=Count("pk")).values("n")[:1]), 0),
    )
    if verification_state:
        rows = rows.filter(verification_state=verification_state)
    if search:
        rows = rows.filter(
            Q(user__full_name__icontains=search)
            | Q(user__phone__icontains=search)
            | Q(university_id__icontains=search)
        )
    return rows.order_by("-created_at")


def rides(*, state: str | None = None, search: str = ""):
    """The ride register, newest first.

    `state=ACTIVE` is a convenience for the panel's default tab — it maps to the
    three in-flight states rather than to a single one, so the admin does not
    have to know the state machine to answer "what is on the road right now".
    """
    rows = Ride.objects.select_related(
        "student",
        "student__user",
        "driver",
        "driver__user",
        "vehicle",
        "cancelled_by",
    )
    if state == "ACTIVE":
        rows = rows.filter(state__in=ACTIVE_RIDE_STATES)
    elif state:
        rows = rows.filter(state=state)
    if search:
        rows = rows.filter(
            Q(student__user__full_name__icontains=search)
            | Q(driver__user__full_name__icontains=search)
            | Q(pickup_address__icontains=search)
            | Q(dropoff_address__icontains=search)
        )
    return rows.order_by("-created_at")


def ride_detail(public_id) -> Ride:
    """One ride with everything the monitoring panel shows, or 404."""
    from rest_framework.exceptions import NotFound

    ride = (
        Ride.objects.select_related(
            "student",
            "student__user",
            "driver",
            "driver__user",
            "vehicle",
            "cancelled_by",
        )
        .filter(public_id=public_id)
        .first()
    )
    if ride is None:
        raise NotFound("No such ride.")
    return ride


def payments(*, state: str | None = None):
    """The payment ledger, newest first. Read-only — see the module docstring."""
    rows = Payment.objects.select_related("student", "student__user", "ride", "subscription")
    if state:
        rows = rows.filter(state=state)
    return rows.order_by("-created_at")


def fee_payments(*, state: str | None = None):
    """The monthly-fee ledger, newest first. Read-only, like `payments`.

    Its own ledger rather than rows mixed into `payments`: a fee settles a
    month's statement, a ride payment settles a ride, and each has fields the
    other lacks. Keeping them apart keeps both response shapes stable.
    """
    rows = FeePayment.objects.select_related("statement__student__user")
    if state:
        rows = rows.filter(state=state)
    return rows.order_by("-created_at")


def complaints(*, state: str | None = None):
    """The complaint queue, newest first.

    `state=OPEN_ONLY` narrows to complaints still needing attention, across both
    non-terminal states, for the same reason `rides(state="ACTIVE")` exists.
    """
    rows = Complaint.objects.select_related(
        "raised_by", "ride", "ride__student", "ride__student__user", "handled_by"
    )
    if state == "OPEN_ONLY":
        rows = rows.filter(state__in=domain.OPEN_COMPLAINT_STATES)
    elif state:
        rows = rows.filter(state=state)
    return rows.order_by("-created_at")
