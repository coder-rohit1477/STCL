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

    def __str__(self) -> str:
        return f"{self.subject} [{self.state}]"
