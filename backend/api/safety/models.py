"""Emergency (SOS) domain.

SOS is a first-class entity, not a UI button: the SRS requires that triggering it
captures location and trip context and fans out alerts to guardians and admins.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from accounts.models import User
from core import domain
from core.exceptions import InvalidStateTransition
from core.models import TimeStampedModel
from rides.models import Ride


class EmergencyContact(TimeStampedModel):
    """A contact alerted when the owning user triggers SOS."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="emergency_contacts")
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20)
    relationship = models.CharField(max_length=40, blank=True)
    priority = models.PositiveSmallIntegerField(default=1, help_text="1 is contacted first.")

    class Meta(TimeStampedModel.Meta):
        db_table = "safety_emergency_contact"
        ordering = ("priority",)

    def __str__(self) -> str:
        return f"{self.name} ({self.phone})"


class SOSEvent(TimeStampedModel):
    """One SOS activation, with the location and ride context captured at trigger."""

    raised_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="sos_events")
    student = models.ForeignKey(
        "accounts.StudentProfile",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="sos_events",
        help_text=(
            "The student the alert is about. Stored explicitly rather than "
            "derived from raised_by so guardian fan-out and the admin queue can "
            "filter on it directly."
        ),
    )
    ride = models.ForeignKey(
        Ride,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sos_events",
        help_text="Null if raised outside an active ride.",
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    state = models.CharField(
        max_length=16,
        choices=domain.SOS_STATE_CHOICES,
        default="TRIGGERED",
        db_index=True,
    )
    note = models.TextField(blank=True)
    acknowledged_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sos_acknowledged",
        limit_choices_to={"role": domain.ROLE_ADMIN},
    )
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "safety_sos_event"
        indexes = [
            # Serves the admin queue of open alerts.
            models.Index(fields=["state", "-created_at"], name="sos_state_created_idx"),
            models.Index(fields=["student", "-created_at"], name="sos_student_idx"),
        ]

    def __str__(self) -> str:
        return f"SOS by {self.raised_by.full_name} [{self.state}]"

    # -- lifecycle ----------------------------------------------------------
    #
    # An SOS has its own three-state machine. It is deliberately independent of
    # the ride state machine: raising or resolving an alert never moves a ride,
    # and a ride completing never closes an alert.

    @property
    def triggered_at(self):
        """When the alert was raised.

        An alias for `created_at` rather than a second column, so there is only
        ever one answer to "when did this happen".
        """
        return self.created_at

    @property
    def is_open(self) -> bool:
        return self.state not in domain.TERMINAL_SOS_STATES

    @property
    def allowed_transitions(self) -> list[str]:
        return domain.allowed_sos_transitions(self.state)

    def transition_to(self, target: str, *, actor=None, save: bool = True) -> None:
        """Move the alert to `target`, refusing anything the contract forbids."""
        if target not in dict(domain.SOS_STATE_CHOICES):
            raise ValidationError(f"{target!r} is not a known SOS state.")
        if not domain.can_transition_sos(self.state, target):
            raise InvalidStateTransition(self.state, target, self.allowed_transitions)

        now = timezone.now()
        self.state = target
        if target == domain.SOS_ACKNOWLEDGED:
            self.acknowledged_at = now
            self.acknowledged_by = actor
        elif target == domain.SOS_RESOLVED:
            self.resolved_at = now

        if save:
            self.save(update_fields=[*self.TRANSITION_FIELDS, "updated_at"])

    #: Fields `transition_to` may write.
    TRANSITION_FIELDS = (
        "state",
        "acknowledged_at",
        "acknowledged_by",
        "resolved_at",
    )


class SOSAlert(TimeStampedModel):
    """Delivery record for one recipient of one SOS event (audit trail)."""

    event = models.ForeignKey(SOSEvent, on_delete=models.CASCADE, related_name="alerts")
    contact = models.ForeignKey(
        EmergencyContact,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="alerts",
    )
    recipient_user = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sos_alerts",
        help_text="Set when the recipient is a guardian or admin with an account.",
    )
    delivered = models.BooleanField(default=False)
    delivered_at = models.DateTimeField(null=True, blank=True)
    channel = models.CharField(
        max_length=20,
        choices=domain.ALERT_CHANNEL_CHOICES,
        default=domain.ALERT_CHANNEL_PUSH,
    )
    failure_reason = models.CharField(
        max_length=255,
        blank=True,
        help_text="Why delivery did not happen. Set when a channel is unavailable.",
    )

    class Meta(TimeStampedModel.Meta):
        db_table = "safety_sos_alert"

    def __str__(self) -> str:
        target = self.contact or self.recipient_user
        return f"Alert -> {target} ({'sent' if self.delivered else 'pending'})"
