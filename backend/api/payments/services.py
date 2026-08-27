"""Payment and subscription operations.

Two invariants this module exists to hold:

1. **The amount is always server-side.** A client asks to pay for a ride or a
   subscription; it never states what that costs. Ride fares come from
   `rides.fares`, computed from the stored coordinates.
2. **A payment outcome never moves a ride.** `Ride.transition_to` is not
   imported here and `ride.state` is never written. Payments and rides advance on
   separate machines; a paid ride is still whatever state the driver put it in.

Marking a payment paid requires a signature that verifies server-side. A client
asserting success is not enough — see `payments.providers`.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from accounts.models import StudentProfile
from core import domain
from engagement import services as engagement
from payments import providers
from payments.models import Payment, Subscription
from rides import fares
from rides.models import Ride

#: Monthly plans are priced as a fixed multiple of one trip's fare, discounted.
#: A flat multiple keeps pricing fixed and inspectable, as the SRS requires —
#: there is no demand or time component anywhere in this calculation.
SUBSCRIPTION_RIDES_PER_MONTH = 40
SUBSCRIPTION_DISCOUNT = Decimal("0.75")


class PaymentUnavailable(ValidationError):
    """The payment cannot be acted on in its current state."""

    default_code = "payment_unavailable"


# ------------------------------------------------------------------ helpers


def _locked_payment(payment_id: int) -> Payment:
    return (
        Payment.objects.select_for_update(of=("self",))
        .select_related("student", "student__user", "ride", "subscription")
        .get(pk=payment_id)
    )


def _notify_student(payment: Payment, *, title: str, body: str) -> None:
    engagement.notify(
        payment.student.user,
        kind=domain.NOTIFICATION_PAYMENT,
        title=title,
        body=body,
        ride=payment.ride,
    )


# ------------------------------------------------------------ ride payments


def fare_for(ride: Ride) -> Decimal:
    """The authoritative fare for a ride.

    Prefers the amount stored when the ride was booked — that is what the
    student was quoted and agreed to. Recomputes from coordinates only if a ride
    somehow has no stored fare, so the answer is never client-supplied.
    """
    if ride.fare_amount is not None:
        return ride.fare_amount
    _, amount = fares.quote_for_trip(
        ride.pickup_latitude,
        ride.pickup_longitude,
        ride.dropoff_latitude,
        ride.dropoff_longitude,
    )
    return amount


def covering_subscription(ride: Ride) -> Subscription | None:
    """An active subscription that already pays for this ride, if any."""
    candidates = Subscription.objects.filter(
        student_id=ride.student_id, state=domain.SUBSCRIPTION_ACTIVE
    ).order_by("-period_start")
    return next((plan for plan in candidates if plan.covers(ride)), None)


@transaction.atomic
def start_ride_payment(*, student: StudentProfile, ride: Ride) -> Payment:
    """Open a payment order for a ride.

    Returns the existing PENDING payment if one is already open, so a student
    tapping twice does not create two orders. Refuses if the ride is already
    paid or covered by a subscription.
    """
    if ride.student_id != student.pk:
        raise NotFound("No such ride.")

    if Payment.objects.filter(ride=ride, state=domain.PAYMENT_PAID).exists():
        raise PaymentUnavailable("This ride has already been paid for.")

    plan = covering_subscription(ride)
    if plan is not None:
        raise PaymentUnavailable(
            "This ride is covered by your monthly commute plan — no payment is needed."
        )

    existing = (
        Payment.objects.filter(ride=ride, state=domain.PAYMENT_PENDING)
        .order_by("-created_at")
        .first()
    )
    if existing is not None:
        return existing

    return _open_order(
        student=student,
        amount=fare_for(ride),
        ride=ride,
        receipt=f"ride-{str(ride.public_id)[:8]}",
    )


@transaction.atomic
def settle_ride_with_subscription(*, student: StudentProfile, ride: Ride) -> Payment:
    """Record a zero-gateway payment covered by an active plan.

    Still a real `Payment` row, so ride history and admin reporting see one
    consistent record per ride however it was paid.
    """
    if ride.student_id != student.pk:
        raise NotFound("No such ride.")

    plan = covering_subscription(ride)
    if plan is None:
        raise PaymentUnavailable("No active plan covers this ride.")

    if Payment.objects.filter(ride=ride, state=domain.PAYMENT_PAID).exists():
        raise PaymentUnavailable("This ride has already been paid for.")

    payment = Payment.objects.create(
        student=student,
        ride=ride,
        amount=fare_for(ride),
        method=domain.PAYMENT_METHOD_SUBSCRIPTION,
        state=domain.PAYMENT_PENDING,
        provider="SUBSCRIPTION",
        is_sandbox=True,
    )
    payment.transition_to(domain.PAYMENT_PAID)

    plan.rides_used += 1
    plan.save(update_fields=["rides_used", "updated_at"])

    _notify_student(
        payment,
        title="Covered by your plan",
        body=(f"Your ride to {ride.dropoff_address} was covered by your monthly commute plan."),
    )
    return payment


# ------------------------------------------------------------ order opening


def _open_order(
    *,
    student: StudentProfile,
    amount: Decimal,
    receipt: str,
    ride: Ride | None = None,
    subscription: Subscription | None = None,
    method: str = domain.PAYMENT_METHOD_UPI,
) -> Payment:
    """Create a PENDING payment and an order with the configured provider."""
    provider = providers.get_provider()
    order = provider.create_order(amount=amount, currency="INR", receipt=receipt)

    return Payment.objects.create(
        student=student,
        ride=ride,
        subscription=subscription,
        amount=amount,
        currency=order.currency,
        method=method,
        state=domain.PAYMENT_PENDING,
        provider=order.provider,
        razorpay_order_id=order.order_id,
        is_sandbox=order.is_sandbox,
    )


# ------------------------------------------------------------- verification


def verify_payment(
    *,
    student: StudentProfile,
    payment_id: int,
    gateway_payment_id: str,
    signature: str,
    method: str | None = None,
) -> Payment:
    """Verify a gateway result and, only then, mark the payment paid.

    The signature is checked server-side against the provider's secret. A client
    that simply claims success gets a 400 — which is the whole point of this
    function existing rather than trusting a callback.

    Transaction shape matters here: a rejection is **committed** before the
    exception that reports it is raised. Recording the failure inside the same
    atomic block as the raise would roll the record back, leaving the payment
    stuck at PENDING with no trace of the attempt.
    """
    rejection: str | None = None

    with transaction.atomic():
        payment = _locked_payment(payment_id)

        if payment.student_id != student.pk:
            raise NotFound("No such payment.")

        if payment.state != domain.PAYMENT_PENDING:
            raise PaymentUnavailable(
                f"This payment is already {payment.state.lower()} and cannot be verified again."
            )

        provider = providers.get_provider()
        try:
            provider.verify(
                order_id=payment.razorpay_order_id,
                payment_id=gateway_payment_id,
                signature=signature,
            )
        except providers.SignatureInvalid as error:
            rejection = str(error)

        payment.razorpay_payment_id = gateway_payment_id
        payment.razorpay_signature = signature

        if rejection is not None:
            payment.save(update_fields=["razorpay_payment_id", "razorpay_signature"])
            payment.transition_to(domain.PAYMENT_FAILED, reason=rejection)
            _notify_student(
                payment,
                title="Payment failed",
                body=(
                    f"We could not verify your payment of INR {payment.amount}. "
                    f"Nothing has been charged."
                ),
            )
        else:
            if method:
                payment.method = method
            payment.save(
                update_fields=[
                    "razorpay_payment_id",
                    "razorpay_signature",
                    "method",
                ]
            )
            payment.transition_to(domain.PAYMENT_PAID)

            # A verified subscription payment is what activates the plan.
            if payment.subscription_id:
                activate_subscription(subscription=payment.subscription)

            what = (
                f"your ride to {payment.ride.dropoff_address}"
                if payment.ride_id
                else "your monthly commute plan"
            )
            _notify_student(
                payment,
                title="Payment successful",
                body=(f"INR {payment.amount} paid for {what}. Reference {payment.reference}."),
            )

    # The transaction has committed. Only now report a rejection, so the FAILED
    # row survives.
    if rejection is not None:
        raise ValidationError({"signature": rejection})

    return payment


@transaction.atomic
def fail_payment(*, student: StudentProfile, payment_id: int, reason: str = "") -> Payment:
    """Record that a checkout was abandoned or rejected by the gateway."""
    payment = _locked_payment(payment_id)

    if payment.student_id != student.pk:
        raise NotFound("No such payment.")
    if payment.state != domain.PAYMENT_PENDING:
        raise PaymentUnavailable(f"This payment is already {payment.state.lower()}.")

    payment.transition_to(domain.PAYMENT_FAILED, reason=reason or "The payment was not completed.")
    _notify_student(
        payment,
        title="Payment not completed",
        body=(f"Your payment of INR {payment.amount} was not completed. You can try again."),
    )
    return payment


# ------------------------------------------------------------ subscriptions


def month_window(start: date | None = None) -> tuple[date, date]:
    """A one-month window beginning on `start` (default today)."""
    begin = start or timezone.localdate()
    days_in_month = calendar.monthrange(begin.year, begin.month)[1]
    return begin, begin + timedelta(days=days_in_month - 1)


def quote_subscription(
    *,
    pickup_latitude,
    pickup_longitude,
    dropoff_latitude,
    dropoff_longitude,
    rides_included: int = SUBSCRIPTION_RIDES_PER_MONTH,
) -> tuple[Decimal, Decimal, Decimal]:
    """`(per_ride_fare, undiscounted, monthly_price)` for a recurring route.

    Fixed pricing: a flat multiple of the single-trip fare with a flat discount.
    No demand, time-of-day or AI component — the SRS excludes all three.
    """
    _, per_ride = fares.quote_for_trip(
        pickup_latitude, pickup_longitude, dropoff_latitude, dropoff_longitude
    )
    undiscounted = (per_ride * rides_included).quantize(Decimal("0.01"))
    monthly = (undiscounted * SUBSCRIPTION_DISCOUNT).quantize(Decimal("0.01"))
    return per_ride, undiscounted, monthly


def validate_weekdays(weekdays: list[str]) -> list[str]:
    """Normalise a schedule to contract weekday values, in week order."""
    if not weekdays:
        raise ValidationError({"weekdays": "Choose at least one day."})

    unknown = [day for day in weekdays if day not in domain.WEEKDAY_VALUES]
    if unknown:
        raise ValidationError({"weekdays": f"Not valid days: {', '.join(unknown)}."})
    # Deduplicate and order Monday-first so stored schedules are comparable.
    return [day for day in domain.WEEKDAY_VALUES if day in set(weekdays)]


@transaction.atomic
def create_subscription(
    *,
    student: StudentProfile,
    pickup_address: str,
    pickup_latitude,
    pickup_longitude,
    dropoff_address: str,
    dropoff_latitude,
    dropoff_longitude,
    weekdays: list[str],
    pickup_time,
    rides_included: int = SUBSCRIPTION_RIDES_PER_MONTH,
) -> tuple[Subscription, Payment]:
    """Create a PENDING subscription and open a payment for it.

    The plan does **not** become active here. Only a verified payment activates
    it — this prototype never grants a paid plan on a client's word.
    """
    days = validate_weekdays(weekdays)

    # Same notion of "same route" as Subscription.covers, so a student cannot
    # end up with two plans that both claim the same commute.
    open_plans = Subscription.objects.filter(
        student=student,
        state__in=[domain.SUBSCRIPTION_PENDING, domain.SUBSCRIPTION_ACTIVE],
    )
    for plan in open_plans:
        if plan.matches_route(
            pickup_latitude=pickup_latitude,
            pickup_longitude=pickup_longitude,
            dropoff_latitude=dropoff_latitude,
            dropoff_longitude=dropoff_longitude,
        ):
            raise ValidationError(
                "You already have a plan for that route. Cancel it before starting another."
            )

    _, _, monthly = quote_subscription(
        pickup_latitude=pickup_latitude,
        pickup_longitude=pickup_longitude,
        dropoff_latitude=dropoff_latitude,
        dropoff_longitude=dropoff_longitude,
        rides_included=rides_included,
    )
    period_start, period_end = month_window()

    subscription = Subscription.objects.create(
        student=student,
        state=domain.SUBSCRIPTION_PENDING,
        pickup_address=pickup_address,
        pickup_latitude=pickup_latitude,
        pickup_longitude=pickup_longitude,
        dropoff_address=dropoff_address,
        dropoff_latitude=dropoff_latitude,
        dropoff_longitude=dropoff_longitude,
        weekdays=days,
        pickup_time=pickup_time,
        period_start=period_start,
        period_end=period_end,
        rides_included=rides_included,
        rides_used=0,
        amount=monthly,
    )

    payment = _open_order(
        student=student,
        amount=monthly,
        subscription=subscription,
        receipt=f"plan-{str(subscription.public_id)[:8]}",
    )
    return subscription, payment


@transaction.atomic
def activate_subscription(*, subscription: Subscription) -> Subscription:
    """Turn a paid plan on. Called only from `verify_payment`."""
    if subscription.state == domain.SUBSCRIPTION_ACTIVE:
        return subscription

    subscription.transition_to(domain.SUBSCRIPTION_ACTIVE)
    engagement.notify(
        subscription.student.user,
        kind=domain.NOTIFICATION_PAYMENT,
        title="Monthly plan active",
        body=(
            f"Your commute plan from {subscription.pickup_address} to "
            f"{subscription.dropoff_address} is active until "
            f"{subscription.period_end:%d %b}."
        ),
    )
    return subscription


@transaction.atomic
def cancel_subscription(*, student: StudentProfile, public_id) -> Subscription:
    """Cancel one of this student's plans."""
    try:
        subscription = Subscription.objects.select_for_update(of=("self",)).get(
            public_id=public_id, student=student
        )
    except Subscription.DoesNotExist as exc:
        raise NotFound("No such plan.") from exc

    if subscription.state in domain.TERMINAL_SUBSCRIPTION_STATES:
        raise ValidationError(f"This plan is already {subscription.state.lower()}.")

    subscription.transition_to(domain.SUBSCRIPTION_CANCELLED)
    return subscription


def expire_due_subscriptions() -> int:
    """Move plans past their end date to EXPIRED.

    Called on read rather than by a scheduler: this prototype has no worker
    process, and doing it lazily keeps what a student sees correct without
    claiming a background billing engine exists.
    """
    today = timezone.localdate()
    due = Subscription.objects.filter(state=domain.SUBSCRIPTION_ACTIVE, period_end__lt=today)
    count = 0
    for subscription in due:
        subscription.transition_to(domain.SUBSCRIPTION_EXPIRED)
        count += 1
    return count


# ---------------------------------------------------------------- querysets


def payments_for(student: StudentProfile):
    """This student's payments, newest first."""
    return (
        Payment.objects.filter(student=student)
        .select_related("ride", "subscription")
        .order_by("-created_at")
    )


def subscriptions_for(student: StudentProfile):
    """This student's plans, newest first."""
    return Subscription.objects.filter(student=student).order_by("-created_at")


def demo_signature(payment: Payment, gateway_payment_id: str) -> str | None:
    """A valid signature for a sandbox payment, or None outside sandbox mode.

    This is what lets the prototype complete a payment without a real checkout.
    It is not a bypass: the value still has to pass `verify_payment`, and in
    Razorpay mode this returns None so no shortcut exists.
    """
    sandbox = providers.sandbox_provider()
    if sandbox is None:
        return None
    return sandbox.sign(order_id=payment.razorpay_order_id, payment_id=gateway_payment_id)


def new_gateway_payment_id() -> str:
    """A plausible gateway payment id for a sandbox completion."""
    return f"pay_sbx_{uuid.uuid4().hex[:18]}"
