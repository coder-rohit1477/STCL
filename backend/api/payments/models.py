"""Payments and monthly ride subscriptions."""

from __future__ import annotations

from django.db import models

from accounts.models import StudentProfile
from core import domain
from core.models import TimeStampedModel
from rides.models import Ride


class Subscription(TimeStampedModel):
    """A monthly commute plan covering a student's recurring rides."""

    student = models.ForeignKey(
        StudentProfile, on_delete=models.CASCADE, related_name="subscriptions"
    )
    state = models.CharField(
        max_length=16, choices=domain.SUBSCRIPTION_STATE_CHOICES, default="ACTIVE"
    )
    period_start = models.DateField()
    period_end = models.DateField()
    rides_included = models.PositiveIntegerField(
        default=0, help_text="0 means unlimited within the period."
    )
    rides_used = models.PositiveIntegerField(default=0)
    amount = models.DecimalField(max_digits=8, decimal_places=2)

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


class Payment(TimeStampedModel):
    """A single transaction — a one-off ride fare or a subscription charge.

    Razorpay identifiers are nullable so the demo can run in sandbox/offline
    mode without a live gateway.
    """

    student = models.ForeignKey(StudentProfile, on_delete=models.PROTECT, related_name="payments")
    ride = models.ForeignKey(
        Ride,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payments",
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
    method = models.CharField(max_length=16, choices=domain.PAYMENT_METHOD_CHOICES, default="UPI")
    state = models.CharField(
        max_length=16,
        choices=domain.PAYMENT_STATE_CHOICES,
        default="PENDING",
        db_index=True,
    )
    razorpay_order_id = models.CharField(max_length=64, blank=True)
    razorpay_payment_id = models.CharField(max_length=64, blank=True)
    is_sandbox = models.BooleanField(default=True, help_text="True for test-mode transactions.")
    paid_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "payments_payment"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="payment_amount_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.currency} {self.amount} [{self.state}]"
