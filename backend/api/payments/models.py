"""Payments and monthly ride subscriptions.

Both entities carry their own lifecycle, deliberately separate from the ride
state machine: a payment succeeding or failing never moves a ride, and a ride
completing never changes a payment. `Ride.transition_to` is not imported here.

**No card data is ever stored.** The only gateway material persisted is the
order id, the payment id and the signature the gateway returned — the values
needed to verify a result server-side. Card numbers, CVVs and credentials never
reach this application.
"""

from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from accounts.models import StudentProfile
from core import domain
from core.exceptions import InvalidStateTransition
from core.models import TimeStampedModel
from rides.models import Ride


class Subscription(TimeStampedModel):
    """A monthly commute plan covering a student's recurring rides.

    Starts PENDING and only becomes ACTIVE once a payment has been verified
    server-side — see `payments.services.activate_subscription`.
    """

    student = models.ForeignKey(
        StudentProfile, on_delete=models.CASCADE, related_name="subscriptions"
    )
    state = models.CharField(
        max_length=16,
        choices=domain.SUBSCRIPTION_STATE_CHOICES,
        default=domain.SUBSCRIPTION_PENDING,
    )

    # -- the recurring route ------------------------------------------------
    pickup_address = models.CharField(max_length=255, default="")
    pickup_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    pickup_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    dropoff_address = models.CharField(max_length=255, default="")
    dropoff_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    dropoff_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    # -- the schedule -------------------------------------------------------
    weekdays = models.JSONField(
        default=list,
        help_text="Days the commute runs, e.g. ['MON','TUE']. Values from the shared contract.",
    )
    pickup_time = models.TimeField(
        null=True, blank=True, help_text="Local time the commute leaves."
    )

    period_start = models.DateField()
    period_end = models.DateField()
    rides_included = models.PositiveIntegerField(
        default=0, help_text="0 means unlimited within the period."
    )
    rides_used = models.PositiveIntegerField(default=0)
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    activated_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "payments_subscription"
        indexes = [
            models.Index(fields=["student", "state"], name="subscription_student_idx"),
        ]

    def __str__(self) -> str:
        return f"Subscription {self.period_start}..{self.period_end} [{self.state}]"

    @property
    def has_remaining_rides(self) -> bool:
        if self.rides_included == 0:
            return True
        return self.rides_used < self.rides_included

    @property
    def is_active(self) -> bool:
        return self.state == domain.SUBSCRIPTION_ACTIVE

    @property
    def allowed_transitions(self) -> list[str]:
        return domain.allowed_subscription_transitions(self.state)

    @property
    def schedule_summary(self) -> str:
        """ "MON, WED, FRI at 08:30" — one line for a card."""
        days = ", ".join(self.weekdays) if self.weekdays else "No days chosen"
        if self.pickup_time is None:
            return days
        return f"{days} at {self.pickup_time:%H:%M}"

    #: How far a ride's endpoints may sit from the plan's and still count as the
    #: same route, in kilometres. Matching on coordinates rather than address
    #: text is deliberate: "Vaishali Nagar" and "Vaishali Nagar, Jaipur" are the
    #: same place to a student, and a display string is the wrong key for a
    #: pricing decision. A quarter-kilometre is tight enough that two genuinely
    #: different stops never collide.
    ROUTE_MATCH_KM = Decimal("0.25")

    def covers(self, ride: Ride) -> bool:
        """Whether this subscription may pay for `ride`.

        Active, within its period, with rides left, and on the same route.

        The period is a pair of **local** dates — `services.month_window` builds
        them from `timezone.localdate()`, `expire_due_subscriptions` compares
        against it, and `pickup_time` above is documented as the local time the
        commute leaves. So the ride's date is taken locally too.

        `.date()` on an aware datetime would give the *UTC* date instead, which
        in IST is a day behind for any pickup between 00:00 and 05:30. A plan
        bought on the 7th then stopped covering a ride booked minutes into the
        7th, and the student was told no active plan covered it.
        """
        if not self.is_active or not self.has_remaining_rides:
            return False

        ride_date = timezone.localdate(ride.pickup_at)
        if not (self.period_start <= ride_date <= self.period_end):
            return False

        return self._same_route(ride)

    def _same_route(self, ride: Ride) -> bool:
        return self.matches_route(
            pickup_latitude=ride.pickup_latitude,
            pickup_longitude=ride.pickup_longitude,
            dropoff_latitude=ride.dropoff_latitude,
            dropoff_longitude=ride.dropoff_longitude,
        )

    def matches_route(
        self,
        *,
        pickup_latitude,
        pickup_longitude,
        dropoff_latitude,
        dropoff_longitude,
    ) -> bool:
        """Both endpoints within `ROUTE_MATCH_KM` of this plan's."""
        if self.pickup_latitude is None or self.dropoff_latitude is None:
            # A plan with no coordinates cannot be matched safely.
            return False

        from rides import tracking

        pickup_gap = tracking.distance_km(
            (self.pickup_latitude, self.pickup_longitude),
            (pickup_latitude, pickup_longitude),
        )
        dropoff_gap = tracking.distance_km(
            (self.dropoff_latitude, self.dropoff_longitude),
            (dropoff_latitude, dropoff_longitude),
        )
        return pickup_gap <= self.ROUTE_MATCH_KM and dropoff_gap <= self.ROUTE_MATCH_KM

    TRANSITION_FIELDS = ("state", "activated_at", "cancelled_at")

    def transition_to(self, target: str, *, save: bool = True) -> None:
        """Move the subscription to `target`, refusing an illegal move."""
        if target not in dict(domain.SUBSCRIPTION_STATE_CHOICES):
            raise ValidationError(f"{target!r} is not a known subscription state.")
        if not domain.can_transition_subscription(self.state, target):
            raise InvalidStateTransition(self.state, target, self.allowed_transitions)

        now = timezone.now()
        self.state = target
        if target == domain.SUBSCRIPTION_ACTIVE:
            self.activated_at = now
        elif target == domain.SUBSCRIPTION_CANCELLED:
            self.cancelled_at = now

        if save:
            self.save(update_fields=[*self.TRANSITION_FIELDS, "updated_at"])


class Payment(TimeStampedModel):
    """A single transaction — a one-off ride fare or a subscription charge.

    Exactly one of `ride` or `subscription` is set. The amount is always
    computed server-side; a client never chooses what it pays.
    """

    student = models.ForeignKey(StudentProfile, on_delete=models.PROTECT, related_name="payments")
    ride = models.ForeignKey(
        Ride, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments"
    )
    subscription = models.ForeignKey(
        Subscription,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payments",
    )
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    method = models.CharField(
        max_length=16,
        choices=domain.PAYMENT_METHOD_CHOICES,
        default=domain.PAYMENT_METHOD_UPI,
    )
    state = models.CharField(
        max_length=16,
        choices=domain.PAYMENT_STATE_CHOICES,
        default=domain.PAYMENT_PENDING,
        db_index=True,
    )

    # -- gateway material, and nothing more --------------------------------
    provider = models.CharField(
        max_length=20,
        default="SANDBOX",
        help_text="Which provider issued the order: RAZORPAY or SANDBOX.",
    )
    razorpay_order_id = models.CharField(max_length=64, blank=True, db_index=True)
    razorpay_payment_id = models.CharField(max_length=64, blank=True)
    razorpay_signature = models.CharField(
        max_length=255,
        blank=True,
        help_text="Signature the gateway returned, kept so a verification can be audited.",
    )
    is_sandbox = models.BooleanField(default=True, help_text="True for test-mode transactions.")
    verified_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the server verified the gateway signature.",
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    refunded_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "payments_payment"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="payment_amount_positive"
            ),
            # A payment settles exactly one thing.
            models.CheckConstraint(
                condition=(
                    models.Q(ride__isnull=False, subscription__isnull=True)
                    | models.Q(ride__isnull=True, subscription__isnull=False)
                ),
                name="payment_settles_exactly_one",
            ),
        ]
        indexes = [
            models.Index(fields=["student", "-created_at"], name="payment_student_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.currency} {self.amount} [{self.state}]"

    @property
    def is_settled(self) -> bool:
        return self.state in domain.TERMINAL_PAYMENT_STATES

    @property
    def is_paid(self) -> bool:
        return self.state == domain.PAYMENT_PAID

    @property
    def allowed_transitions(self) -> list[str]:
        return domain.allowed_payment_transitions(self.state)

    @property
    def settles(self) -> str:
        return "RIDE" if self.ride_id else "SUBSCRIPTION"

    @property
    def reference(self) -> str:
        """A short human-quotable reference for a receipt."""
        return str(self.public_id).split("-")[0].upper()

    #: Amount in the smallest currency unit, which is what gateways expect.
    @property
    def amount_minor(self) -> int:
        return int(self.amount * 100)

    TRANSITION_FIELDS = (
        "state",
        "paid_at",
        "refunded_at",
        "failure_reason",
        "verified_at",
    )

    def transition_to(self, target: str, *, reason: str = "", save: bool = True) -> None:
        """Move the payment to `target`, refusing an illegal move.

        Never touches the ride or subscription it settles — callers do that
        explicitly, so a payment outcome cannot silently move another entity.
        """
        if target not in dict(domain.PAYMENT_STATE_CHOICES):
            raise ValidationError(f"{target!r} is not a known payment state.")
        if not domain.can_transition_payment(self.state, target):
            raise InvalidStateTransition(self.state, target, self.allowed_transitions)

        now = timezone.now()
        self.state = target
        if target == domain.PAYMENT_PAID:
            self.paid_at = now
            self.verified_at = now
        elif target == domain.PAYMENT_FAILED:
            self.failure_reason = reason
        elif target == domain.PAYMENT_REFUNDED:
            self.refunded_at = now

        if save:
            self.save(update_fields=[*self.TRANSITION_FIELDS, "updated_at"])
