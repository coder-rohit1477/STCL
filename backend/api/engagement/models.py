"""Notifications, ratings and complaints.

Notification is a persisted entity rather than a transient UI toast: the SRS
requires ride reminders, payment reminders and an admin-visible history, none of
which survive if notifications only exist on the device.
"""

from __future__ import annotations

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.models import User
from core import domain
from core.models import TimeStampedModel
from rides.models import Ride

#: Shared field arguments for a per-category rating score. Every category is
#: optional and, like the overall score, sits on a 1-5 scale.
RATING_CATEGORY = {
    "null": True,
    "blank": True,
    "validators": [MinValueValidator(1), MaxValueValidator(5)],
}


class Notification(TimeStampedModel):
    """An in-app / push notification addressed to one user."""

    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=20, choices=domain.NOTIFICATION_KIND_CHOICES, db_index=True)
    title = models.CharField(max_length=120)
    body = models.TextField()
    ride = models.ForeignKey(
        Ride,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="notifications",
    )
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    pushed_at = models.DateTimeField(
        null=True, blank=True, help_text="When FCM delivery was attempted."
    )
    push_error = models.CharField(max_length=255, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "engagement_notification"
        indexes = [
            models.Index(fields=["recipient", "is_read"], name="notification_inbox_idx"),
        ]

    def __str__(self) -> str:
        return f"[{self.kind}] {self.title} -> {self.recipient.full_name}"


class DeviceToken(TimeStampedModel):
    """An FCM registration token for one of a user's devices."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="device_tokens")
    token = models.CharField(max_length=255, unique=True)
    platform = models.CharField(max_length=16, default="android")
    is_active = models.BooleanField(default=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "engagement_device_token"

    def __str__(self) -> str:
        return f"{self.user.full_name} / {self.platform}"


class Rating(TimeStampedModel):
    """A post-ride rating. Students rate drivers and drivers rate students."""

    ride = models.ForeignKey(Ride, on_delete=models.CASCADE, related_name="ratings")
    rated_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name="ratings_given")
    rated_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="ratings_received")
    score = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True)

    # -- structured feedback -------------------------------------------------
    #
    # `score` stays the overall rating. These four break it down, so "3 out of
    # 5" can be read as *why*, and a driver's dashboard can show where they are
    # strong rather than one undifferentiated number.
    #
    # All nullable: existing rows predate them, and a rater may skip a category
    # without invalidating their overall score. Both existing constraints —
    # one rating per rater per ride, and no self-rating — are untouched.
    punctuality = models.PositiveSmallIntegerField(**RATING_CATEGORY)
    behaviour = models.PositiveSmallIntegerField(**RATING_CATEGORY)
    safety = models.PositiveSmallIntegerField(**RATING_CATEGORY)
    driving_quality = models.PositiveSmallIntegerField(**RATING_CATEGORY)

    class Meta(TimeStampedModel.Meta):
        db_table = "engagement_rating"
        constraints = [
            models.UniqueConstraint(
                fields=["ride", "rated_by"], name="one_rating_per_rater_per_ride"
            ),
            models.CheckConstraint(
                condition=~models.Q(rated_by=models.F("rated_user")),
                name="cannot_rate_self",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.score}/5 for {self.rated_user.full_name}"


class Complaint(TimeStampedModel):
    """A user-reported issue routed to the admin panel for resolution."""

    raised_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name="complaints_raised")
    ride = models.ForeignKey(
        Ride,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="complaints",
    )
    subject = models.CharField(max_length=150)
    description = models.TextField()
    state = models.CharField(
        max_length=16,
        choices=domain.COMPLAINT_STATE_CHOICES,
        default="OPEN",
        db_index=True,
    )
    resolution_note = models.TextField(blank=True)
    handled_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="complaints_handled",
        limit_choices_to={"role": domain.ROLE_ADMIN},
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "engagement_complaint"
        indexes = [
            # Serves the admin queue, filtered by state.
            models.Index(fields=["state", "-created_at"], name="complaint_state_created_idx"),
            models.Index(fields=["raised_by", "-created_at"], name="complaint_raiser_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.subject} [{self.state}]"

    # -- lifecycle ----------------------------------------------------------
    #
    # A complaint runs on its own four-state machine. Resolving one never moves
    # the ride it is about: `Ride.transition_to` is not called from here, and a
    # test asserts the ride is unchanged across a complaint's whole lifecycle.

    @property
    def is_open(self) -> bool:
        return self.state not in domain.TERMINAL_COMPLAINT_STATES

    @property
    def allowed_transitions(self) -> list[str]:
        return domain.allowed_complaint_transitions(self.state)

    #: Fields `transition_to` may write.
    TRANSITION_FIELDS = ("state", "resolution_note", "handled_by", "resolved_at")

    def transition_to(
        self,
        target: str,
        *,
        actor=None,
        response: str = "",
        save: bool = True,
    ) -> None:
        """Move the complaint to `target`, refusing anything the contract forbids."""
        from django.core.exceptions import ValidationError
        from django.utils import timezone

        from core.exceptions import InvalidStateTransition

        if target not in dict(domain.COMPLAINT_STATE_CHOICES):
            raise ValidationError(f"{target!r} is not a known complaint state.")
        if not domain.can_transition_complaint(self.state, target):
            raise InvalidStateTransition(self.state, target, self.allowed_transitions)

        self.state = target
        self.handled_by = actor
        if response:
            self.resolution_note = response
        if target in domain.TERMINAL_COMPLAINT_STATES:
            self.resolved_at = timezone.now()

        if save:
            self.save(update_fields=[*self.TRANSITION_FIELDS, "updated_at"])
