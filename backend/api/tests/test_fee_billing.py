"""Storing fee statements and settling them.

The rules themselves are covered in `test_fee_engine.py`. What is protected here
is everything around them, and three properties above all:

* **a paid statement is never rewritten** — a recomputation that disagrees with
  a settled bill reports a discrepancy instead of correcting it
* **a statement is settled exactly once** — enforced by a database constraint,
  not a service check, because two racing verifications are precisely the case a
  service check would miss
* **no payment ever quotes a superseded amount** — recomputing to a new figure
  fails any open checkout, naming both amounts
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from accounts.models import DriverProfile, StudentProfile
from commute import billing
from commute.models import (
    CabAssignment,
    CollegeHoliday,
    FeePayment,
    MonthlyFeeStatement,
    PickupCluster,
    StudentAbsence,
    StudentAssignment,
)
from core import domain
from fleet.models import Vehicle
from payments import providers

User = get_user_model()

YEAR, MONTH = 2026, 11
FULL = Decimal("4000.00")
HALF_PAID = Decimal("2000.00")


def span(start_day: int, end_day: int, *, year=YEAR, month=MONTH):
    return date(year, month, start_day), date(year, month, end_day)


# ------------------------------------------------------------------ factories


@pytest.fixture
def cab(db):
    user = User.objects.create_user(
        phone="+919700000001", password="x", full_name="Driver One", role=domain.ROLE_DRIVER
    )
    driver = DriverProfile.objects.create(
        user=user, licence_number="RJ14-F-0001", verification_state="VERIFIED"
    )
    vehicle = Vehicle.objects.create(
        driver=driver,
        registration_number="RJ14-FB-0001",
        make="Tata",
        model="Winger",
        seat_capacity=10,
        is_cab=True,
        verification_state="VERIFIED",
    )
    cluster = PickupCluster.objects.create(
        name="Fee Cluster",
        centre_latitude=Decimal("26.900000"),
        centre_longitude=Decimal("75.750000"),
    )
    return CabAssignment.objects.create(cluster=cluster, vehicle=vehicle, driver=driver)


@pytest.fixture
def make_student(db, cab):
    counter = {"n": 0}

    def _make(*, seated: bool = True, college: str = "MUJ", **profile) -> StudentProfile:
        counter["n"] += 1
        index = counter["n"]
        user = User.objects.create_user(
            phone=f"+9198100{index:05d}",
            password="x",
            full_name=f"Fee Student {index:02d}",
            role=domain.ROLE_STUDENT,
        )
        student = StudentProfile.objects.create(
            user=user,
            university_id=f"MUJFEE{index:05d}",
            college_name=college,
            **profile,
        )
        if seated:
            StudentAssignment.objects.create(
                student=student, cab_assignment=cab, pickup_sequence=index
            )
        return student

    return _make


def statement_of(student) -> MonthlyFeeStatement:
    return MonthlyFeeStatement.objects.get(
        student=student, period_year=YEAR, period_month=MONTH
    )


def pay(statement) -> FeePayment:
    """Settle a statement the way a real checkout would — signature and all."""
    payment = billing.open_fee_payment(statement=statement)
    provider = providers.get_provider()
    gateway_id = "pay_test_0001"
    signature = provider.sign(order_id=payment.razorpay_order_id, payment_id=gateway_id)
    return billing.verify_fee_payment(
        payment_id=payment.pk, gateway_payment_id=gateway_id, signature=signature
    )


# ---------------------------------------------------------------- create/skip


def test_a_run_creates_a_statement(make_student):
    student = make_student()
    result = billing.recompute_month(year=YEAR, month=MONTH)

    assert result.created == 1
    statement = statement_of(student)
    assert statement.payable_amount == FULL
    assert statement.base_fee == FULL
    assert statement.computed_at is not None
    assert statement.breakdown["engine_version"] == "v1"


def test_an_unchanged_rerun_writes_nothing_at_all(make_student):
    """The idempotency guarantee, asserted on the timestamps themselves."""
    make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    before = statement_of(StudentProfile.objects.first())
    computed_at, updated_at = before.computed_at, before.updated_at

    result = billing.recompute_month(year=YEAR, month=MONTH)

    after = statement_of(StudentProfile.objects.first())
    assert result.unchanged == 1
    assert result.created == 0
    assert after.computed_at == computed_at, "computed_at must not churn"
    assert after.updated_at == updated_at, "updated_at must not churn"


def test_repeated_reruns_stay_unchanged(make_student):
    make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    original = statement_of(StudentProfile.objects.first()).updated_at
    for _ in range(4):
        billing.recompute_month(year=YEAR, month=MONTH)
    assert statement_of(StudentProfile.objects.first()).updated_at == original


def test_a_changed_input_updates_the_statement(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    assert statement_of(student).payable_amount == FULL

    StudentAbsence.objects.create(student=student, start_date=span(2, 13)[0],
                                  end_date=span(2, 13)[1])
    result = billing.recompute_month(year=YEAR, month=MONTH)

    assert result.updated == 1
    assert statement_of(student).payable_amount == HALF_PAID
    assert statement_of(student).reduction_reason == "EXTENDED_ABSENCE"


def test_only_one_statement_exists_per_student_per_month(make_student):
    make_student()
    for _ in range(3):
        billing.recompute_month(year=YEAR, month=MONTH)
    assert MonthlyFeeStatement.objects.count() == 1


# ------------------------------------------------------------- rules end-to-end


def test_a_college_holiday_reduces_every_student_at_that_college(make_student):
    make_student(college="MUJ")
    make_student(college="MUJ")
    CollegeHoliday.objects.create(
        name="Winter break", college_name="MUJ",
        start_date=span(1, 20)[0], end_date=span(1, 20)[1],
    )
    billing.recompute_month(year=YEAR, month=MONTH)

    assert list(
        MonthlyFeeStatement.objects.values_list("payable_amount", flat=True)
    ) == [HALF_PAID, HALF_PAID]


def test_a_blank_college_name_applies_everywhere(make_student):
    make_student(college="Some Other College")
    CollegeHoliday.objects.create(
        name="National holiday", college_name="",
        start_date=span(1, 20)[0], end_date=span(1, 20)[1],
    )
    billing.recompute_month(year=YEAR, month=MONTH)
    assert MonthlyFeeStatement.objects.get().payable_amount == HALF_PAID


def test_another_colleges_holiday_does_not_apply(make_student):
    make_student(college="MUJ")
    CollegeHoliday.objects.create(
        name="Other break", college_name="Different University",
        start_date=span(1, 20)[0], end_date=span(1, 20)[1],
    )
    billing.recompute_month(year=YEAR, month=MONTH)
    assert MonthlyFeeStatement.objects.get().payable_amount == FULL


def test_an_inactive_holiday_is_ignored(make_student):
    make_student()
    CollegeHoliday.objects.create(
        name="Cancelled break", start_date=span(1, 20)[0], end_date=span(1, 20)[1],
        is_active=False,
    )
    billing.recompute_month(year=YEAR, month=MONTH)
    assert MonthlyFeeStatement.objects.get().payable_amount == FULL


def test_a_per_student_base_fee_is_used(make_student):
    make_student(base_monthly_fee=Decimal("3000.00"))
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = MonthlyFeeStatement.objects.get()
    assert statement.base_fee == Decimal("3000.00")
    assert statement.breakdown["amounts"]["base_fee_source"] == "STUDENT"


def test_a_per_student_schedule_is_used(make_student):
    make_student(commute_weekdays=["MON", "WED"])
    billing.recompute_month(year=YEAR, month=MONTH)
    breakdown = MonthlyFeeStatement.objects.get().breakdown
    assert breakdown["schedule"]["commute_weekdays"] == ["MON", "WED"]
    assert breakdown["schedule"]["source"] == "STUDENT"


def test_an_empty_schedule_falls_back_to_the_institution_default(make_student):
    student = make_student()
    assert student.commute_weekdays == []
    billing.recompute_month(year=YEAR, month=MONTH)
    breakdown = MonthlyFeeStatement.objects.get().breakdown
    assert breakdown["schedule"]["commute_weekdays"] == ["MON", "TUE", "WED", "THU", "FRI"]
    assert breakdown["schedule"]["source"] == "INSTITUTION_DEFAULT"


# ---------------------------------------------------------------- eligibility


def test_an_unseated_student_is_not_billed_by_default(make_student):
    make_student(seated=True)
    make_student(seated=False)

    result = billing.recompute_month(year=YEAR, month=MONTH)

    assert result.created == 1
    assert result.skipped == 1
    assert result.skipped_students[0].status == billing.NOT_ASSIGNED
    assert MonthlyFeeStatement.objects.count() == 1


def test_unseated_students_are_billed_when_configured(make_student, settings):
    settings.STCL_BILL_UNASSIGNED_STUDENTS = True
    make_student(seated=True)
    make_student(seated=False)

    result = billing.recompute_month(year=YEAR, month=MONTH)

    assert result.created == 2
    assert result.skipped == 0


def test_a_deactivated_seat_stops_the_billing(make_student):
    student = make_student()
    StudentAssignment.objects.update(is_active=False)
    result = billing.recompute_month(year=YEAR, month=MONTH)
    assert result.created == 0
    assert result.skipped == 1
    assert not MonthlyFeeStatement.objects.filter(student=student).exists()


def test_an_inactive_user_is_neither_billed_nor_reported(make_student):
    student = make_student()
    student.user.is_active = False
    student.user.save(update_fields=["is_active"])
    result = billing.recompute_month(year=YEAR, month=MONTH)
    assert result.created == 0
    assert result.skipped == 0


# ------------------------------------------------------------------- locking


def test_a_paid_statement_is_never_rewritten(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)
    pay(statement)
    statement.refresh_from_db()
    assert statement.is_locked

    # The facts change underneath a settled bill.
    StudentAbsence.objects.create(student=student, start_date=span(2, 13)[0],
                                  end_date=span(2, 13)[1])
    result = billing.recompute_month(year=YEAR, month=MONTH)

    statement.refresh_from_db()
    assert statement.payable_amount == FULL, "a paid statement must not be corrected"
    assert result.locked == 1
    assert result.discrepancies == 1
    assert result.updated == 0


def test_a_discrepancy_names_both_amounts(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    pay(statement_of(student))
    StudentAbsence.objects.create(student=student, start_date=span(2, 13)[0],
                                  end_date=span(2, 13)[1])

    outcome = billing.recompute_month(year=YEAR, month=MONTH).outcomes[0]

    assert outcome.status == billing.LOCKED_DISCREPANCY
    assert "4000.00" in outcome.detail and "2000.00" in outcome.detail


def test_a_paid_statement_that_still_agrees_is_simply_locked(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    pay(statement_of(student))

    result = billing.recompute_month(year=YEAR, month=MONTH)

    assert result.locked == 1
    assert result.discrepancies == 0


def test_a_refund_unlocks_the_statement(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)
    payment = pay(statement)
    statement.refresh_from_db()
    assert statement.is_locked

    billing.refund_fee_payment(payment_id=payment.pk)

    statement.refresh_from_db()
    assert statement.is_locked is False, "a refunded bill is owed again"
    StudentAbsence.objects.create(student=student, start_date=span(2, 13)[0],
                                  end_date=span(2, 13)[1])
    result = billing.recompute_month(year=YEAR, month=MONTH)
    assert result.updated == 1
    assert statement_of(student).payable_amount == HALF_PAID


# ------------------------------------------------------- payment constraints


def test_a_statement_can_only_be_paid_once(make_student):
    """Enforced by the database, not by a service check."""
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)
    pay(statement)

    with transaction.atomic(), pytest.raises(IntegrityError):
        FeePayment.objects.create(
            statement=statement, amount=FULL, state=domain.PAYMENT_PAID
        )


def test_failed_and_pending_payments_may_accumulate_freely(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)

    first = billing.open_fee_payment(statement=statement)
    billing.fail_fee_payment(payment_id=first.pk, reason="Abandoned")
    second = billing.open_fee_payment(statement=statement)
    billing.fail_fee_payment(payment_id=second.pk, reason="Declined")
    billing.open_fee_payment(statement=statement)

    assert statement.payments.count() == 3
    assert statement.is_locked is False


def test_a_refund_frees_the_paid_slot(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)
    payment = pay(statement)

    billing.refund_fee_payment(payment_id=payment.pk)
    replacement = pay(statement)

    assert replacement.state == domain.PAYMENT_PAID
    assert statement.payments.filter(state=domain.PAYMENT_PAID).count() == 1


# --------------------------------------------------------- payment lifecycle


def test_a_payment_always_takes_its_amount_from_the_statement(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)

    payment = billing.open_fee_payment(statement=statement)

    assert payment.amount == statement.payable_amount
    assert payment.state == domain.PAYMENT_PENDING
    assert payment.razorpay_order_id


def test_a_paid_statement_refuses_a_new_payment(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)
    pay(statement)

    with pytest.raises(billing.FeePaymentUnavailable):
        billing.open_fee_payment(statement=statement)


def test_a_valid_signature_settles_the_payment(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    payment = pay(statement_of(student))

    assert payment.state == domain.PAYMENT_PAID
    assert payment.paid_at is not None
    assert payment.verified_at is not None


def test_a_forged_signature_is_rejected_and_the_failure_survives(make_student):
    """The rejection must be committed, not rolled back with the exception."""
    from rest_framework.exceptions import ValidationError

    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)
    payment = billing.open_fee_payment(statement=statement)

    with pytest.raises(ValidationError):
        billing.verify_fee_payment(
            payment_id=payment.pk,
            gateway_payment_id="pay_forged",
            signature="not-a-real-signature",
        )

    payment.refresh_from_db()
    assert payment.state == domain.PAYMENT_FAILED
    assert payment.failure_reason
    assert payment.razorpay_signature == "not-a-real-signature", "the attempt is on record"
    assert statement.is_locked is False


def test_a_settled_payment_cannot_be_verified_twice(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    payment = pay(statement_of(student))

    with pytest.raises(billing.FeePaymentUnavailable):
        billing.verify_fee_payment(
            payment_id=payment.pk, gateway_payment_id="pay_again", signature="x"
        )


def test_only_a_paid_payment_can_be_refunded(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    payment = billing.open_fee_payment(statement=statement_of(student))

    with pytest.raises(billing.FeePaymentUnavailable):
        billing.refund_fee_payment(payment_id=payment.pk)


# ----------------------------------------------------- superseded payments


def test_an_open_payment_is_failed_when_the_amount_changes(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)
    payment = billing.open_fee_payment(statement=statement)
    assert payment.amount == FULL

    StudentAbsence.objects.create(student=student, start_date=span(2, 13)[0],
                                  end_date=span(2, 13)[1])
    billing.recompute_month(year=YEAR, month=MONTH)

    payment.refresh_from_db()
    assert payment.state == domain.PAYMENT_FAILED
    assert "Superseded" in payment.failure_reason
    assert "4000.00" in payment.failure_reason
    assert "2000.00" in payment.failure_reason


def test_an_open_payment_survives_a_recompute_that_changes_no_amount(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    payment = billing.open_fee_payment(statement=statement_of(student))

    billing.recompute_month(year=YEAR, month=MONTH)

    payment.refresh_from_db()
    assert payment.state == domain.PAYMENT_PENDING


def test_a_superseded_payment_cannot_then_be_paid(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)
    payment = billing.open_fee_payment(statement=statement)

    StudentAbsence.objects.create(student=student, start_date=span(2, 13)[0],
                                  end_date=span(2, 13)[1])
    billing.recompute_month(year=YEAR, month=MONTH)

    provider = providers.get_provider()
    signature = provider.sign(order_id=payment.razorpay_order_id, payment_id="pay_stale")
    with pytest.raises(billing.FeePaymentUnavailable):
        billing.verify_fee_payment(
            payment_id=payment.pk, gateway_payment_id="pay_stale", signature=signature
        )


# -------------------------------------------------------------- concurrency


def test_a_concurrent_create_cannot_duplicate_a_statement(make_student):
    """The unique constraint is what makes the create path safe, not a check.

    Simulated by writing the row behind the service's back, exactly as a second
    process would between the service's read and its write, then asserting the
    recompute recovers into the update path instead of raising.
    """
    student = make_student()
    result = billing.compute_for(student, year=YEAR, month=MONTH)
    MonthlyFeeStatement.objects.create(
        student=student,
        period_year=YEAR,
        period_month=MONTH,
        base_fee=result.base_fee,
        reduction_rate=result.reduction_rate,
        reduction_reason=result.reduction_reason,
        payable_amount=result.payable_amount,
        breakdown=result.breakdown,
    )

    outcome = billing.recompute_student(student, year=YEAR, month=MONTH)

    assert MonthlyFeeStatement.objects.count() == 1
    assert outcome.status == billing.UNCHANGED


def test_the_unique_constraint_refuses_a_duplicate_statement(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)

    with transaction.atomic(), pytest.raises(IntegrityError):
        MonthlyFeeStatement.objects.create(
            student=student,
            period_year=YEAR,
            period_month=MONTH,
            base_fee=FULL,
            payable_amount=FULL,
        )


# ------------------------------------------------------------------ dry run


def test_a_dry_run_writes_nothing(make_student):
    make_student()
    result = billing.recompute_month(year=YEAR, month=MONTH, dry_run=True)

    assert result.created == 1
    assert MonthlyFeeStatement.objects.count() == 0


def test_a_dry_run_reports_what_would_change(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    StudentAbsence.objects.create(student=student, start_date=span(2, 13)[0],
                                  end_date=span(2, 13)[1])

    result = billing.recompute_month(year=YEAR, month=MONTH, dry_run=True)

    assert result.updated == 1
    assert statement_of(student).payable_amount == FULL, "still untouched"


def test_a_dry_run_detects_a_locked_discrepancy(make_student):
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    pay(statement_of(student))
    StudentAbsence.objects.create(student=student, start_date=span(2, 13)[0],
                                  end_date=span(2, 13)[1])

    result = billing.recompute_month(year=YEAR, month=MONTH, dry_run=True)

    assert result.discrepancies == 1


# ------------------------------------------------------------------ command


def test_the_command_runs_and_reports(make_student):
    from io import StringIO

    from django.core.management import call_command

    make_student()
    make_student(seated=False)

    out = StringIO()
    call_command("recompute_fees", "--year", str(YEAR), "--month", str(MONTH), stdout=out)
    printed = out.getvalue()

    assert "CREATED" in printed
    assert "1 created" in printed
    assert "1 not billed" in printed
    assert MonthlyFeeStatement.objects.count() == 1

    again = StringIO()
    call_command("recompute_fees", "--year", str(YEAR), "--month", str(MONTH), stdout=again)
    assert "1 unchanged" in again.getvalue()


def test_the_command_dry_run_writes_nothing(make_student):
    from io import StringIO

    from django.core.management import call_command

    make_student()
    out = StringIO()
    call_command(
        "recompute_fees", "--year", str(YEAR), "--month", str(MONTH), "--dry-run", stdout=out
    )

    assert "Dry run" in out.getvalue()
    assert MonthlyFeeStatement.objects.count() == 0


def test_an_impossible_month_is_refused(make_student):
    from rest_framework.exceptions import ValidationError

    make_student()
    with pytest.raises(ValidationError):
        billing.recompute_month(year=YEAR, month=13)


# ------------------------------------------------------------- demo reset


def test_demo_reset_clears_statements_and_payments(make_student, settings):
    """`--reset` removes the statements and payments it finds.

    It then *rebuilds* the demonstration dataset, which now includes three
    months of statements — so this asserts the rows it made are gone by
    identity, and that the accounts behind them went too. Counting the table to
    zero would no longer distinguish "the wipe worked" from "the seeder broke".

    No fee payment is seeded: settling a statement has no interface in this
    phase, and the demo dataset does not invent one. That is why the payment
    table is still asserted empty.

    The rebuild is pinned with `--fees-month`. Left to default, the seeder
    bills the three months ending today, so this test's month would be
    re-seeded whenever the real calendar reached it (it did, in December 2026)
    and the "statements for that month are gone" assertion would fail for a
    reason that has nothing to do with the reset.
    """
    from io import StringIO

    from django.core.management import call_command

    from commute.demo import fee_months, shift_month

    rebuild_year, rebuild_month = shift_month(YEAR, MONTH, 6)
    assert (YEAR, MONTH) not in fee_months(rebuild_year, rebuild_month)

    settings.STCL_DEMO_MODE = True
    student = make_student()
    billing.recompute_month(year=YEAR, month=MONTH)
    statement = statement_of(student)
    billing.open_fee_payment(statement=statement)
    assert FeePayment.objects.exists()

    doomed = statement.public_id
    phone = student.user.phone

    call_command(
        "seed_demo",
        "--reset",
        "--fees-month",
        f"{rebuild_year:04d}-{rebuild_month:02d}",
        stdout=StringIO(),
    )

    assert not MonthlyFeeStatement.objects.filter(public_id=doomed).exists()
    assert not StudentProfile.objects.filter(user__phone=phone).exists()
    assert not MonthlyFeeStatement.objects.filter(period_year=YEAR, period_month=MONTH).exists()
    assert FeePayment.objects.count() == 0
    # The rebuild ran: the reset ends on the documented dataset.
    assert MonthlyFeeStatement.objects.exists()
