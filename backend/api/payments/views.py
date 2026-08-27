"""Payment and subscription endpoints.

Students only. A driver has no reason to see a student's payment details, and a
guardian's Phase 3 grant covers rides and safety — not money. Neither role
appears in a permission list here.
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from core import domain
from core.permissions import IsStudent
from payments import providers, services
from payments.models import Payment, Subscription
from payments.serializers import (
    CreateSubscriptionSerializer,
    FailPaymentSerializer,
    PaymentOrderSerializer,
    PaymentSerializer,
    SubscriptionCheckoutSerializer,
    SubscriptionQuoteRequestSerializer,
    SubscriptionQuoteSerializer,
    SubscriptionSerializer,
    VerifyPaymentSerializer,
)
from rides.models import Ride


def _student_profile(request):
    profile = getattr(request.user, "student_profile", None)
    if profile is None:
        raise PermissionDenied("No student profile is attached to this account.")
    return profile


def _order_payload(payment: Payment) -> dict:
    """Shape a PENDING payment as a checkout order.

    `public_key` is the gateway's publishable key. The secret is never included
    and never reachable from here.
    """
    provider = providers.get_provider()
    public_key = getattr(provider, "_key_id", None) or "rzp_test_sandbox"
    return {
        "payment": payment,
        "order_id": payment.razorpay_order_id,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
        "public_key": public_key,
        "provider": payment.provider,
        "is_sandbox": payment.is_sandbox,
        "demo_completion_available": providers.sandbox_provider() is not None,
    }


# ---------------------------------------------------------------- payments


class RidePaymentStartView(APIView):
    """Open a payment order for one of my rides.

    The amount comes from the ride's stored fare, never from the request body.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        request=None,
        responses={201: PaymentOrderSerializer},
        summary="Start paying for a ride",
    )
    def post(self, request, public_id):
        student = _student_profile(request)
        ride = get_object_or_404(Ride, public_id=public_id)
        payment = services.start_ride_payment(student=student, ride=ride)
        return Response(
            PaymentOrderSerializer(_order_payload(payment)).data,
            status=status.HTTP_201_CREATED,
        )


class RideSubscriptionSettleView(APIView):
    """Settle a ride using an active monthly plan — no gateway involved."""

    permission_classes = [IsStudent]

    @extend_schema(
        request=None,
        responses={201: PaymentSerializer},
        summary="Cover a ride with my monthly plan",
    )
    def post(self, request, public_id):
        student = _student_profile(request)
        ride = get_object_or_404(Ride, public_id=public_id)
        payment = services.settle_ride_with_subscription(student=student, ride=ride)
        return Response(PaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


class PaymentListView(APIView):
    """My payment history, newest first."""

    permission_classes = [IsStudent]

    @extend_schema(responses={200: PaymentSerializer(many=True)}, summary="My payments")
    def get(self, request):
        rows = services.payments_for(_student_profile(request))
        return Response(PaymentSerializer(rows, many=True).data)


class PaymentDetailView(APIView):
    """One of my payments — the receipt view."""

    permission_classes = [IsStudent]

    @extend_schema(responses={200: PaymentSerializer}, summary="Payment detail")
    def get(self, request, public_id):
        payment = get_object_or_404(
            Payment.objects.select_related("ride", "subscription"),
            public_id=public_id,
            student=_student_profile(request),
        )
        return Response(PaymentSerializer(payment).data)


class PaymentVerifyView(APIView):
    """Verify a gateway result and mark the payment paid.

    The signature is checked against the provider secret server-side. There is
    no request field that can assert success.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        request=VerifyPaymentSerializer,
        responses={200: PaymentSerializer},
        summary="Verify a payment",
    )
    def post(self, request, public_id):
        serializer = VerifyPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student = _student_profile(request)
        payment = get_object_or_404(Payment, public_id=public_id, student=student)

        verified = services.verify_payment(
            student=student,
            payment_id=payment.pk,
            gateway_payment_id=serializer.validated_data["razorpay_payment_id"],
            signature=serializer.validated_data["razorpay_signature"],
            method=serializer.validated_data.get("method"),
        )
        return Response(PaymentSerializer(verified).data)


class PaymentFailView(APIView):
    """Record that a checkout was abandoned or declined."""

    permission_classes = [IsStudent]

    @extend_schema(
        request=FailPaymentSerializer,
        responses={200: PaymentSerializer},
        summary="Mark a payment failed",
    )
    def post(self, request, public_id):
        serializer = FailPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student = _student_profile(request)
        payment = get_object_or_404(Payment, public_id=public_id, student=student)

        failed = services.fail_payment(
            student=student,
            payment_id=payment.pk,
            reason=serializer.validated_data["reason"],
        )
        return Response(PaymentSerializer(failed).data)


class PaymentDemoCompleteView(APIView):
    """Complete a sandbox payment without a real checkout.

    **Sandbox only.** With a Razorpay key configured this returns 400 — the
    signature must then come from Razorpay. Even here it is not a bypass: the
    endpoint asks the sandbox provider for a genuine signature and then runs the
    same verification every other payment goes through.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        request=None,
        responses={200: PaymentSerializer},
        summary="Complete a sandbox payment (development only)",
    )
    def post(self, request, public_id):
        student = _student_profile(request)
        payment = get_object_or_404(Payment, public_id=public_id, student=student)

        gateway_payment_id = services.new_gateway_payment_id()
        signature = services.demo_signature(payment, gateway_payment_id)
        if signature is None:
            return Response(
                {
                    "detail": (
                        "A live gateway is configured, so a payment must be "
                        "completed through its checkout."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        verified = services.verify_payment(
            student=student,
            payment_id=payment.pk,
            gateway_payment_id=gateway_payment_id,
            signature=signature,
            method=domain.PAYMENT_METHOD_UPI,
        )
        return Response(PaymentSerializer(verified).data)


# ----------------------------------------------------------- subscriptions


class SubscriptionQuoteView(APIView):
    """Price a monthly commute plan. Creates nothing."""

    permission_classes = [IsStudent]

    @extend_schema(
        request=SubscriptionQuoteRequestSerializer,
        responses={200: SubscriptionQuoteSerializer},
        summary="Quote a monthly plan",
    )
    def post(self, request):
        serializer = SubscriptionQuoteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        rides = data.get("rides_included", services.SUBSCRIPTION_RIDES_PER_MONTH)

        per_ride, undiscounted, monthly = services.quote_subscription(
            pickup_latitude=data["pickup_latitude"],
            pickup_longitude=data["pickup_longitude"],
            dropoff_latitude=data["dropoff_latitude"],
            dropoff_longitude=data["dropoff_longitude"],
            rides_included=rides,
        )
        payload = {
            "per_ride_fare": per_ride,
            "rides_included": rides,
            "undiscounted": undiscounted,
            "monthly_amount": monthly,
            "discount_percent": int((1 - services.SUBSCRIPTION_DISCOUNT) * 100),
            "currency": "INR",
            "pricing_model": "FIXED",
        }
        return Response(SubscriptionQuoteSerializer(payload).data)


class SubscriptionListCreateView(APIView):
    """My plans, or start a new one."""

    permission_classes = [IsStudent]

    @extend_schema(responses={200: SubscriptionSerializer(many=True)}, summary="My plans")
    def get(self, request):
        # Lazily retire anything past its end date so what is shown is true.
        services.expire_due_subscriptions()
        rows = services.subscriptions_for(_student_profile(request))
        return Response(SubscriptionSerializer(rows, many=True).data)

    @extend_schema(
        request=CreateSubscriptionSerializer,
        responses={201: SubscriptionCheckoutSerializer},
        summary="Start a monthly plan",
    )
    def post(self, request):
        serializer = CreateSubscriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        subscription, payment = services.create_subscription(
            student=_student_profile(request),
            pickup_address=data["pickup_address"],
            pickup_latitude=data["pickup_latitude"],
            pickup_longitude=data["pickup_longitude"],
            dropoff_address=data["dropoff_address"],
            dropoff_latitude=data["dropoff_latitude"],
            dropoff_longitude=data["dropoff_longitude"],
            weekdays=data["weekdays"],
            pickup_time=data["pickup_time"],
            rides_included=data.get("rides_included", services.SUBSCRIPTION_RIDES_PER_MONTH),
        )
        payload = {
            "subscription": subscription,
            "order": _order_payload(payment),
        }
        return Response(
            SubscriptionCheckoutSerializer(payload).data,
            status=status.HTTP_201_CREATED,
        )


class SubscriptionDetailView(APIView):
    """One of my plans, or cancel it."""

    permission_classes = [IsStudent]

    @extend_schema(responses={200: SubscriptionSerializer}, summary="Plan detail")
    def get(self, request, public_id):
        services.expire_due_subscriptions()
        plan = get_object_or_404(
            Subscription, public_id=public_id, student=_student_profile(request)
        )
        return Response(SubscriptionSerializer(plan).data)

    @extend_schema(responses={200: SubscriptionSerializer}, summary="Cancel a plan")
    def delete(self, request, public_id):
        plan = services.cancel_subscription(student=_student_profile(request), public_id=public_id)
        return Response(SubscriptionSerializer(plan).data)


class ActiveSubscriptionView(APIView):
    """My currently active plan, if I have one."""

    permission_classes = [IsStudent]

    @extend_schema(responses={200: SubscriptionSerializer}, summary="My active plan")
    def get(self, request):
        services.expire_due_subscriptions()
        plan = (
            Subscription.objects.filter(
                student=_student_profile(request),
                state=domain.SUBSCRIPTION_ACTIVE,
            )
            .order_by("-period_start")
            .first()
        )
        if plan is None:
            return Response({"detail": "No active plan."}, status=status.HTTP_404_NOT_FOUND)
        return Response(SubscriptionSerializer(plan).data)
