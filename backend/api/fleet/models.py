"""Vehicle registry."""

from __future__ import annotations

from django.db import models

from accounts.models import DriverProfile
from core import domain
from core.models import TimeStampedModel


class Vehicle(TimeStampedModel):
    """A driver-registered vehicle, verified alongside the driver's documents."""

    driver = models.ForeignKey(DriverProfile, on_delete=models.CASCADE, related_name="vehicles")
    registration_number = models.CharField(max_length=20, unique=True, db_index=True)
    make = models.CharField(max_length=60)
    model = models.CharField(max_length=60)
    colour = models.CharField(max_length=30, blank=True)
    #: Seats available to students. The default describes a shared campus cab
    #: rather than a private car, but note that every current creation path
    #: passes this explicitly, so changing it here does not resize any existing
    #: vehicle and does not by itself produce a larger fleet.
    seat_capacity = models.PositiveSmallIntegerField(default=10)
    #: True for a vehicle in the shared commute fleet, as opposed to a driver's
    #: own car used for single rides. Pickup grouping only assigns cabs.
    is_cab = models.BooleanField(default=False)
    registration_document = models.FileField(upload_to="vehicle_docs/rc/", blank=True)
    verification_state = models.CharField(
        max_length=16,
        choices=domain.VERIFICATION_STATE_CHOICES,
        default="PENDING",
    )
    is_active = models.BooleanField(default=True, help_text="Driver's currently selected vehicle.")

    class Meta(TimeStampedModel.Meta):
        db_table = "fleet_vehicle"

    def __str__(self) -> str:
        return f"{self.registration_number} ({self.make} {self.model})"

    @property
    def is_verified(self) -> bool:
        return self.verification_state == "VERIFIED"
