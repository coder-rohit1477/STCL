"""Paying a monthly fee statement: start, verify, fail, sandbox completion.

Unlike the read-only views in `commute.views`, these must name *which* statement
or payment they act on, so they take an id. Every lookup is still built from the
caller's own profile (`student=...`, `statement__student=...`), so another
student's id is indistinguishable from one that does not exist: **404, never
403**, and nothing reveals that the row is there.

The money rules live in `commute.billing` and are not repeated here: the amount
comes from the statement, PAID needs a signature the server verifies, a settled
statement refuses another payment, and a rejected signature is recorded before
the error is returned.
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from commute import billing
from commute.models import FeePayment, MonthlyFeeStatement
from commute.serializers import FeePaymentOrderSerializer, StudentFeePaymentSerializer
from commute.views import _student_profile
from core import domain
from core.permissions import IsStudent
from payments import providers
from payments import services as payment_services
from payments.serializers import FailPaymentSerializer, VerifyPaymentSerializer


def _own_statement(request, public_id) -> MonthlyFeeStatement:
    return get_object_or_404(
        MonthlyFeeStatement, public_id=public_id, student=_student_profile(request)
    )


def _own_payment(request, public_id) -> FeePayment:
    return get_object_or_404(
        FeePayment.objects.select_related("statement"),
        public_id=public_id,
        statement__student=_student_profile(request),
    )


def _order_payload(payment: FeePayment) -> dict:
    provider = providers.get_provider()
    return {
        "payment": payment,
        "order_id": payment.razorpay_order_id,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
        "public_key": getattr(provider, "_key_id", None) or "rzp_test_sandbox",
        "provider": payment.provider,
        "is_sandbox": payment.is_sandbox,
        "demo_completion_available": providers.sandbox_provider() is not None,
        "period_label": payment.statement.period_label,
    }


class StudentFeePayView(APIView):
    """Open (or resume) a checkout for one of my statements.

    No request body: the amount is the statement's, and a retry returns the
    order already open rather than creating a second one.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        request=None,
        responses={201: FeePaymentOrderSerializer},
        summary="Start paying a monthly fee statement",
    )
    def post(self, request, public_id):
        statement = _own_statement(request, public_id)
        payment = billing.open_fee_payment(statement=statement)
        return Response(
            FeePaymentOrderSerializer(_order_payload(payment)).data,
            status=status.HTTP_201_CREATED,
        )


class StudentFeePaymentVerifyView(APIView):
    """Verify a gateway result and, only if the signature holds, mark it paid."""

    permission_classes = [IsStudent]

    @extend_schema(
        request=VerifyPaymentSerializer,
        responses={200: StudentFeePaymentSerializer},
        summary="Verify a fee payment",
    )
    def post(self, request, public_id):
        serializer = VerifyPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = _own_payment(request, public_id)

        verified = billing.verify_fee_payment(
            payment_id=payment.pk,
            gateway_payment_id=serializer.validated_data["razorpay_payment_id"],
            signature=serializer.validated_data["razorpay_signature"],
            method=serializer.validated_data.get("method"),
        )
        return Response(StudentFeePaymentSerializer(verified).data)


class StudentFeePaymentFailView(APIView):
    """Record that a checkout was closed, declined or timed out."""

    permission_classes = [IsStudent]

    @extend_schema(
        request=FailPaymentSerializer,
        responses={200: StudentFeePaymentSerializer},
        summary="Mark a fee payment failed",
    )
    def post(self, request, public_id):
        serializer = FailPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = _own_payment(request, public_id)

        failed = billing.fail_fee_payment(
            payment_id=payment.pk, reason=serializer.validated_data["reason"]
        )
        return Response(StudentFeePaymentSerializer(failed).data)


class StudentFeePaymentDemoCompleteView(APIView):
    """Complete a sandbox fee payment without a real checkout.

    **Sandbox only.** With a Razorpay key configured this returns 400: the
    signature must then come from Razorpay. Even in the sandbox it is not a
    bypass: it obtains a genuine sandbox signature and runs the same
    verification as every other payment.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        request=None,
        responses={200: StudentFeePaymentSerializer},
        summary="Complete a sandbox fee payment (demo only)",
    )
    def post(self, request, public_id):
        payment = _own_payment(request, public_id)

        sandbox = providers.sandbox_provider()
        if sandbox is None:
            return Response(
                {
                    "detail": (
                        "A live gateway is configured, so a payment must be "
                        "completed through its checkout."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        gateway_payment_id = payment_services.new_gateway_payment_id()
        verified = billing.verify_fee_payment(
            payment_id=payment.pk,
            gateway_payment_id=gateway_payment_id,
            signature=sandbox.sign(
                order_id=payment.razorpay_order_id, payment_id=gateway_payment_id
            ),
            method=domain.PAYMENT_METHOD_UPI,
        )
        return Response(StudentFeePaymentSerializer(verified).data)
