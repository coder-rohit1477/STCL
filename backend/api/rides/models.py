"""Ride booking and the ride state machine.

Phase 0 scope: the entity, its transition guard and the location-ping table.
Matching/pricing/dispatch logic arrives in a later phase.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from accounts.models import DriverProfile, StudentProfile
from core import domain
from core.exceptions import InvalidStateTransition
from core.models import TimeStampedModel
from fleet.models import Vehicle


class Ride(TimeStampedModel):
    """A single trip request and its lifecycle.

    State changes must go through `transition_to()` so an invalid move (for
    example COMPLETED -> REQUESTED) can never be persisted.
    """

    student = models.ForeignKey(StudentProfile, on_delete=models.PROTECT, related_name="rides")
    driver = models.ForeignKey(
        DriverProfile,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rides",
    )
    vehicle = models.ForeignKey(
        Vehicle, null=True, blank=True, on_delete=models.SET_NULL, related_name="rides"
    )

    ride_type = models.CharField(
        max_length=16, choices=domain.RIDE_TYPE_CHOICES, default=domain.RIDE_TYPE_NOW
    )
    state = models.CharField(
        max_length=20,
        choices=domain.RIDE_STATE_CHOICES,
        default=domain.RIDE_REQUESTED,
        db_index=True,
    )

    pickup_address = models.CharField(max_length=255)
    pickup_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    pickup_longitude = models.DecimalField(max_digits=9, decimal_places=6)
    dropoff_address = models.CharField(max_length=255)
    dropoff_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    dropoff_longitude = models.DecimalField(max_digits=9, decimal_places=6)

    scheduled_for = models.DateTimeField(
        null=True, blank=True, help_text="Set for SCHEDULED and SUBSCRIPTION rides."
    )
    fare_amount = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Fixed fare per the SRS — no surge pricing in this phase.",
    )

    # -- lifecycle timestamps ----------------------------------------------
    accepted_at = models.DateTimeField(null=True, blank=True)
    arriving_at = models.DateTimeField(
        null=True, blank=True, help_text="Driver set off towards the pickup point."
    )
    arrived_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=(
            "Driver reached the pickup point and is waiting. A milestone within "
            "DRIVER_ARRIVING, not a separate state — the ride state machine is "
            "the six states in the shared contract."
        ),
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=255, blank=True)
    cancelled_by = models.ForeignKey(
        "accounts.User",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rides_cancelled",
        help_text="Who cancelled — a student and a driver cancelling differ.",
    )

    class Meta(TimeStampedModel.Meta):
        db_table = "rides_ride"
        indexes = [
            models.Index(fields=["state", "-created_at"], name="ride_state_created_idx"),
            # Serves the driver's "my active rides" query.
            models.Index(fields=["driver", "state"], name="ride_driver_state_idx"),
            # Serves the student's ride history.
            models.Index(fields=["student", "-created_at"], name="ride_student_idx"),
        ]

    def __str__(self) -> str:
        return f"Ride {self.public_id} [{self.state}]"

    @property
    def pickup_at(self):
        """Effective pickup time.

        SCHEDULED rides carry an explicit `scheduled_for`; a NOW ride departs
        when it was booked, so its pickup time is `created_at`. Clients read this
        instead of branching on `ride_type`.
        """
        return self.scheduled_for or self.created_at

    @property
    def has_arrived(self) -> bool:
        """Driver is waiting at the pickup point (still in DRIVER_ARRIVING)."""
        return self.arrived_at is not None and self.state == domain.RIDE_DRIVER_ARRIVING

    @property
    def is_trackable(self) -> bool:
        """True while live driver location is meaningful.

        Before the driver sets off there is nothing to track, and once the ride
        is terminal the trail is history rather than a live feed.
        """
        return self.state in (domain.RIDE_DRIVER_ARRIVING, domain.RIDE_IN_PROGRESS)

    # -- state machine ------------------------------------------------------
    @property
    def is_terminal(self) -> bool:
        return self.state in domain.TERMINAL_RIDE_STATES

    @property
    def allowed_transitions(self) -> list[str]:
        return domain.allowed_transitions(self.state)

    def can_transition_to(self, target: str) -> bool:
        return domain.can_transition(self.state, target)

    def transition_to(self, target: str, *, reason: str = "", save: bool = True) -> None:
        """Move the ride to `target`, refusing any illegal transition.

        Raises InvalidStateTransition (HTTP 409) rather than silently writing a
        bad state, so the demo can never show a ride in an impossible state.
        """
        if target not in dict(domain.RIDE_STATE_CHOICES):
            raise ValidationError(f"{target!r} is not a known ride state.")
        if not self.can_transition_to(target):
            raise InvalidStateTransition(self.state, target, self.allowed_transitions)

        now = timezone.now()
        self.state = target
        if target == domain.RIDE_ACCEPTED:
            self.accepted_at = now
        elif target == domain.RIDE_DRIVER_ARRIVING:
            self.arriving_at = now
        elif target == domain.RIDE_IN_PROGRESS:
            self.started_at = now
        elif target == domain.RIDE_COMPLETED:
            self.completed_at = now
        elif target == domain.RIDE_CANCELLED:
            self.cancelled_at = now
            self.cancellation_reason = reason

        if save:
            self.save(update_fields=[*self.TRANSITION_FIELDS, "updated_at"])

    #: Fields `transition_to` may write. Callers that need to persist extra
    #: columns in the same save (driver assignment, cancelling actor) pass
    #: `save=False` and include these in their own `update_fields`.
    TRANSITION_FIELDS = (
        "state",
        "accepted_at",
        "arriving_at",
        "started_at",
        "completed_at",
        "cancelled_at",
        "cancellation_reason",
    )


class RideLocationPing(TimeStampedModel):
    """Driver location samples for live tracking.

    For the demo these may be produced by a simulated driver feed; the shape is
    identical to what a real device would post, so the UI behaves the same.
    """

    ride = models.ForeignKey(Ride, on_delete=models.CASCADE, related_name="pings")
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    recorded_at = models.DateTimeField(default=timezone.now, db_index=True)
    is_simulated = models.BooleanField(
        default=False, help_text="True when generated by the demo location feed."
    )

    class Meta(TimeStampedModel.Meta):
        db_table = "rides_location_ping"
        ordering = ("-recorded_at",)
        indexes = [
            # Serves "latest ping for this ride" and the trail query.
            models.Index(fields=["ride", "-recorded_at"], name="ping_ride_recorded_idx"),
        ]

    def __str__(self) -> str:
        return f"Ping {self.latitude},{self.longitude} @ {self.recorded_at:%H:%M:%S}"


class Geofence(TimeStampedModel):
    """A named circular zone constraining valid pickup/drop-off points.

    The SRS lists geofencing as a functional requirement; a centre plus radius
    keeps the demo simple while still rejecting out-of-zone bookings later.
    """

    name = models.CharField(max_length=100, unique=True)
    centre_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    centre_longitude = models.DecimalField(max_digits=9, decimal_places=6)
    radius_metres = models.PositiveIntegerField(default=5000)
    is_active = models.BooleanField(default=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "rides_geofence"

    def __str__(self) -> str:
        return f"{self.name} ({self.radius_metres} m)"
