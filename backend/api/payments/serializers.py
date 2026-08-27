"""Payment and subscription serializers.

No serializer accepts an amount. Fares and monthly prices are computed
server-side from stored coordinates, so a client cannot choose what it pays.
"""

from __future__ import annotations

from rest_framework import serializers

from core import domain
from payments.models import Payment, Subscription

COORDINATE_KWARGS = {"max_digits": 9, "decimal_places": 6}


class PaymentSerializer(serializers.ModelSerializer):
    """A payment as its student sees it.

    `razorpay_signature` is deliberately absent: it is verification material,
    not something a client needs back.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    state_label = serializers.SerializerMethodField()
    method_label = serializers.SerializerMethodField()
    settles = serializers.CharField(read_only=True)
    reference = serializers.CharField(read_only=True)
    ride_id = serializers.SerializerMethodField()
    ride_summary = serializers.SerializerMethodField()
    subscription_id = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = (
            "id",
            "reference",
            "amount",
            "currency",
            "state",
            "state_label",
            "method",
            "method_label",
            "settles",
            "ride_id",
            "ride_summary",
            "subscription_id",
            "provider",
            "is_sandbox",
            "razorpay_order_id",
            "razorpay_payment_id",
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

    def get_ride_id(self, payment: Payment) -> str | None:
        return str(payment.ride.public_id) if payment.ride_id else None

    def get_ride_summary(self, payment: Payment) -> str | None:
        if not payment.ride_id:
            return None
        return f"{payment.ride.pickup_address} → {payment.ride.dropoff_address}"

    def get_subscription_id(self, payment: Payment) -> str | None:
        return str(payment.subscription.public_id) if payment.subscription_id else None


class PaymentOrderSerializer(serializers.Serializer):
    """What a client needs to open a checkout.

    Carries the **publishable** key only. The gateway secret never leaves the
    server, and there is no field here that could carry it.
    """

    payment = PaymentSerializer()
    order_id = serializers.CharField()
    amount_minor = serializers.IntegerField(
        help_text="Amount in paise, which is what a gateway checkout expects."
    )
    currency = serializers.CharField()
    public_key = serializers.CharField()
    provider = serializers.CharField()
    is_sandbox = serializers.BooleanField()
    demo_completion_available = serializers.BooleanField(
        help_text="True when the sandbox provider allows completing without a checkout."
    )


class VerifyPaymentSerializer(serializers.Serializer):
    """A gateway result, to be verified server-side.

    Note what is *not* here: no amount, no state, no "success" flag. The only way
    to reach PAID is to present a signature that verifies.
    """

    razorpay_payment_id = serializers.CharField(max_length=64)
    razorpay_signature = serializers.CharField(max_length=255)
    method = serializers.ChoiceField(
        choices=[
            (value, label)
            for value, label in domain.PAYMENT_METHOD_CHOICES
            if value != domain.PAYMENT_METHOD_SUBSCRIPTION
        ],
        required=False,
    )


class FailPaymentSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=255, default="")


# ------------------------------------------------------------ subscriptions


class SubscriptionSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    state_label = serializers.SerializerMethodField()
    schedule_summary = serializers.CharField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    has_remaining_rides = serializers.BooleanField(read_only=True)
    allowed_transitions = serializers.ListField(child=serializers.CharField(), read_only=True)
    rides_remaining = serializers.SerializerMethodField()

    class Meta:
        model = Subscription
        fields = (
            "id",
            "state",
            "state_label",
            "is_active",
            "allowed_transitions",
            "pickup_address",
            "dropoff_address",
            "weekdays",
            "pickup_time",
            "schedule_summary",
            "period_start",
            "period_end",
            "amount",
            "rides_included",
            "rides_used",
            "rides_remaining",
            "has_remaining_rides",
            "activated_at",
            "cancelled_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_state_label(self, plan: Subscription) -> str:
        return dict(domain.SUBSCRIPTION_STATE_CHOICES).get(plan.state, plan.state)

    def get_rides_remaining(self, plan: Subscription) -> int | None:
        if plan.rides_included == 0:
            return None  # unlimited
        return max(plan.rides_included - plan.rides_used, 0)


class SubscriptionQuoteRequestSerializer(serializers.Serializer):
    """A monthly price preview for a recurring route."""

    pickup_address = serializers.CharField(max_length=255)
    pickup_latitude = serializers.DecimalField(**COORDINATE_KWARGS)
    pickup_longitude = serializers.DecimalField(**COORDINATE_KWARGS)
    dropoff_address = serializers.CharField(max_length=255)
    dropoff_latitude = serializers.DecimalField(**COORDINATE_KWARGS)
    dropoff_longitude = serializers.DecimalField(**COORDINATE_KWARGS)
    rides_included = serializers.IntegerField(required=False, min_value=1, max_value=200)

    def validate(self, attrs):
        same = (
            attrs["pickup_latitude"] == attrs["dropoff_latitude"]
            and attrs["pickup_longitude"] == attrs["dropoff_longitude"]
        )
        if same:
            raise serializers.ValidationError("Pickup and destination cannot be the same location.")
        return attrs


class SubscriptionQuoteSerializer(serializers.Serializer):
    per_ride_fare = serializers.DecimalField(max_digits=8, decimal_places=2)
    rides_included = serializers.IntegerField()
    undiscounted = serializers.DecimalField(max_digits=8, decimal_places=2)
    monthly_amount = serializers.DecimalField(max_digits=8, decimal_places=2)
    discount_percent = serializers.IntegerField()
    currency = serializers.CharField()
    pricing_model = serializers.CharField()


class CreateSubscriptionSerializer(SubscriptionQuoteRequestSerializer):
    """Start a monthly plan. The amount is not a field — the server prices it."""

    weekdays = serializers.ListField(child=serializers.CharField(max_length=3), allow_empty=False)
    pickup_time = serializers.TimeField()


class SubscriptionCheckoutSerializer(serializers.Serializer):
    """A new plan plus the order that will activate it."""

    subscription = SubscriptionSerializer()
    order = PaymentOrderSerializer()
