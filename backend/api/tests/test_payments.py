"""Payments: server-side amounts, real signature verification, isolation.

The two properties that matter most here:

* `test_amount_is_never_taken_from_the_client` — a client cannot choose its price
* `test_a_client_cannot_mark_a_payment_paid_by_claiming_success` — reaching PAID
  requires a signature that verifies server-side

Plus `test_paying_does_not_move_the_ride`, which keeps the Phase 1/2 ride
contract out of the payment domain.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.test import override_settings

from core import domain
from payments import providers, services
from payments.models import Payment
from rides.models import Ride

PAYMENTS = "/api/v1/payments/"


def pay_url(ride: Ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/pay/"


def sub_settle_url(ride: Ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/pay/subscription/"


def verify_url(payment: Payment) -> str:
    return f"{PAYMENTS}{payment.public_id}/verify/"


def fail_url(payment: Payment) -> str:
    return f"{PAYMENTS}{payment.public_id}/fail/"


def demo_url(payment: Payment) -> str:
    return f"{PAYMENTS}{payment.public_id}/demo-complete/"


def detail_url(payment: Payment) -> str:
    return f"{PAYMENTS}{payment.public_id}/"


def open_order(api, student, ride) -> Payment:
    response = api.login_as(student).post(pay_url(ride))
    assert response.status_code == 201, response.content
    return Payment.objects.get(public_id=response.json()["payment"]["id"])


# --------------------------------------------------------- the ride invariant


def test_paying_does_not_move_the_ride(api, student, requested_ride):
    """A payment outcome must never advance a ride."""
    before = Ride.objects.get(pk=requested_ride.pk)
    snapshot = (before.state, before.accepted_at, before.driver_id)

    payment = open_order(api, student, requested_ride)
    api.post(demo_url(payment))

    after = Ride.objects.get(pk=requested_ride.pk)
    assert (after.state, after.accepted_at, after.driver_id) == snapshot


def test_ride_and_payment_machines_are_disjoint():
    assert set(domain.PAYMENT_TRANSITIONS) & set(domain.RIDE_TRANSITIONS) == set()


def test_ride_transitions_unchanged_by_phase_4():
    assert domain.RIDE_TRANSITIONS == {
        "REQUESTED": ["ACCEPTED", "CANCELLED"],
        "ACCEPTED": ["DRIVER_ARRIVING", "CANCELLED"],
        "DRIVER_ARRIVING": ["IN_PROGRESS", "CANCELLED"],
        "IN_PROGRESS": ["COMPLETED"],
        "COMPLETED": [],
        "CANCELLED": [],
    }


def test_an_unpaid_ride_can_still_be_accepted_and_completed(
    api, student, verified_online_driver, requested_ride
):
    """Payment is additive: the Phase 1 flow works with no payment at all."""
    api.login_as(verified_online_driver)
    accepted = api.post(f"/api/v1/driver/requests/{requested_ride.public_id}/accept/")
    assert accepted.json()["state"] == domain.RIDE_ACCEPTED

    for action in ("arriving", "start", "complete"):
        api.post(f"/api/v1/driver/rides/{requested_ride.public_id}/{action}/")

    assert Ride.objects.get(pk=requested_ride.pk).state == domain.RIDE_COMPLETED
    assert Payment.objects.filter(ride=requested_ride).count() == 0


# ------------------------------------------------------------- order opening


def test_opening_an_order_uses_the_server_side_fare(api, student, requested_ride):
    body = api.login_as(student).post(pay_url(requested_ride)).json()

    assert Decimal(body["payment"]["amount"]) == requested_ride.fare_amount
    assert body["payment"]["state"] == domain.PAYMENT_PENDING
    assert body["order_id"].startswith("order_sbx_")
    assert body["amount_minor"] == int(requested_ride.fare_amount * 100)
    assert body["is_sandbox"] is True


def test_amount_is_never_taken_from_the_client(api, student, requested_ride):
    """Posting an amount must have no effect whatsoever."""
    body = (
        api.login_as(student)
        .post(pay_url(requested_ride), {"amount": "1.00", "state": "PAID"})
        .json()
    )

    assert Decimal(body["payment"]["amount"]) == requested_ride.fare_amount
    assert body["payment"]["state"] == domain.PAYMENT_PENDING


def test_the_order_never_exposes_a_gateway_secret(api, student, requested_ride):
    body = api.login_as(student).post(pay_url(requested_ride)).json()
    serialised = str(body)

    from django.conf import settings

    assert settings.SECRET_KEY not in serialised
    assert "key_secret" not in serialised
    assert "razorpay_signature" not in serialised


def test_opening_twice_reuses_the_pending_order(api, student, requested_ride):
    first = api.login_as(student).post(pay_url(requested_ride)).json()
    second = api.post(pay_url(requested_ride)).json()

    assert first["payment"]["id"] == second["payment"]["id"]
    assert Payment.objects.filter(ride=requested_ride).count() == 1


def test_cannot_open_an_order_for_another_students_ride(api, other_student, requested_ride):
    assert api.login_as(other_student).post(pay_url(requested_ride)).status_code == 404
    assert Payment.objects.count() == 0


def test_a_paid_ride_refuses_another_order(api, student, requested_ride):
    payment = open_order(api, student, requested_ride)
    api.post(demo_url(payment))

    again = api.post(pay_url(requested_ride))
    assert again.status_code == 400
    assert "already been paid" in str(again.json())


def test_unauthenticated_cannot_open_an_order(api, requested_ride):
    assert api.post(pay_url(requested_ride)).status_code == 401


# -------------------------------------------------------------- verification


def test_a_client_cannot_mark_a_payment_paid_by_claiming_success(api, student, requested_ride):
    """The only route to PAID is a signature that verifies."""
    payment = open_order(api, student, requested_ride)

    response = api.post(
        verify_url(payment),
        {"razorpay_payment_id": "pay_whatever", "razorpay_signature": "trust-me"},
    )
    assert response.status_code == 400
    assert "signature" in response.json()

    payment.refresh_from_db()
    assert payment.state == domain.PAYMENT_FAILED


def test_a_rejected_verification_is_persisted(api, student, requested_ride):
    """The FAILED row must survive the exception that reports it.

    Recording the rejection inside the same transaction as the raise would roll
    it back and leave the payment stuck at PENDING.
    """
    payment = open_order(api, student, requested_ride)
    api.post(
        verify_url(payment),
        {"razorpay_payment_id": "pay_forged", "razorpay_signature": "bad"},
    )

    stored = Payment.objects.get(pk=payment.pk)
    assert stored.state == domain.PAYMENT_FAILED
    assert stored.razorpay_payment_id == "pay_forged"
    assert stored.failure_reason
    assert stored.verified_at is None
    assert stored.paid_at is None


def test_a_correct_signature_is_accepted(api, student, requested_ride):
    payment = open_order(api, student, requested_ride)

    sandbox = providers.get_provider()
    gateway_id = "pay_sbx_test123"
    signature = sandbox.sign(order_id=payment.razorpay_order_id, payment_id=gateway_id)

    response = api.post(
        verify_url(payment),
        {"razorpay_payment_id": gateway_id, "razorpay_signature": signature},
    )
    assert response.status_code == 200
    assert response.json()["state"] == domain.PAYMENT_PAID

    payment.refresh_from_db()
    assert payment.verified_at is not None
    assert payment.paid_at is not None
    assert payment.razorpay_signature == signature


def test_a_signature_for_a_different_order_is_rejected(api, student, requested_ride, other_student):
    """Signatures are bound to their order, so one cannot be replayed."""
    payment = open_order(api, student, requested_ride)
    sandbox = providers.get_provider()

    # A valid signature, but for a different order id.
    wrong = sandbox.sign(order_id="order_sbx_someone_else", payment_id="pay_x")

    response = api.post(
        verify_url(payment),
        {"razorpay_payment_id": "pay_x", "razorpay_signature": wrong},
    )
    assert response.status_code == 400
    assert Payment.objects.get(pk=payment.pk).state == domain.PAYMENT_FAILED


def test_verification_requires_all_three_values(api, student, requested_ride):
    payment = open_order(api, student, requested_ride)
    response = api.post(verify_url(payment), {"razorpay_payment_id": "pay_x"})
    assert response.status_code == 400
    assert "razorpay_signature" in response.json()


def test_a_paid_payment_cannot_be_verified_again(api, student, requested_ride):
    payment = open_order(api, student, requested_ride)
    api.post(demo_url(payment))

    again = api.post(demo_url(payment))
    assert again.status_code == 400
    assert "already paid" in str(again.json()).lower()


def test_a_failed_payment_cannot_be_verified(api, student, requested_ride):
    payment = open_order(api, student, requested_ride)
    api.post(fail_url(payment), {"reason": "Cancelled at checkout"})

    response = api.post(demo_url(payment))
    assert response.status_code == 400


def test_another_student_cannot_verify_your_payment(api, student, other_student, requested_ride):
    payment = open_order(api, student, requested_ride)

    api.logout_user().login_as(other_student)
    response = api.post(
        verify_url(payment),
        {"razorpay_payment_id": "pay_x", "razorpay_signature": "y"},
    )
    assert response.status_code == 404
    assert Payment.objects.get(pk=payment.pk).state == domain.PAYMENT_PENDING


def test_abandoning_a_checkout_records_a_failure(api, student, requested_ride):
    payment = open_order(api, student, requested_ride)

    response = api.post(fail_url(payment), {"reason": "Closed the sheet"})
    assert response.status_code == 200
    assert response.json()["state"] == domain.PAYMENT_FAILED
    assert response.json()["failure_reason"] == "Closed the sheet"


# ------------------------------------------------------- the payment machine


@pytest.mark.parametrize(
    ("source", "target", "legal"),
    [
        ("PENDING", "PAID", True),
        ("PENDING", "FAILED", True),
        ("PAID", "REFUNDED", True),
        ("PAID", "PENDING", False),
        ("PAID", "FAILED", False),
        ("FAILED", "PAID", False),
        ("FAILED", "PENDING", False),
        ("REFUNDED", "PAID", False),
        ("PENDING", "PENDING", False),
    ],
)
def test_payment_transition_matrix(source, target, legal):
    assert domain.can_transition_payment(source, target) is legal


def test_illegal_payment_transition_raises(db, student, requested_ride):
    from core.exceptions import InvalidStateTransition

    payment = Payment.objects.create(
        student=student.student_profile,
        ride=requested_ride,
        amount=Decimal("100.00"),
        state=domain.PAYMENT_FAILED,
    )
    with pytest.raises(InvalidStateTransition):
        payment.transition_to(domain.PAYMENT_PAID)


def test_a_payment_settles_exactly_one_thing(db, student, requested_ride):
    """The database refuses a payment that settles both or neither."""
    from django.db.utils import IntegrityError

    with pytest.raises(IntegrityError):
        Payment.objects.create(
            student=student.student_profile,
            ride=None,
            subscription=None,
            amount=Decimal("100.00"),
        )


# ------------------------------------------------------------------ history


def test_history_is_scoped_to_the_caller(api, student, other_student, requested_ride):
    payment = open_order(api, student, requested_ride)
    api.post(demo_url(payment))

    mine = api.get(PAYMENTS).json()
    assert len(mine) == 1
    assert mine[0]["state"] == domain.PAYMENT_PAID
    assert mine[0]["ride_id"] == str(requested_ride.public_id)
    assert mine[0]["ride_summary"] == (
        f"{requested_ride.pickup_address} → {requested_ride.dropoff_address}"
    )

    assert api.logout_user().login_as(other_student).get(PAYMENTS).json() == []


def test_a_receipt_carries_what_a_receipt_needs(api, student, requested_ride):
    payment = open_order(api, student, requested_ride)
    api.post(demo_url(payment))

    receipt = api.get(detail_url(payment)).json()
    assert receipt["reference"]
    assert receipt["amount"] == str(requested_ride.fare_amount)
    assert receipt["currency"] == "INR"
    assert receipt["state"] == domain.PAYMENT_PAID
    assert receipt["paid_at"] is not None
    assert receipt["razorpay_payment_id"]
    assert receipt["is_sandbox"] is True
    # Verification material is not echoed back.
    assert "razorpay_signature" not in receipt


def test_another_student_cannot_read_the_receipt(api, student, other_student, requested_ride):
    payment = open_order(api, student, requested_ride)
    api.logout_user().login_as(other_student)
    assert api.get(detail_url(payment)).status_code == 404


# ------------------------------------------------------------ role isolation


def test_drivers_have_no_payment_access(api, verified_online_driver, requested_ride):
    api.login_as(verified_online_driver)
    assert api.get(PAYMENTS).status_code == 403
    assert api.post(pay_url(requested_ride)).status_code == 403


def test_guardians_have_no_payment_access(api, guardian_link, requested_ride):
    """Phase 3 granted guardians rides and safety — not money."""
    api.login_as(guardian_link.user)
    assert api.get(PAYMENTS).status_code == 403
    assert api.post(pay_url(requested_ride)).status_code == 403


# ------------------------------------------------------------ notifications


def test_a_successful_payment_notifies_the_student(api, student, requested_ride):
    from engagement.models import Notification

    payment = open_order(api, student, requested_ride)
    api.post(demo_url(payment))

    notification = Notification.objects.get(recipient=student, title="Payment successful")
    assert notification.kind == domain.NOTIFICATION_PAYMENT
    assert payment.reference in notification.body
    # No push in this phase.
    assert notification.pushed_at is None


def test_a_failed_payment_notifies_the_student(api, student, requested_ride):
    from engagement.models import Notification

    payment = open_order(api, student, requested_ride)
    api.post(
        verify_url(payment),
        {"razorpay_payment_id": "pay_x", "razorpay_signature": "bad"},
    )

    assert Notification.objects.filter(recipient=student, title="Payment failed").exists()


# -------------------------------------------------------------- the provider


def test_sandbox_is_selected_without_keys():
    provider = providers.get_provider()
    assert provider.name == "SANDBOX"
    assert provider.is_sandbox is True


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_abc123",
    RAZORPAY_KEY_SECRET="secret123",
    PAYMENTS_PROVIDER_CACHE=False,
)
def test_a_razorpay_test_key_selects_razorpay():
    provider = providers.get_provider()
    assert provider.name == "RAZORPAY"
    assert provider.is_sandbox is True


@override_settings(
    RAZORPAY_KEY_ID="rzp_live_abc123",
    RAZORPAY_KEY_SECRET="secret123",
    PAYMENTS_PROVIDER_CACHE=False,
)
def test_a_live_razorpay_key_is_refused():
    """This prototype must never touch real money."""
    from django.core.exceptions import ImproperlyConfigured

    with pytest.raises(ImproperlyConfigured, match="test key"):
        providers.get_provider()


@override_settings(
    RAZORPAY_KEY_ID="rzp_test_abc123",
    RAZORPAY_KEY_SECRET="secret123",
    PAYMENTS_PROVIDER_CACHE=False,
)
def test_the_demo_completion_endpoint_is_sandbox_only(api, student, requested_ride):
    """With a gateway configured there must be no shortcut to PAID."""
    payment = Payment.objects.create(
        student=student.student_profile,
        ride=requested_ride,
        amount=requested_ride.fare_amount,
        razorpay_order_id="order_test_1",
        provider="RAZORPAY",
    )
    response = api.login_as(student).post(demo_url(payment))
    assert response.status_code == 400
    assert "checkout" in str(response.json()).lower()
    assert Payment.objects.get(pk=payment.pk).state == domain.PAYMENT_PENDING


def test_both_providers_use_the_same_signature_scheme():
    """The sandbox is not a weaker check — the algorithm is identical."""
    from payments.providers.base import expected_signature

    secret = "shared-secret"
    manual = expected_signature(order_id="order_1", payment_id="pay_1", secret=secret)
    sandbox = providers.SandboxProvider(secret)
    assert sandbox.sign(order_id="order_1", payment_id="pay_1") == manual

    razorpay = providers.RazorpayProvider("rzp_test_x", secret)
    # Both accept the same signature, and both reject a wrong one.
    sandbox.verify(order_id="order_1", payment_id="pay_1", signature=manual)
    razorpay.verify(order_id="order_1", payment_id="pay_1", signature=manual)

    for provider in (sandbox, razorpay):
        with pytest.raises(providers.SignatureInvalid):
            provider.verify(order_id="order_1", payment_id="pay_1", signature="wrong")


@pytest.mark.parametrize(
    ("order_id", "payment_id", "signature"),
    [("", "pay_1", "sig"), ("order_1", "", "sig"), ("order_1", "pay_1", "")],
)
def test_verification_rejects_missing_values(order_id, payment_id, signature):
    from payments.providers.base import check_signature

    with pytest.raises(providers.SignatureInvalid):
        check_signature(
            order_id=order_id,
            payment_id=payment_id,
            signature=signature,
            secret="s",
        )


def test_fare_for_prefers_the_stored_amount(db, requested_ride):
    assert services.fare_for(requested_ride) == requested_ride.fare_amount


def test_fare_for_recomputes_when_a_ride_has_no_stored_fare(db, requested_ride):
    requested_ride.fare_amount = None
    requested_ride.save(update_fields=["fare_amount"])

    recomputed = services.fare_for(requested_ride)
    assert recomputed > 0
