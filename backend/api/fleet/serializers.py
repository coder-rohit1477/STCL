"""Vehicle serializers.

A vehicle is one of the three things an admin reviews, so its shape matters to
both the driver registering it and the admin approving it.
"""

from __future__ import annotations

from rest_framework import serializers

from core import domain
from fleet.models import Vehicle


class VehicleSerializer(serializers.ModelSerializer):
    """A registered vehicle, as its driver and the admin panel see it."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    verification_state_label = serializers.SerializerMethodField()
    is_verified = serializers.BooleanField(read_only=True)
    has_registration_document = serializers.SerializerMethodField()

    class Meta:
        model = Vehicle
        fields = (
            "id",
            "registration_number",
            "make",
            "model",
            "colour",
            "seat_capacity",
            "verification_state",
            "verification_state_label",
            "is_verified",
            "has_registration_document",
            "is_active",
            "created_at",
        )
        read_only_fields = fields

    def get_verification_state_label(self, vehicle: Vehicle) -> str:
        return dict(domain.VERIFICATION_STATE_CHOICES).get(
            vehicle.verification_state, vehicle.verification_state
        )

    def get_has_registration_document(self, vehicle: Vehicle) -> bool:
        return bool(vehicle.registration_document)


class VehicleRegisterSerializer(serializers.Serializer):
    """A driver registering or updating their vehicle.

    `verification_state` is deliberately not a field: a driver cannot approve
    their own RC. The vehicle is created PENDING and verified when the admin
    approves the driver.
    """

    registration_number = serializers.CharField(max_length=20)
    make = serializers.CharField(max_length=60)
    model = serializers.CharField(max_length=60)
    colour = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    seat_capacity = serializers.IntegerField(min_value=1, max_value=12, default=4)
    registration_document = serializers.FileField(required=False)
