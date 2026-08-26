"""Ride serializers.

Three read shapes, deliberately distinct:

* `RideSerializer`        — what the owning student sees (includes driver details)
* `RideRequestSerializer` — what a driver sees when browsing open requests
* `FareQuoteSerializer`   — a fare preview, before any ride exists
"""

from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from core import domain
from rides import fares, services
from rides.models import Ride

COORDINATE_KWARGS = {"max_digits": 9, "decimal_places": 6}


class _LocationMixin(serializers.Serializer):
    """Shared pickup/drop-off input fields.

    Coordinates are required and stored as decimals rather than free text, so
    Google Maps can be layered on in a later phase without a data migration.
    """

    pickup_address = serializers.CharField(max_length=255)
    pickup_latitude = serializers.DecimalField(**COORDINATE_KWARGS)
    pickup_longitude = serializers.DecimalField(**COORDINATE_KWARGS)
    dropoff_address = serializers.CharField(max_length=255)
    dropoff_latitude = serializers.DecimalField(**COORDINATE_KWARGS)
    dropoff_longitude = serializers.DecimalField(**COORDINATE_KWARGS)

    def validate(self, attrs):
        same_point = (
            attrs["pickup_latitude"] == attrs["dropoff_latitude"]
            and attrs["pickup_longitude"] == attrs["dropoff_longitude"]
        )
        if same_point:
            raise serializers.ValidationError("Pickup and destination cannot be the same location.")
        return attrs


class FareQuoteRequestSerializer(_LocationMixin):
    """Input for a pre-booking fare preview (the SRS 'View Fare' requirement)."""


class FareQuoteSerializer(serializers.Serializer):
    """Output of a fare preview. Deterministic — no surge, no dynamic pricing."""

    distance_km = serializers.DecimalField(max_digits=8, decimal_places=2)
    fare_amount = serializers.DecimalField(max_digits=8, decimal_places=2)
    currency = serializers.CharField()
    breakdown = serializers.DictField()


class DriverSummarySerializer(serializers.Serializer):
    """Driver details revealed to the student once a ride is ACCEPTED."""

    full_name = serializers.CharField(source="user.full_name")
    phone = serializers.CharField(source="user.phone")
    licence_number = serializers.CharField()
    average_rating = serializers.DecimalField(max_digits=3, decimal_places=2, allow_null=True)


class VehicleSummarySerializer(serializers.Serializer):
    """Vehicle details, when the accepting driver has an active vehicle."""

    registration_number = serializers.CharField()
    make = serializers.CharField()
    model = serializers.CharField()
    colour = serializers.CharField()


class StudentSummarySerializer(serializers.Serializer):
    """Student details a driver needs in order to complete a pickup."""

    full_name = serializers.CharField(source="user.full_name")
    university_id = serializers.CharField()


class RideSerializer(serializers.ModelSerializer):
    """The student's view of their own ride."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    state_label = serializers.SerializerMethodField()
    ride_type_label = serializers.SerializerMethodField()
    pickup_at = serializers.DateTimeField(read_only=True)
    allowed_transitions = serializers.ListField(child=serializers.CharField(), read_only=True)
    driver = DriverSummarySerializer(read_only=True)
    vehicle = VehicleSummarySerializer(read_only=True)

    class Meta:
        model = Ride
        fields = (
            "id",
            "state",
            "state_label",
            "ride_type",
            "ride_type_label",
            "pickup_address",
            "pickup_latitude",
            "pickup_longitude",
            "dropoff_address",
            "dropoff_latitude",
            "dropoff_longitude",
            "scheduled_for",
            "pickup_at",
            "fare_amount",
            "driver",
            "vehicle",
            "allowed_transitions",
            "accepted_at",
            "cancelled_at",
            "cancellation_reason",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_state_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_STATE_CHOICES).get(ride.state, ride.state)

    def get_ride_type_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_TYPE_CHOICES).get(ride.ride_type, ride.ride_type)


class RideRequestSerializer(serializers.ModelSerializer):
    """A driver's view of an open request, or of a ride assigned to them.

    Deliberately excludes the driver block (the driver is the viewer) and exposes
    the student summary the driver needs for pickup.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    state_label = serializers.SerializerMethodField()
    ride_type_label = serializers.SerializerMethodField()
    pickup_at = serializers.DateTimeField(read_only=True)
    student = StudentSummarySerializer(read_only=True)
    vehicle = VehicleSummarySerializer(read_only=True)

    class Meta:
        model = Ride
        fields = (
            "id",
            "state",
            "state_label",
            "ride_type",
            "ride_type_label",
            "student",
            "pickup_address",
            "pickup_latitude",
            "pickup_longitude",
            "dropoff_address",
            "dropoff_latitude",
            "dropoff_longitude",
            "scheduled_for",
            "pickup_at",
            "fare_amount",
            "vehicle",
            "accepted_at",
            "created_at",
        )
        read_only_fields = fields

    def get_state_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_STATE_CHOICES).get(ride.state, ride.state)

    def get_ride_type_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_TYPE_CHOICES).get(ride.ride_type, ride.ride_type)


class RideCreateSerializer(_LocationMixin):
    """Input for creating a ride.

    The fare is computed server-side from the coordinates — a client cannot
    choose what it pays.
    """

    ride_type = serializers.ChoiceField(
        choices=[
            (domain.RIDE_TYPE_NOW, "Book now"),
            (domain.RIDE_TYPE_SCHEDULED, "Scheduled"),
        ],
        default=domain.RIDE_TYPE_NOW,
    )
    scheduled_for = serializers.DateTimeField(required=False, allow_null=True)

    def validate(self, attrs):
        attrs = super().validate(attrs)
        attrs["scheduled_for"] = services.validate_schedule(
            attrs["ride_type"], attrs.get("scheduled_for")
        )
        return attrs

    def create(self, validated_data) -> Ride:
        _, fare_amount = fares.quote_for_trip(
            validated_data["pickup_latitude"],
            validated_data["pickup_longitude"],
            validated_data["dropoff_latitude"],
            validated_data["dropoff_longitude"],
        )
        return services.create_ride(
            student=self.context["student"],
            fare_amount=fare_amount,
            **validated_data,
        )

    def to_representation(self, instance: Ride) -> dict:
        return RideSerializer(instance, context=self.context).data


class DriverAvailabilitySerializer(serializers.Serializer):
    """ONLINE / OFFLINE toggle for a driver."""

    ONLINE = "ONLINE"
    OFFLINE = "OFFLINE"

    availability = serializers.ChoiceField(choices=[ONLINE, OFFLINE])


class DriverAvailabilityStateSerializer(serializers.Serializer):
    """Current availability plus why the driver may or may not go online."""

    availability = serializers.CharField()
    is_online = serializers.BooleanField()
    is_verified = serializers.BooleanField()
    verification_state = serializers.CharField()
    can_accept_rides = serializers.BooleanField()


def quote_payload(
    pickup_latitude,
    pickup_longitude,
    dropoff_latitude,
    dropoff_longitude,
) -> dict[str, object]:
    """Build the fare-quote response body."""
    distance_km, fare_amount = fares.quote_for_trip(
        pickup_latitude, pickup_longitude, dropoff_latitude, dropoff_longitude
    )
    return {
        "distance_km": distance_km,
        "fare_amount": fare_amount,
        "currency": "INR",
        "breakdown": fares.fare_breakdown(Decimal(distance_km)),
    }
