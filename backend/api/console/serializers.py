"""Admin-panel read shapes.

These are wider than the student and driver shapes on purpose — an admin
monitoring a ride needs both parties, the vehicle and the fare in one row, which
is exactly what no other role is allowed to see. That is why they are separate
serializers rather than a flag on `RideSerializer`: widening an existing shape
would have widened it for everyone.
"""

from __future__ import annotations

from rest_framework import serializers

from accounts.models import StudentProfile
from commute.models import FeePayment
from core import domain
from payments.models import Payment
from rides import maps, tracking
from rides import services as ride_services
from rides.models import Ride

# ---------------------------------------------------------------- dashboard


class RevenueSerializer(serializers.Serializer):
    """Money that settled.

    Amounts are declared as `DecimalField` rather than left to a plain dict, so
    they render as exact strings — the same way every other amount in this API
    does. A dict would hand them over as JSON floats, and "259.08" would reach
    the panel as 259.07999999999998.
    """

    currency = serializers.CharField()
    collected = serializers.DecimalField(max_digits=12, decimal_places=2)
    refunded = serializers.DecimalField(max_digits=12, decimal_places=2)
    from_rides = serializers.DecimalField(max_digits=12, decimal_places=2)
    from_subscriptions = serializers.DecimalField(max_digits=12, decimal_places=2)
    payments_paid = serializers.IntegerField()
    payments_pending = serializers.IntegerField()
    payments_failed = serializers.IntegerField()
    active_subscriptions = serializers.IntegerField()
    is_sandbox = serializers.BooleanField()


class RideCountsSerializer(serializers.Serializer):
    """Ride counts, plus the full per-state breakdown behind them."""

    total = serializers.IntegerField()
    requested = serializers.IntegerField()
    active = serializers.IntegerField()
    completed = serializers.IntegerField()
    cancelled = serializers.IntegerField()
    by_state = serializers.DictField(child=serializers.IntegerField())


class DashboardSerializer(serializers.Serializer):
    """The overview panel. Every field is a live aggregate — see console.services."""

    students = serializers.DictField(child=serializers.IntegerField())
    drivers = serializers.DictField(child=serializers.IntegerField())
    rides = RideCountsSerializer()
    revenue = RevenueSerializer()
    sos = serializers.DictField(child=serializers.IntegerField())
    complaints = serializers.DictField(child=serializers.IntegerField())
    generated_at = serializers.DateTimeField()


# ----------------------------------------------------------------- students


class AdminStudentSerializer(serializers.ModelSerializer):
    """A student as the register lists them."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    is_phone_verified = serializers.BooleanField(source="user.is_phone_verified", read_only=True)
    is_active = serializers.BooleanField(source="user.is_active", read_only=True)
    verification_state_label = serializers.SerializerMethodField()
    ride_count = serializers.IntegerField(read_only=True)
    guardian_count = serializers.IntegerField(read_only=True)
    average_rating = serializers.DecimalField(
        max_digits=3, decimal_places=2, read_only=True, allow_null=True
    )
    ratings_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = StudentProfile
        fields = (
            "id",
            "full_name",
            "phone",
            "email",
            "university_id",
            "college_name",
            "home_address",
            "verification_state",
            "verification_state_label",
            "is_phone_verified",
            "is_active",
            "ride_count",
            "guardian_count",
            "average_rating",
            "ratings_count",
            "created_at",
        )
        read_only_fields = fields

    def get_verification_state_label(self, student: StudentProfile) -> str:
        return dict(domain.VERIFICATION_STATE_CHOICES).get(
            student.verification_state, student.verification_state
        )


# -------------------------------------------------------------------- rides


class AdminRideSerializer(serializers.ModelSerializer):
    """A ride as the monitoring list shows it: both parties, fare, state."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    reference = serializers.SerializerMethodField()
    state_label = serializers.SerializerMethodField()
    ride_type_label = serializers.SerializerMethodField()
    is_active = serializers.SerializerMethodField()
    pickup_at = serializers.DateTimeField(read_only=True)
    student_name = serializers.CharField(source="student.user.full_name", read_only=True)
    student_phone = serializers.CharField(source="student.user.phone", read_only=True)
    university_id = serializers.CharField(source="student.university_id", read_only=True)
    driver_name = serializers.SerializerMethodField()
    driver_phone = serializers.SerializerMethodField()
    vehicle_registration = serializers.SerializerMethodField()
    cancelled_by_role = serializers.SerializerMethodField()

    class Meta:
        model = Ride
        fields = (
            "id",
            "reference",
            "state",
            "state_label",
            "is_active",
            "ride_type",
            "ride_type_label",
            "student_name",
            "student_phone",
            "university_id",
            "driver_name",
            "driver_phone",
            "vehicle_registration",
            "pickup_address",
            "dropoff_address",
            "fare_amount",
            "pickup_at",
            "scheduled_for",
            "accepted_at",
            "arrived_at",
            "started_at",
            "completed_at",
            "cancelled_at",
            "cancellation_reason",
            "cancelled_by_role",
            "created_at",
        )
        read_only_fields = fields

    def get_reference(self, ride: Ride) -> str:
        """The short ride reference an admin can read out — "Ride #1042" in the UI."""
        return str(ride.public_id).split("-")[0].upper()

    def get_state_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_STATE_CHOICES).get(ride.state, ride.state)

    def get_ride_type_label(self, ride: Ride) -> str:
        return dict(domain.RIDE_TYPE_CHOICES).get(ride.ride_type, ride.ride_type)

    def get_is_active(self, ride: Ride) -> bool:
        from console.services import ACTIVE_RIDE_STATES

        return ride.state in ACTIVE_RIDE_STATES

    def get_driver_name(self, ride: Ride) -> str | None:
        return ride.driver.user.full_name if ride.driver_id else None

    def get_driver_phone(self, ride: Ride) -> str | None:
        return ride.driver.user.phone if ride.driver_id else None

    def get_vehicle_registration(self, ride: Ride) -> str | None:
        return ride.vehicle.registration_number if ride.vehicle_id else None

    def get_cancelled_by_role(self, ride: Ride) -> str | None:
        return ride.cancelled_by.role if ride.cancelled_by_id else None


class AdminRideDetailSerializer(AdminRideSerializer):
    """One ride, with the live tracking view an admin needs while it runs.

    The map, the ETA and the remaining distance all come from
    `rides.maps` / `rides.tracking` — the *same* functions the student and
    guardian screens use, reading the *same* persisted pings. The admin panel
    invents no geometry and no estimate of its own, so all three screens agree
    about where the driver is.
    """

    licence_number = serializers.SerializerMethodField()
    vehicle = serializers.SerializerMethodField()
    distance_km = serializers.SerializerMethodField()
    distance_remaining_km = serializers.SerializerMethodField()
    eta_minutes = serializers.SerializerMethodField()
    eta_basis = serializers.SerializerMethodField()
    is_trackable = serializers.BooleanField(read_only=True)
    has_arrived = serializers.BooleanField(read_only=True)
    allowed_transitions = serializers.ListField(child=serializers.CharField(), read_only=True)
    latest_location = serializers.SerializerMethodField()
    map = serializers.SerializerMethodField()
    pickup_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, read_only=True)
    pickup_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, read_only=True)
    dropoff_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, read_only=True)
    dropoff_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, read_only=True)

    class Meta(AdminRideSerializer.Meta):
        fields = (
            *AdminRideSerializer.Meta.fields,
            "licence_number",
            "vehicle",
            "pickup_latitude",
            "pickup_longitude",
            "dropoff_latitude",
            "dropoff_longitude",
            "distance_km",
            "distance_remaining_km",
            "eta_minutes",
            "eta_basis",
            "is_trackable",
            "has_arrived",
            "allowed_transitions",
            "latest_location",
            "map",
        )
        read_only_fields = fields

    # `_latest` is resolved once per instance: three fields below need it and a
    # serializer method is called once per field, not once per object.
    def _latest(self, ride: Ride):
        cache = self.context.setdefault("_latest_cache", {})
        if ride.pk not in cache:
            cache[ride.pk] = ride_services.latest_location(ride)
        return cache[ride.pk]

    def _remaining(self, ride: Ride):
        latest = self._latest(ride)
        leg = tracking.leg_for_state(ride.state)
        if latest is None or leg is None:
            return None
        _, leg_end = tracking.leg_endpoints(ride)
        return tracking.distance_km((latest.latitude, latest.longitude), leg_end)

    def get_licence_number(self, ride: Ride) -> str | None:
        return ride.driver.licence_number if ride.driver_id else None

    def get_vehicle(self, ride: Ride) -> dict | None:
        if not ride.vehicle_id:
            return None
        vehicle = ride.vehicle
        return {
            "registration_number": vehicle.registration_number,
            "make": vehicle.make,
            "model": vehicle.model,
            "colour": vehicle.colour,
            "verification_state": vehicle.verification_state,
        }

    def get_distance_km(self, ride: Ride):
        return maps.route_distance_km(ride)

    def get_distance_remaining_km(self, ride: Ride):
        return self._remaining(ride)

    def get_eta_minutes(self, ride: Ride) -> int | None:
        return maps.eta_minutes(self._remaining(ride))

    def get_eta_basis(self, ride: Ride) -> str:
        """Named so no client can present the estimate as traffic-aware."""
        return "ESTIMATE_FIXED_SPEED"

    def get_latest_location(self, ride: Ride) -> dict | None:
        latest = self._latest(ride)
        if latest is None:
            return None
        return {
            "latitude": str(latest.latitude),
            "longitude": str(latest.longitude),
            "recorded_at": latest.recorded_at,
            "is_simulated": latest.is_simulated,
        }

    def get_map(self, ride: Ride) -> dict:
        latest = self._latest(ride)
        trail = ride_services.location_trail(ride)
        return maps.build_map(ride, latest, trail)


# ----------------------------------------------------------------- payments


class AdminPaymentSerializer(serializers.ModelSerializer):
    """A payment as the read-only ledger lists it.

    `razorpay_signature` is absent here for the same reason it is absent from
    the student's shape: it is verification material, not a display field.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    reference = serializers.CharField(read_only=True)
    state_label = serializers.SerializerMethodField()
    method_label = serializers.SerializerMethodField()
    settles = serializers.CharField(read_only=True)
    student_name = serializers.CharField(source="student.user.full_name", read_only=True)
    ride_summary = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = (
            "id",
            "reference",
            "student_name",
            "amount",
            "currency",
            "state",
            "state_label",
            "method",
            "method_label",
            "settles",
            "ride_summary",
            "provider",
            "is_sandbox",
            "verified_at",
            "paid_at",
            "refunded_at",
            "failure_reason",
            "created_at",
        )
        read_only_fields = fields

    def get_state_label(self, payment: Payment) -> str:
        return dict(domain.PAYMENT_STATE_CHOICES).get(payment.state, payment.state)

    def get_method_label(self, payment: Payment) -> str:
        return dict(domain.PAYMENT_METHOD_CHOICES).get(payment.method, payment.method)

    def get_ride_summary(self, payment: Payment) -> str | None:
        if not payment.ride_id:
            return None
        return f"{payment.ride.pickup_address} → {payment.ride.dropoff_address}"


# -------------------------------------------------------- driver verification


class RejectDriverSerializer(serializers.Serializer):
    """Why a driver's documents were not accepted.

    Required, not optional: a rejection with no reason leaves the driver with
    nothing to fix and the platform with nothing to audit.
    """

    reason = serializers.CharField(max_length=1000)


# --------------------------------------------------------------------- auth


class AdminLoginSerializer(serializers.Serializer):
    """Admin sign-in credentials."""

    phone = serializers.CharField(max_length=20)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})


class AdminSessionSerializer(serializers.Serializer):
    """A signed-in admin session: the token pair plus who it belongs to."""

    access = serializers.CharField()
    refresh = serializers.CharField()
    user = serializers.DictField()


class AdminFeePaymentSerializer(serializers.ModelSerializer):
    """A monthly-fee payment as the read-only ledger lists it.

    Like the ride ledger, no signature and no gateway payment id: verification
    material is not a display field.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    reference = serializers.CharField(read_only=True)
    state_label = serializers.SerializerMethodField()
    method_label = serializers.SerializerMethodField()
    student_name = serializers.CharField(source="statement.student.user.full_name", read_only=True)
    university_id = serializers.CharField(source="statement.student.university_id", read_only=True)
    period_label = serializers.CharField(source="statement.period_label", read_only=True)

    class Meta:
        model = FeePayment
        fields = (
            "id",
            "reference",
            "student_name",
            "university_id",
            "period_label",
            "amount",
            "currency",
            "state",
            "state_label",
            "method",
            "method_label",
            "provider",
            "is_sandbox",
            "paid_at",
            "refunded_at",
            "failure_reason",
            "created_at",
        )
        read_only_fields = fields

    def get_state_label(self, payment: FeePayment) -> str:
        return dict(domain.PAYMENT_STATE_CHOICES).get(payment.state, payment.state)

    def get_method_label(self, payment: FeePayment) -> str:
        return dict(domain.PAYMENT_METHOD_CHOICES).get(payment.method, payment.method)
