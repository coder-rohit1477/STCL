"""Emergency (SOS) domain.

SOS is a first-class entity, not a UI button: the SRS requires that triggering it
captures location and trip context and fans out alerts to guardians and admins.
"""

from __future__ import annotations

from django.db import models

from accounts.models import User
from core import domain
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

    def __str__(self) -> str:
        return f"SOS by {self.raised_by.full_name} [{self.state}]"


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
    channel = models.CharField(max_length=20, default="PUSH", help_text="PUSH, SMS or CALL.")

    class Meta(TimeStampedModel.Meta):
        db_table = "safety_sos_alert"

    def __str__(self) -> str:
        target = self.contact or self.recipient_user
        return f"Alert -> {target} ({'sent' if self.delivered else 'pending'})"
