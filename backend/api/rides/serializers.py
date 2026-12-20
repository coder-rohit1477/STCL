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
    """Driver details revealed to the student once a ride is ACCEPTED.

    Name, number and standing — what a passenger needs to recognise their driver
    and get hold of them. The licence number used to be here too; it is
    administrative data a passenger has no use for, and a driver's licence is
    theirs rather than something disclosed to everyone they carry. The admin
    panel still sees it through `console.AdminRideDetailSerializer`, which is
    where a document reference belongs.
    """

    full_name = serializers.CharField(source="user.full_name")
    phone = serializers.CharField(source="user.phone")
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
    has_arrived = serializers.BooleanField(read_only=True)
    is_trackable = serializers.BooleanField(read_only=True)
    cancelled_by_role = serializers.SerializerMethodField()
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
            "has_arrived",
            "is_trackable",
            "accepted_at",
            "arriving_at",
            "arrived_at",
            "started_at",
            "completed_at",
            "cancelled_at",
            "cancellation_reason",
            "cancelled_by_role",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_state_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_STATE_CHOICES).get(ride.state, ride.state)

    def get_ride_type_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_TYPE_CHOICES).get(ride.ride_type, ride.ride_type)

    def get_cancelled_by_role(self, ride: Ride) -> str | None:
        """Who cancelled, so the UI can say 'you cancelled' vs 'driver cancelled'."""
        return ride.cancelled_by.role if ride.cancelled_by_id else None


class StudentRideHistorySerializer(RideSerializer):
    """A row of the student's history: the ride, plus their own score for it.

    `my_rating_score` comes from a subquery annotation on the list query, so
    the history knows which rides still want a rating without one request per
    ride. Null means not rated (or not rateable). It is the caller's own score
    only, never the driver's opinion of them.
    """

    my_rating_score = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta(RideSerializer.Meta):
        fields = (*RideSerializer.Meta.fields, "my_rating_score")
        read_only_fields = fields


class RideRequestSerializer(serializers.ModelSerializer):
    """A driver's view of an open request, or of a ride assigned to them.

    Deliberately excludes the driver block (the driver is the viewer) and exposes
    the student summary the driver needs for pickup.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    state_label = serializers.SerializerMethodField()
    ride_type_label = serializers.SerializerMethodField()
    pickup_at = serializers.DateTimeField(read_only=True)
    allowed_transitions = serializers.ListField(child=serializers.CharField(), read_only=True)
    has_arrived = serializers.BooleanField(read_only=True)
    is_trackable = serializers.BooleanField(read_only=True)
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
            "allowed_transitions",
            "has_arrived",
            "is_trackable",
            "accepted_at",
            "arriving_at",
            "arrived_at",
            "started_at",
            "completed_at",
            "cancelled_at",
            "cancellation_reason",
            "created_at",
        )
        read_only_fields = fields

    def get_state_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_STATE_CHOICES).get(ride.state, ride.state)

    def get_ride_type_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_TYPE_CHOICES).get(ride.ride_type, ride.ride_type)


class DriverTripHistorySerializer(RideRequestSerializer):
    """A row of the driver's trip history: the ride, plus the score this
    driver gave the student. Null means not rated (or not rateable)."""

    my_rating_score = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta(RideRequestSerializer.Meta):
        fields = (*RideRequestSerializer.Meta.fields, "my_rating_score")
        read_only_fields = fields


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


# ------------------------------------------------------------- Phase 2 shapes


class LocationPingSerializer(serializers.Serializer):
    """One persisted driver location sample."""

    latitude = serializers.DecimalField(**COORDINATE_KWARGS)
    longitude = serializers.DecimalField(**COORDINATE_KWARGS)
    recorded_at = serializers.DateTimeField()
    is_simulated = serializers.BooleanField()


class LocationInputSerializer(serializers.Serializer):
    """A driver device reporting where it is."""

    latitude = serializers.DecimalField(**COORDINATE_KWARGS)
    longitude = serializers.DecimalField(**COORDINATE_KWARGS)


class RideTrackSerializer(serializers.Serializer):
    """Live tracking payload the student app polls.

    Carries the ride state alongside the location so one request answers both
    "where is my driver" and "what is happening" — the client never has to infer
    progress from the coordinates.
    """

    ride_id = serializers.UUIDField()
    state = serializers.CharField()
    state_label = serializers.CharField()
    has_arrived = serializers.BooleanField()
    is_trackable = serializers.BooleanField()
    leg = serializers.CharField(allow_null=True)
    leg_progress = serializers.FloatField()
    latest = LocationPingSerializer(allow_null=True)
    trail = LocationPingSerializer(many=True)
    distance_remaining_km = serializers.DecimalField(
        max_digits=8, decimal_places=2, allow_null=True
    )

    # --- Phase 4: map + ETA, layered on the same tracking data -------------
    eta_minutes = serializers.IntegerField(allow_null=True)
    eta_basis = serializers.CharField(
        help_text="How the ETA was derived. Never traffic-aware in this phase."
    )
    route_distance_km = serializers.DecimalField(max_digits=8, decimal_places=2)
    map = serializers.DictField()
    updated_at = serializers.DateTimeField()


class CancelRideSerializer(serializers.Serializer):
    """Optional free-text reason recorded against the cancellation."""

    reason = serializers.CharField(required=False, allow_blank=True, max_length=255, default="")
