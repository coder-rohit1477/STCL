"""Storing monthly fee statements, and settling them.

`commute.fees` decides what is owed knowing nothing about the database. This
module is the other half: it reads the rows the rules need, writes the statement,
and runs the payment lifecycle against it.

What is protected here
----------------------
**A paid statement is a financial record and is never rewritten.** If a
recomputation disagrees with a settled bill, that disagreement is *reported* as
a discrepancy for someone to look at — silently correcting an amount a student
has already paid would be the worst thing this module could do.

**A statement is settled exactly once.** The database carries a partial unique
index on `state = PAID`, so two verifications racing each other cannot both
succeed. A service-level check would be the thing that misses precisely that
case.

**A payment never quotes a superseded amount.** If a statement is recomputed
while a checkout is open, the open payment is failed with a reason naming both
figures, rather than left to be paid at a price that no longer applies.

Nothing here duplicates cryptography. Order creation and signature verification
go through `payments.providers`, the same seam the ride and subscription flows
use, so there is one implementation of the HMAC check in the project.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from accounts.models import StudentProfile
from commute import fees
from commute.assignment import canonical_json
from commute.models import (
    CollegeHoliday,
    FeePayment,
    MonthlyFeeStatement,
    StudentAbsence,
    StudentAssignment,
)
from core import domain
from payments import providers

#: What happened to one student's statement during a recompute.
CREATED = "CREATED"
UPDATED = "UPDATED"
UNCHANGED = "UNCHANGED"
LOCKED = "LOCKED"
LOCKED_DISCREPANCY = "LOCKED_DISCREPANCY"

#: Why a student was not billed at all.
NOT_ASSIGNED = "NOT_ASSIGNED"


class FeePaymentUnavailable(ValidationError):
    """The statement cannot take a payment in its current state."""

    default_code = "fee_payment_unavailable"


@dataclass(frozen=True)
class StatementOutcome:
    university_id: str
    status: str
    payable_amount: Decimal | None = None
    detail: str = ""


@dataclass(frozen=True)
class BillingResult:
    year: int
    month: int
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    locked: int = 0
    discrepancies: int = 0
    skipped: int = 0
    outcomes: list[StatementOutcome] = field(default_factory=list)
    skipped_students: list[StatementOutcome] = field(default_factory=list)


# ---------------------------------------------------------------- eligibility


def billable_students():
    """Students who should receive a statement for a month.

    By default only those holding an active cab seat: a fee pays for a service
    being provided, and billing a student the system could not seat would be
    charging for nothing. `STCL_BILL_UNASSIGNED_STUDENTS` flips that policy
    without touching this logic.

    Ordered explicitly so a run's output never depends on how rows come back.
    """
    students = StudentProfile.objects.select_related("user").filter(
        user__is_active=True, user__role=domain.ROLE_STUDENT
    )
    if not settings.STCL_BILL_UNASSIGNED_STUDENTS:
        seated = StudentAssignment.objects.filter(is_active=True).values("student_id")
        students = students.filter(pk__in=seated)
    return students.order_by("university_id")


def unbillable_students():
    """Active students deliberately left out, so a run can report them by name."""
    if settings.STCL_BILL_UNASSIGNED_STUDENTS:
        return StudentProfile.objects.none()
    seated = StudentAssignment.objects.filter(is_active=True).values("student_id")
    return (
        StudentProfile.objects.select_related("user")
        .filter(user__is_active=True, user__role=domain.ROLE_STUDENT)
        .exclude(pk__in=seated)
        .order_by("university_id")
    )


# ---------------------------------------------------------------- gathering


def _resolve_base_fee(student: StudentProfile) -> tuple[Decimal, str]:
    if student.base_monthly_fee is not None:
        return Decimal(student.base_monthly_fee), fees.SOURCE_STUDENT
    return Decimal(str(settings.STCL_BASE_MONTHLY_FEE)), fees.SOURCE_INSTITUTION_DEFAULT


def _resolve_schedule(student: StudentProfile) -> tuple[list[str], str]:
    if student.commute_weekdays:
        return list(student.commute_weekdays), fees.SOURCE_STUDENT
    return list(settings.STCL_COMMUTE_WEEKDAYS), fees.SOURCE_INSTITUTION_DEFAULT


def _holidays_for(student: StudentProfile, *, year: int, month: int):
    """College holidays that apply to this student, ordered.

    A blank `college_name` on the holiday means it applies everywhere; otherwise
    it must match the student's college exactly. The match is case-sensitive,
    which is a real constraint on how colleges are named in the data.

    Only ranges that overlap the month are fetched; clipping happens in the
    calendar layer.
    """
    first, last = date(year, month, 1), _last_day(year, month)
    return (
        CollegeHoliday.objects.filter(is_active=True)
        .filter(start_date__lte=last, end_date__gte=first)
        .filter(college_name__in=["", student.college_name])
        .order_by("start_date", "end_date", "name")
    )


def _absences_for(student: StudentProfile, *, year: int, month: int):
    first, last = date(year, month, 1), _last_day(year, month)
    return (
        StudentAbsence.objects.filter(student=student)
        .filter(start_date__lte=last, end_date__gte=first)
        .order_by("start_date", "end_date")
    )


def _last_day(year: int, month: int) -> date:
    from commute import calendar as fee_calendar

    return fee_calendar.month_bounds(year, month)[1]


def statement_inputs(student: StudentProfile, *, year: int, month: int) -> fees.FeeInputs:
    """Everything the rules need for one student and one month."""
    base_fee, base_source = _resolve_base_fee(student)
    weekdays, schedule_source = _resolve_schedule(student)
    holidays = list(_holidays_for(student, year=year, month=month))
    absences = list(_absences_for(student, year=year, month=month))

    return fees.FeeInputs(
        year=year,
        month=month,
        base_fee=base_fee,
        base_fee_source=base_source,
        commute_weekdays=weekdays,
        schedule_source=schedule_source,
        holiday_ranges=[(h.start_date, h.end_date) for h in holidays],
        holiday_labels=[h.name for h in holidays],
        absence_ranges=[(a.start_date, a.end_date) for a in absences],
        extended_absence_days=int(settings.STCL_FEE_EXTENDED_ABSENCE_DAYS),
        college_holiday_days=int(settings.STCL_FEE_COLLEGE_HOLIDAY_DAYS),
    )


def compute_for(student: StudentProfile, *, year: int, month: int) -> fees.FeeResult:
    """The fee this student owes for this month, calculated but not stored."""
    return fees.compute(statement_inputs(student, year=year, month=month))


# ---------------------------------------------------------------- persistence


def _matches(statement: MonthlyFeeStatement, result: fees.FeeResult) -> bool:
    """Whether a stored statement already says exactly what was recomputed.

    The breakdown is compared through the canonical renderer rather than as a
    dict, so a difference in key order or Decimal scale can never masquerade as
    a real change and trigger a pointless write.
    """
    return (
        statement.base_fee == result.base_fee
        and statement.reduction_rate == result.reduction_rate
        and statement.reduction_reason == result.reduction_reason
        and statement.payable_amount == result.payable_amount
        and canonical_json(statement.breakdown) == canonical_json(result.breakdown)
    )


def _apply(statement: MonthlyFeeStatement, result: fees.FeeResult) -> None:
    statement.base_fee = result.base_fee
    statement.reduction_rate = result.reduction_rate
    statement.reduction_reason = result.reduction_reason
    statement.payable_amount = result.payable_amount
    statement.breakdown = result.breakdown
    statement.engine_version = fees.ENGINE_VERSION
    statement.computed_at = timezone.now()
    statement.save(
        update_fields=[
            "base_fee",
            "reduction_rate",
            "reduction_reason",
            "payable_amount",
            "breakdown",
            "engine_version",
            "computed_at",
            "updated_at",
        ]
    )


def _supersede_open_payments(statement: MonthlyFeeStatement, *, previous: Decimal) -> int:
    """Fail any open payment that was raised against a superseded amount.

    Leaving it open would let a student pay a figure the system no longer
    believes in. PENDING -> FAILED is a legal move in the shared contract, and
    the reason names both amounts so the record explains itself.
    """
    superseded = 0
    open_payments = statement.payments.select_for_update().filter(state=domain.PAYMENT_PENDING)
    for payment in open_payments:
        payment.transition_to(
            domain.PAYMENT_FAILED,
            reason=(
                f"Superseded by a recomputed statement "
                f"(was INR {previous}, now INR {statement.payable_amount})."
            ),
        )
        superseded += 1
    return superseded


def recompute_student(
    student: StudentProfile, *, year: int, month: int, dry_run: bool = False
) -> StatementOutcome:
    """Create, update or leave alone one student's statement for one month.

    Row-locked for the whole decision, so two concurrent recomputes serialise
    rather than racing each other into a lost update. A first-ever statement is
    protected differently — by the `unique(student, year, month)` constraint,
    which is what makes two concurrent creations impossible rather than merely
    unlikely.
    """
    result = compute_for(student, year=year, month=month)

    if dry_run:
        existing = MonthlyFeeStatement.objects.filter(
            student=student, period_year=year, period_month=month
        ).first()
        if existing is None:
            status = CREATED
        elif existing.is_locked:
            status = LOCKED if _matches(existing, result) else LOCKED_DISCREPANCY
        elif _matches(existing, result):
            status = UNCHANGED
        else:
            status = UPDATED
        return StatementOutcome(
            university_id=student.university_id,
            status=status,
            payable_amount=result.payable_amount,
        )

    with transaction.atomic():
        statement = (
            MonthlyFeeStatement.objects.select_for_update()
            .filter(student=student, period_year=year, period_month=month)
            .first()
        )

        if statement is None:
            try:
                with transaction.atomic():
                    MonthlyFeeStatement.objects.create(
                        student=student,
                        period_year=year,
                        period_month=month,
                        base_fee=result.base_fee,
                        reduction_rate=result.reduction_rate,
                        reduction_reason=result.reduction_reason,
                        payable_amount=result.payable_amount,
                        breakdown=result.breakdown,
                        engine_version=fees.ENGINE_VERSION,
                        computed_at=timezone.now(),
                    )
            except IntegrityError:
                # Another recompute created it between the read and the write.
                # The unique constraint is what makes that safe; recover by
                # treating this as the update path rather than failing the run.
                statement = (
                    MonthlyFeeStatement.objects.select_for_update()
                    .filter(student=student, period_year=year, period_month=month)
                    .get()
                )
            else:
                return StatementOutcome(
                    university_id=student.university_id,
                    status=CREATED,
                    payable_amount=result.payable_amount,
                )

        if statement.is_locked:
            if _matches(statement, result):
                return StatementOutcome(
                    university_id=student.university_id,
                    status=LOCKED,
                    payable_amount=statement.payable_amount,
                )
            return StatementOutcome(
                university_id=student.university_id,
                status=LOCKED_DISCREPANCY,
                payable_amount=statement.payable_amount,
                detail=(
                    f"paid at INR {statement.payable_amount}, "
                    f"now calculates to INR {result.payable_amount}"
                ),
            )

        if _matches(statement, result):
            # Nothing is written at all — not computed_at, not updated_at.
            return StatementOutcome(
                university_id=student.university_id,
                status=UNCHANGED,
                payable_amount=statement.payable_amount,
            )

        previous = statement.payable_amount
        _apply(statement, result)
        detail = ""
        if previous != statement.payable_amount:
            superseded = _supersede_open_payments(statement, previous=previous)
            if superseded:
                detail = f"{superseded} open payment(s) superseded"
        return StatementOutcome(
            university_id=student.university_id,
            status=UPDATED,
            payable_amount=result.payable_amount,
            detail=detail,
        )


def recompute_month(*, year: int, month: int, dry_run: bool = False) -> BillingResult:
    """Produce every billable student's statement for a month.

    Idempotent: a rerun over unchanged data writes nothing, so `computed_at` and
    `updated_at` do not move. Each student is handled in its own transaction, so
    one locked statement cannot roll back the rest of the run.
    """
    if not 1 <= month <= 12:
        raise ValidationError({"month": "Month must be between 1 and 12."})

    outcomes = [
        recompute_student(student, year=year, month=month, dry_run=dry_run)
        for student in billable_students()
    ]
    skipped = [
        StatementOutcome(
            university_id=student.university_id,
            status=NOT_ASSIGNED,
            detail="no active cab seat",
        )
        for student in unbillable_students()
    ]

    tally = dict.fromkeys((CREATED, UPDATED, UNCHANGED, LOCKED, LOCKED_DISCREPANCY), 0)
    for outcome in outcomes:
        tally[outcome.status] += 1

    return BillingResult(
        year=year,
        month=month,
        created=tally[CREATED],
        updated=tally[UPDATED],
        unchanged=tally[UNCHANGED],
        locked=tally[LOCKED] + tally[LOCKED_DISCREPANCY],
        discrepancies=tally[LOCKED_DISCREPANCY],
        skipped=len(skipped),
        outcomes=outcomes,
        skipped_students=skipped,
    )


# ---------------------------------------------------------------- payments


def _locked_statement(statement_id: int) -> MonthlyFeeStatement:
    return MonthlyFeeStatement.objects.select_for_update().get(pk=statement_id)


@transaction.atomic
def open_fee_payment(
    *, statement: MonthlyFeeStatement, method: str = domain.PAYMENT_METHOD_UPI
) -> FeePayment:
    """Start a checkout for a statement.

    The amount comes from the statement and nowhere else — a client never says
    what it owes. A settled statement refuses a new payment outright.
    """
    locked = _locked_statement(statement.pk)
    if locked.is_locked:
        raise FeePaymentUnavailable("This statement has already been paid.")

    provider = providers.get_provider()

    # A second click, a retry after a dropped connection, or a reload mid-
    # checkout resumes the order already open instead of stacking another.
    # Only one with the current amount and provider: a recomputed bill or a
    # switched gateway needs a fresh order.
    open_order = (
        locked.payments.filter(
            state=domain.PAYMENT_PENDING,
            amount=locked.payable_amount,
            provider=provider.name,
        )
        .order_by("-created_at")
        .first()
    )
    if open_order is not None:
        return open_order

    order = provider.create_order(
        amount=locked.payable_amount,
        currency="INR",
        receipt=f"fee-{str(locked.public_id)[:8]}",
    )
    return FeePayment.objects.create(
        statement=locked,
        amount=locked.payable_amount,
        currency=order.currency,
        method=method,
        state=domain.PAYMENT_PENDING,
        provider=order.provider,
        razorpay_order_id=order.order_id,
        is_sandbox=order.is_sandbox,
    )


def verify_fee_payment(
    *,
    payment_id: int,
    gateway_payment_id: str,
    signature: str,
    method: str | None = None,
) -> FeePayment:
    """Check a gateway result server-side and only then mark it paid.

    A client asserting success is not enough — it must present a signature that
    verifies against the provider's secret.

    The transaction shape is copied from `payments.services.verify_payment` for
    the same reason it exists there: a rejection is **committed** before the
    exception reporting it is raised. Recording the failure inside the block
    that raises would roll it back, leaving the payment stuck at PENDING with no
    trace that anything was attempted.
    """
    rejection: str | None = None

    with transaction.atomic():
        payment = (
            FeePayment.objects.select_for_update().select_related("statement").get(pk=payment_id)
        )

        if payment.state != domain.PAYMENT_PENDING:
            raise FeePaymentUnavailable(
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
        else:
            if method:
                payment.method = method
            payment.save(update_fields=["razorpay_payment_id", "razorpay_signature", "method"])
            payment.transition_to(domain.PAYMENT_PAID)

    if rejection is not None:
        raise ValidationError({"signature": rejection})

    return payment


@transaction.atomic
def fail_fee_payment(*, payment_id: int, reason: str = "") -> FeePayment:
    """Record that a checkout was abandoned or refused."""
    payment = FeePayment.objects.select_for_update().get(pk=payment_id)
    if payment.state != domain.PAYMENT_PENDING:
        raise FeePaymentUnavailable(f"This payment is already {payment.state.lower()}.")
    payment.transition_to(domain.PAYMENT_FAILED, reason=reason)
    return payment


@transaction.atomic
def refund_fee_payment(*, payment_id: int) -> FeePayment:
    """Refund a settled payment, which reopens the statement it settled."""
    payment = FeePayment.objects.select_for_update().get(pk=payment_id)
    if payment.state != domain.PAYMENT_PAID:
        raise FeePaymentUnavailable("Only a paid fee payment can be refunded.")
    payment.transition_to(domain.PAYMENT_REFUNDED)
    return payment


def statement_for(student: StudentProfile, *, year: int, month: int) -> MonthlyFeeStatement:
    """One student's statement, or 404 if it has not been produced."""
    statement = MonthlyFeeStatement.objects.filter(
        student=student, period_year=year, period_month=month
    ).first()
    if statement is None:
        raise NotFound("No statement for that month.")
    return statement
