"""Paying a monthly fee through the API: what a student can and cannot do.

The money rules themselves (amount from the statement, one PAID per statement,
a committed rejection) are covered at the service level in test_fee_billing.py.
These tests are about the HTTP surface: ownership, what a request can carry,
and that the sandbox shortcut does not exist once a real gateway is configured.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import StudentProfile
from commute import billing
from commute.models import FeePayment, MonthlyFeeStatement
from core import domain
from payments.providers.base import expected_signature

User = get_user_model()

YEAR, MONTH = 2026, 11
RAZORPAY = {
    "RAZORPAY_KEY_ID": "rzp_test_feeapi",
    "RAZORPAY_KEY_SECRET": "fee-api-test-secret",
    "PAYMENTS_PROVIDER_CACHE": False,
}


def _student(n: int) -> StudentProfile:
    user = User.objects.create_user(
        phone=f"+91982000{n:04d}",
        password="x",
        full_name=f"Payer {n}",
        role=domain.ROLE_STUDENT,
    )
    return StudentProfile.objects.create(user=user, university_id=f"MUJPAY{n:05d}")


def _statement(student, amount="4000.00", *, month=MONTH) -> MonthlyFeeStatement:
    return MonthlyFeeStatement.objects.create(
        student=student,
        period_year=YEAR,
        period_month=month,
        base_fee=Decimal(amount),
        payable_amount=Decimal(amount),
    )


def _as(student) -> APIClient:
    client = APIClient()
    client.force_authenticate(student.user)
    return client


def pay_url(statement):
    return f"/api/v1/student/fees/{statement.public_id}/pay/"


def payment_url(payment, action):
    return f"/api/v1/student/fee-payments/{payment.public_id}/{action}/"


@pytest.fixture
def alice(db):
    return _student(1)


@pytest.fixture
def bob(db):
    return _student(2)


# ------------------------------------------------------------------ start


def test_starting_a_payment_opens_an_order_for_the_statement_amount(alice):
    statement = _statement(alice, "2000.00")

    response = _as(alice).post(pay_url(statement))

    assert response.status_code == 201, response.content
    body = response.json()
    assert body["amount_minor"] == 200000
    assert body["currency"] == "INR"
    assert body["period_label"] == f"{YEAR}-{MONTH:02d}"
    assert body["payment"]["state"] == domain.PAYMENT_PENDING
    assert body["payment"]["amount"] == "2000.00"
    assert body["is_sandbox"] is True
    assert body["demo_completion_available"] is True
    # Secrets and verification material never leave the server.
    flat = str(body)
    assert "secret" not in flat.lower()
    assert "razorpay_signature" not in flat


def test_an_amount_in_the_request_is_ignored(alice):
    statement = _statement(alice, "4000.00")

    response = _as(alice).post(pay_url(statement), {"amount": "1.00"}, format="json")

    assert response.json()["payment"]["amount"] == "4000.00"
    assert FeePayment.objects.get().amount == Decimal("4000.00")


def test_starting_twice_resumes_the_open_order(alice):
    statement = _statement(alice)
    client = _as(alice)

    first = client.post(pay_url(statement)).json()
    second = client.post(pay_url(statement)).json()

    assert first["payment"]["id"] == second["payment"]["id"]
    assert first["order_id"] == second["order_id"]
    assert FeePayment.objects.count() == 1


def test_a_recomputed_amount_gets_a_fresh_order(alice):
    statement = _statement(alice, "4000.00")
    client = _as(alice)
    first = client.post(pay_url(statement)).json()

    MonthlyFeeStatement.objects.filter(pk=statement.pk).update(payable_amount=Decimal("2000.00"))
    second = client.post(pay_url(statement)).json()

    assert second["payment"]["id"] != first["payment"]["id"]
    assert second["payment"]["amount"] == "2000.00"


def test_a_paid_statement_refuses_another_payment(alice):
    statement = _statement(alice)
    client = _as(alice)
    order = client.post(pay_url(statement)).json()
    client.post(f"/api/v1/student/fee-payments/{order['payment']['id']}/demo-complete/")

    again = client.post(pay_url(statement))

    assert again.status_code == 400
    assert "already been paid" in str(again.json())


# --------------------------------------------------------------- ownership


def test_another_students_statement_is_not_found(alice, bob):
    bobs = _statement(bob)

    response = _as(alice).post(pay_url(bobs))

    assert response.status_code == 404
    assert not FeePayment.objects.exists()


@pytest.mark.parametrize("action", ["verify", "fail", "demo-complete"])
def test_another_students_payment_is_not_found(alice, bob, action):
    payment = billing.open_fee_payment(statement=_statement(bob))

    response = _as(alice).post(
        payment_url(payment, action),
        {"razorpay_payment_id": "pay_x", "razorpay_signature": "sig"},
        format="json",
    )

    assert response.status_code == 404
    payment.refresh_from_db()
    assert payment.state == domain.PAYMENT_PENDING


@pytest.mark.parametrize("role", [domain.ROLE_DRIVER, domain.ROLE_GUARDIAN, domain.ROLE_ADMIN])
def test_other_roles_cannot_pay(db, alice, role):
    statement = _statement(alice)
    other = User.objects.create_user(phone="+919830000001", password="x", full_name="X", role=role)
    client = APIClient()
    client.force_authenticate(other)

    assert client.post(pay_url(statement)).status_code == 403


def test_anonymous_cannot_pay(alice):
    assert APIClient().post(pay_url(_statement(alice))).status_code == 401


# ------------------------------------------------------------ verification


def test_sandbox_completion_marks_the_statement_paid(alice):
    statement = _statement(alice)
    client = _as(alice)
    order = client.post(pay_url(statement)).json()

    response = client.post(f"/api/v1/student/fee-payments/{order['payment']['id']}/demo-complete/")

    assert response.status_code == 200, response.content
    assert response.json()["state"] == domain.PAYMENT_PAID
    assert response.json()["paid_at"]
    statement.refresh_from_db()
    assert statement.is_paid is True
    listed = client.get("/api/v1/student/fees/").json()
    assert listed[0]["is_paid"] is True


def test_a_forged_signature_is_refused_and_recorded_as_failed(alice):
    statement = _statement(alice)
    client = _as(alice)
    order = client.post(pay_url(statement)).json()

    response = client.post(
        f"/api/v1/student/fee-payments/{order['payment']['id']}/verify/",
        {"razorpay_payment_id": "pay_forged", "razorpay_signature": "0" * 64},
        format="json",
    )

    assert response.status_code == 400
    payment = FeePayment.objects.get()
    assert payment.state == domain.PAYMENT_FAILED
    statement.refresh_from_db()
    assert statement.is_paid is False


def test_a_success_flag_in_the_request_cannot_mark_it_paid(alice):
    statement = _statement(alice)
    client = _as(alice)
    order = client.post(pay_url(statement)).json()

    client.post(
        f"/api/v1/student/fee-payments/{order['payment']['id']}/verify/",
        {"state": "PAID", "status": "captured", "razorpay_payment_id": "pay_1"},
        format="json",
    )

    assert FeePayment.objects.get().state == domain.PAYMENT_PENDING


def test_a_closed_checkout_is_recorded_and_the_bill_stays_open(alice):
    statement = _statement(alice)
    client = _as(alice)
    order = client.post(pay_url(statement)).json()

    response = client.post(
        f"/api/v1/student/fee-payments/{order['payment']['id']}/fail/",
        {"reason": "Checkout closed"},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["state"] == domain.PAYMENT_FAILED
    assert response.json()["failure_reason"] == "Checkout closed"
    # The student can try again with a fresh order.
    retry = client.post(pay_url(statement)).json()
    assert retry["payment"]["id"] != order["payment"]["id"]


@override_settings(**RAZORPAY)
def test_with_razorpay_a_genuine_checkout_signature_marks_it_paid(alice):
    """The server half of a real Razorpay checkout, without the network.

    Razorpay's checkout hands the browser `razorpay_payment_id` and an
    HMAC-SHA256 signature over `order_id|payment_id` keyed with the account
    secret. Computing that signature here is exactly what Razorpay would do.
    """
    statement = _statement(alice)
    payment = FeePayment.objects.create(
        statement=statement,
        amount=statement.payable_amount,
        provider="RAZORPAY",
        razorpay_order_id="order_feeapi_1",
        is_sandbox=True,
    )
    signature = expected_signature(
        order_id="order_feeapi_1",
        payment_id="pay_feeapi_1",
        secret=RAZORPAY["RAZORPAY_KEY_SECRET"],
    )

    response = _as(alice).post(
        payment_url(payment, "verify"),
        {"razorpay_payment_id": "pay_feeapi_1", "razorpay_signature": signature, "method": "CARD"},
        format="json",
    )

    assert response.status_code == 200, response.content
    assert response.json()["state"] == domain.PAYMENT_PAID
    assert response.json()["method"] == "CARD"


@override_settings(**RAZORPAY)
def test_with_razorpay_the_sandbox_shortcut_does_not_exist(alice):
    statement = _statement(alice)
    payment = FeePayment.objects.create(
        statement=statement,
        amount=statement.payable_amount,
        provider="RAZORPAY",
        razorpay_order_id="order_feeapi_2",
    )

    response = _as(alice).post(payment_url(payment, "demo-complete"))

    assert response.status_code == 400
    assert "checkout" in response.json()["detail"]
    payment.refresh_from_db()
    assert payment.state == domain.PAYMENT_PENDING


# ------------------------------------------------------------------ admin


def test_the_admin_fee_ledger_lists_payments_read_only(alice):
    admin = User.objects.create_user(
        phone="+919840000001", password="x", full_name="Admin", role=domain.ROLE_ADMIN
    )
    client = _as(alice)
    order = client.post(pay_url(_statement(alice))).json()
    client.post(f"/api/v1/student/fee-payments/{order['payment']['id']}/demo-complete/")
    api = APIClient()
    api.force_authenticate(admin)

    rows = api.get("/api/v1/admin/fee-payments/").json()
    paid_only = api.get("/api/v1/admin/fee-payments/?state=PAID").json()
    failed_only = api.get("/api/v1/admin/fee-payments/?state=FAILED").json()

    assert len(rows) == 1
    row = rows[0]
    assert row["student_name"] == "Payer 1"
    assert row["university_id"] == "MUJPAY00001"
    assert row["period_label"] == f"{YEAR}-{MONTH:02d}"
    assert row["state"] == domain.PAYMENT_PAID
    assert "razorpay_signature" not in row and "razorpay_payment_id" not in row
    assert len(paid_only) == 1 and failed_only == []
    assert api.post("/api/v1/admin/fee-payments/", {}).status_code == 405


def test_students_cannot_read_the_admin_fee_ledger(alice):
    assert _as(alice).get("/api/v1/admin/fee-payments/").status_code == 403
