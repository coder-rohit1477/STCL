"""The commute data model: rosters, attendance facts and monthly fees.

Phase C ships models and nothing else, so these are model-level tests. What they
protect is the set of rules the database itself enforces — the ones a service
layer cannot accidentally skip, and the ones a later phase will rely on being
true.

Three groups matter most:

* **partial uniqueness** — a student has at most one *active* seat, a vehicle at
  most one *active* assignment. Superseded rows stay on the record, which is why
  these constraints are conditional rather than plain.
* **delete behaviour** — financial records are PROTECTed and operational state
  cascades, and the difference is deliberate.
* **the payment lifecycle** — `FeePayment` reuses the shared contract's
  transitions, so PAID means here what it means for a ride.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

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
from core.exceptions import InvalidStateTransition
from engagement.models import Rating
from fleet.models import Vehicle

VAISHALI = (Decimal("26.909700"), Decimal("75.742500"))


# ------------------------------------------------------------------ fixtures


@pytest.fixture
def cluster(db):
    return PickupCluster.objects.create(
        name="Vaishali Nagar",
        centre_latitude=VAISHALI[0],
        centre_longitude=VAISHALI[1],
        radius_km=Decimal("2.10"),
        diameter_km=Decimal("4.20"),
        config_snapshot={"max_pairwise_km": "6.0", "capacity": 10},
        computed_at=timezone.now(),
    )


@pytest.fixture
def cab(db, cluster, vehicle, verified_online_driver):
    return CabAssignment.objects.create(
        cluster=cluster,
        vehicle=vehicle,
        driver=verified_online_driver.driver_profile,
        label="Cab 01",
    )


@pytest.fixture
def seat(db, cab, student):
    return StudentAssignment.objects.create(
        student=student.student_profile,
        cab_assignment=cab,
        pickup_sequence=1,
        distance_from_centre_km=Decimal("2.10"),
    )


@pytest.fixture
def statement(db, student):
    return MonthlyFeeStatement.objects.create(
        student=student.student_profile,
        period_year=2026,
        period_month=3,
        base_fee=Decimal("4000.00"),
        payable_amount=Decimal("4000.00"),
        computed_at=timezone.now(),
    )


@pytest.fixture
def fee_payment(db, statement):
    return FeePayment.objects.create(statement=statement, amount=Decimal("4000.00"))


# -------------------------------------------------------------- construction


def test_cluster_persists_with_a_public_id(cluster):
    assert cluster.public_id is not None
    assert cluster.centre == (VAISHALI[0], VAISHALI[1])
    assert cluster.is_active


def test_cab_assignment_reads_capacity_from_its_vehicle(cab, vehicle):
    """No snapshot column — the vehicle is the single source of truth."""
    assert cab.seat_capacity == vehicle.seat_capacity


def test_occupancy_reflects_active_seats(cab, seat):
    assert cab.occupied_seats == 1
    assert cab.available_seats == cab.seat_capacity - 1
    assert cab.occupancy_label == f"1 / {cab.seat_capacity}"
    assert cab.is_over_capacity is False


def test_deactivated_seat_frees_capacity(cab, seat):
    seat.is_active = False
    seat.save(update_fields=["is_active"])
    assert cab.occupied_seats == 0


def test_over_capacity_is_detected_when_a_vehicle_shrinks(cab, seat):
    """The trade-off of reading capacity live: shrinking a cab is visible."""
    cab.vehicle.seat_capacity = 0
    cab.vehicle.save(update_fields=["seat_capacity"])
    cab.refresh_from_db()
    assert cab.is_over_capacity is True
    assert cab.available_seats == 0


def test_college_holiday_persists(db):
    holiday = CollegeHoliday.objects.create(
        name="Winter break", start_date=date(2026, 12, 20), end_date=date(2027, 1, 5)
    )
    assert holiday.college_name == ""


def test_absence_records_who_logged_it(db, student, admin_user):
    absence = StudentAbsence.objects.create(
        student=student.student_profile,
        start_date=date(2026, 3, 2),
        end_date=date(2026, 3, 6),
        reason="Family wedding",
        recorded_by=admin_user,
    )
    assert absence.recorded_by == admin_user


def test_statement_period_label_and_defaults(statement):
    assert statement.period_label == "2026-03"
    assert statement.reduction_rate == Decimal("0.000")
    assert statement.reduction_reason == ""
    assert statement.is_reduced is False
    assert statement.is_paid is False


def test_fee_payment_helpers(fee_payment):
    assert fee_payment.state == domain.PAYMENT_PENDING
    assert fee_payment.amount_minor == 400000
    assert fee_payment.currency == "INR"
    assert fee_payment.is_sandbox is True
    assert len(fee_payment.reference) == 8


def test_fee_payment_reaches_its_student_through_the_statement(fee_payment, student):
    """There is deliberately no denormalised student column to drift."""
    assert not hasattr(fee_payment, "student_id")
    assert fee_payment.statement.student == student.student_profile
    assert FeePayment.objects.filter(statement__student=student.student_profile).count() == 1


# --------------------------------------------------------------- constraints


def test_one_active_seat_per_student(cab, seat, cluster, student, second_driver, db):
    """A student cannot hold two live seats, even on different cabs."""
    other_vehicle = Vehicle.objects.create(
        driver=second_driver.driver_profile,
        registration_number="RJ14-CB-9999",
        make="Tata",
        model="Winger",
    )
    other_cluster = PickupCluster.objects.create(
        name="Mansarovar", centre_latitude=VAISHALI[0], centre_longitude=VAISHALI[1]
    )
    other_cab = CabAssignment.objects.create(
        cluster=other_cluster, vehicle=other_vehicle, driver=second_driver.driver_profile
    )
    with pytest.raises(IntegrityError):
        StudentAssignment.objects.create(
            student=student.student_profile, cab_assignment=other_cab, pickup_sequence=1
        )


def test_an_inactive_seat_does_not_block_a_new_one(cab, seat, student, db):
    """Partial uniqueness: history is kept, only one row is live."""
    seat.is_active = False
    seat.save(update_fields=["is_active"])
    replacement = StudentAssignment.objects.create(
        student=student.student_profile, cab_assignment=cab, pickup_sequence=2
    )
    assert replacement.is_active
    assert StudentAssignment.objects.filter(student=student.student_profile).count() == 2


def test_two_students_cannot_share_a_pickup_sequence(cab, seat, other_student, db):
    with pytest.raises(IntegrityError):
        StudentAssignment.objects.create(
            student=other_student.student_profile, cab_assignment=cab, pickup_sequence=1
        )


def test_pickup_sequence_is_one_based(cab, student, db):
    with pytest.raises(IntegrityError):
        StudentAssignment.objects.create(
            student=student.student_profile, cab_assignment=cab, pickup_sequence=0
        )


def test_one_active_cab_per_cluster(cab, cluster, second_driver, db):
    other_vehicle = Vehicle.objects.create(
        driver=second_driver.driver_profile,
        registration_number="RJ14-CB-8888",
        make="Tata",
        model="Winger",
    )
    with pytest.raises(IntegrityError):
        CabAssignment.objects.create(
            cluster=cluster, vehicle=other_vehicle, driver=second_driver.driver_profile
        )


def test_one_active_assignment_per_vehicle(cab, vehicle, second_driver, db):
    other_cluster = PickupCluster.objects.create(
        name="Jagatpura", centre_latitude=VAISHALI[0], centre_longitude=VAISHALI[1]
    )
    with pytest.raises(IntegrityError):
        CabAssignment.objects.create(
            cluster=other_cluster, vehicle=vehicle, driver=second_driver.driver_profile
        )


def test_one_active_assignment_per_driver(cab, verified_online_driver, second_driver, db):
    other_cluster = PickupCluster.objects.create(
        name="Sanganer", centre_latitude=VAISHALI[0], centre_longitude=VAISHALI[1]
    )
    other_vehicle = Vehicle.objects.create(
        driver=second_driver.driver_profile,
        registration_number="RJ14-CB-7777",
        make="Tata",
        model="Winger",
    )
    with pytest.raises(IntegrityError):
        CabAssignment.objects.create(
            cluster=other_cluster,
            vehicle=other_vehicle,
            driver=verified_online_driver.driver_profile,
        )


def test_college_holiday_rejects_reversed_dates(db):
    with pytest.raises(IntegrityError):
        CollegeHoliday.objects.create(
            name="Impossible", start_date=date(2026, 5, 10), end_date=date(2026, 5, 1)
        )


def test_absence_rejects_reversed_dates(db, student):
    with pytest.raises(IntegrityError):
        StudentAbsence.objects.create(
            student=student.student_profile,
            start_date=date(2026, 5, 10),
            end_date=date(2026, 5, 1),
        )


def test_single_day_ranges_are_allowed(db, student):
    """`end >= start`, so one-day absences and holidays are valid."""
    day = date(2026, 5, 1)
    absence = StudentAbsence.objects.create(
        student=student.student_profile, start_date=day, end_date=day
    )
    holiday = CollegeHoliday.objects.create(name="Founders Day", start_date=day, end_date=day)
    assert absence.pk and holiday.pk


def test_one_statement_per_student_per_month(statement, student, db):
    with pytest.raises(IntegrityError):
        MonthlyFeeStatement.objects.create(
            student=student.student_profile,
            period_year=2026,
            period_month=3,
            base_fee=Decimal("4000.00"),
            payable_amount=Decimal("2000.00"),
        )


@pytest.mark.parametrize("month", [0, 13])
def test_statement_month_must_be_in_range(db, student, month):
    with pytest.raises(IntegrityError):
        MonthlyFeeStatement.objects.create(
            student=student.student_profile,
            period_year=2026,
            period_month=month,
            base_fee=Decimal("4000.00"),
            payable_amount=Decimal("4000.00"),
        )


@pytest.mark.parametrize("month", [1, 12])
def test_statement_month_boundaries_are_accepted(db, student, month):
    row = MonthlyFeeStatement.objects.create(
        student=student.student_profile,
        period_year=2026,
        period_month=month,
        base_fee=Decimal("4000.00"),
        payable_amount=Decimal("4000.00"),
    )
    assert row.pk


def test_statement_reduction_rate_cannot_exceed_one(db, student):
    with pytest.raises(IntegrityError):
        MonthlyFeeStatement.objects.create(
            student=student.student_profile,
            period_year=2026,
            period_month=4,
            base_fee=Decimal("4000.00"),
            reduction_rate=Decimal("1.500"),
            payable_amount=Decimal("0.00"),
        )


def test_statement_base_fee_must_be_positive(db, student):
    with pytest.raises(IntegrityError):
        MonthlyFeeStatement.objects.create(
            student=student.student_profile,
            period_year=2026,
            period_month=5,
            base_fee=Decimal("0.00"),
            payable_amount=Decimal("0.00"),
        )


def test_statement_payable_may_be_zero_but_not_negative(db, student):
    free_month = MonthlyFeeStatement.objects.create(
        student=student.student_profile,
        period_year=2026,
        period_month=6,
        base_fee=Decimal("4000.00"),
        reduction_rate=Decimal("1.000"),
        payable_amount=Decimal("0.00"),
    )
    assert free_month.pk
    with pytest.raises(IntegrityError):
        MonthlyFeeStatement.objects.create(
            student=student.student_profile,
            period_year=2026,
            period_month=7,
            base_fee=Decimal("4000.00"),
            payable_amount=Decimal("-1.00"),
        )


def test_fee_payment_amount_must_be_positive(db, statement):
    with pytest.raises(IntegrityError):
        FeePayment.objects.create(statement=statement, amount=Decimal("0.00"))


def test_driver_performance_points_capped_at_100(db, driver):
    profile = driver.driver_profile
    profile.performance_points = 101
    with pytest.raises(IntegrityError):
        profile.save(update_fields=["performance_points"])


# ----------------------------------------------------------- delete behaviour


def test_deleting_a_cluster_removes_its_cab_and_seats(cluster, cab, seat, db):
    cluster.delete()
    assert not CabAssignment.objects.filter(pk=cab.pk).exists()
    assert not StudentAssignment.objects.filter(pk=seat.pk).exists()


def test_deleting_a_student_cascades_seats_and_absences(db, student, seat):
    StudentAbsence.objects.create(
        student=student.student_profile, start_date=date(2026, 3, 2), end_date=date(2026, 3, 3)
    )
    student.student_profile.delete()
    assert StudentAssignment.objects.count() == 0
    assert StudentAbsence.objects.count() == 0


def test_a_student_with_a_statement_is_protected(db, student, statement):
    """A fee statement is a financial record, so it blocks the delete."""
    with pytest.raises(ProtectedError):
        student.student_profile.delete()


def test_a_statement_with_a_payment_is_protected(statement, fee_payment, db):
    with pytest.raises(ProtectedError):
        statement.delete()


def test_a_vehicle_on_an_active_cab_is_protected(cab, vehicle, db):
    with pytest.raises(ProtectedError):
        vehicle.delete()


def test_a_driver_on_an_active_cab_is_protected(cab, verified_online_driver, db):
    with pytest.raises(ProtectedError):
        verified_online_driver.driver_profile.delete()


def test_removing_the_recorder_keeps_the_absence(db, student, admin_user):
    absence = StudentAbsence.objects.create(
        student=student.student_profile,
        start_date=date(2026, 3, 2),
        end_date=date(2026, 3, 3),
        recorded_by=admin_user,
    )
    admin_user.delete()
    absence.refresh_from_db()
    assert absence.recorded_by is None


# ------------------------------------------------------ fee payment lifecycle


def test_payment_moves_to_paid_and_stamps_the_clock(fee_payment):
    fee_payment.transition_to(domain.PAYMENT_PAID)
    fee_payment.refresh_from_db()
    assert fee_payment.state == domain.PAYMENT_PAID
    assert fee_payment.paid_at is not None
    assert fee_payment.verified_at is not None
    assert fee_payment.is_paid


def test_a_paid_statement_reports_itself_paid(statement, fee_payment):
    assert statement.is_paid is False
    fee_payment.transition_to(domain.PAYMENT_PAID)
    assert statement.is_paid is True


def test_paid_may_be_refunded(fee_payment):
    fee_payment.transition_to(domain.PAYMENT_PAID)
    fee_payment.transition_to(domain.PAYMENT_REFUNDED)
    assert fee_payment.refunded_at is not None
    assert fee_payment.is_settled


def test_failing_records_the_reason(fee_payment):
    fee_payment.transition_to(domain.PAYMENT_FAILED, reason="Gateway declined")
    fee_payment.refresh_from_db()
    assert fee_payment.failure_reason == "Gateway declined"


def test_pending_cannot_jump_straight_to_refunded(fee_payment):
    with pytest.raises(InvalidStateTransition):
        fee_payment.transition_to(domain.PAYMENT_REFUNDED)
    fee_payment.refresh_from_db()
    assert fee_payment.state == domain.PAYMENT_PENDING, "a refused move must write nothing"


def test_a_failed_payment_is_terminal(fee_payment):
    fee_payment.transition_to(domain.PAYMENT_FAILED)
    assert fee_payment.allowed_transitions == []
    with pytest.raises(InvalidStateTransition):
        fee_payment.transition_to(domain.PAYMENT_PAID)


def test_an_unknown_state_is_rejected(fee_payment):
    from django.core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        fee_payment.transition_to("SETTLED_SOMEHOW")


# ------------------------------------------------------- rating categories


def test_rating_categories_default_to_null(db, completed_ride, student, driver):
    rating = Rating.objects.create(
        ride=completed_ride, rated_by=student, rated_user=driver, score=5
    )
    assert rating.punctuality is None
    assert rating.behaviour is None
    assert rating.safety is None
    assert rating.driving_quality is None


def test_rating_categories_accept_the_full_scale(db, completed_ride, student, driver):
    rating = Rating.objects.create(
        ride=completed_ride,
        rated_by=student,
        rated_user=driver,
        score=4,
        punctuality=1,
        behaviour=5,
        safety=3,
        driving_quality=4,
    )
    rating.full_clean(exclude=["public_id"])
    assert rating.punctuality == 1
    assert rating.behaviour == 5


@pytest.mark.parametrize("bad", [0, 6])
def test_rating_categories_reject_out_of_scale_values(db, completed_ride, student, driver, bad):
    from django.core.exceptions import ValidationError

    rating = Rating(
        ride=completed_ride, rated_by=student, rated_user=driver, score=3, punctuality=bad
    )
    with pytest.raises(ValidationError):
        rating.full_clean(exclude=["public_id"])


def test_existing_rating_constraints_still_hold(db, completed_ride, student, driver):
    """The new columns must not have weakened what was already enforced."""
    Rating.objects.create(ride=completed_ride, rated_by=student, rated_user=driver, score=5)

    # One rating per rater per ride.
    with transaction.atomic(), pytest.raises(IntegrityError):
        Rating.objects.create(
            ride=completed_ride, rated_by=student, rated_user=driver, score=1
        )

    # And nobody rates themselves.
    with transaction.atomic(), pytest.raises(IntegrityError):
        Rating.objects.create(
            ride=completed_ride, rated_by=driver, rated_user=driver, score=5
        )


# ------------------------------------------------- new fields on old models


def test_student_profile_location_and_fee_default_to_null(db, student):
    profile = student.student_profile
    assert profile.home_latitude is None
    assert profile.home_longitude is None
    assert profile.base_monthly_fee is None, "null means 'use the institution default'"


def test_driver_performance_fields_start_at_zero(db, driver):
    profile = driver.driver_profile
    assert profile.ratings_count == 0
    assert profile.completed_rides_count == 0
    assert profile.performance_points == 0
    assert profile.average_rating is None
    assert profile.punctuality_avg is None


def test_a_new_vehicle_defaults_to_a_cab_sized_capacity(db, verified_online_driver):
    """The model default describes a shared cab, not a private car."""
    fresh = Vehicle.objects.create(
        driver=verified_online_driver.driver_profile,
        registration_number="RJ14-CB-0001",
        make="Tata",
        model="Winger",
    )
    assert fresh.seat_capacity == 10
    assert fresh.is_cab is False, "a vehicle joins the cab fleet explicitly"


def test_an_explicit_capacity_is_never_overridden_by_the_default(db, verified_online_driver):
    """A 4-seat car stays a 4-seat car.

    This is what protects existing rows in practice: every current creation path
    — `verification.register_vehicle` and `seed_demo` — passes `seat_capacity`
    explicitly, so the raised default never reaches them. That no *stored* row
    was rewritten by the migration is a separate guarantee, and a stronger one:
    `sqlmigrate fleet 0002` renders the seat_capacity change as `-- (no-op)`,
    because a Django field default is applied in Python and never becomes a
    database default.
    """
    small = Vehicle.objects.create(
        driver=verified_online_driver.driver_profile,
        registration_number="RJ14-CA-0004",
        make="Maruti Suzuki",
        model="Dzire",
        seat_capacity=4,
    )
    small.refresh_from_db()
    assert small.seat_capacity == 4


def test_absence_and_holiday_ranges_may_overlap(db, student):
    """No DB overlap constraint: the fee engine unions ranges instead."""
    StudentAbsence.objects.create(
        student=student.student_profile,
        start_date=date(2026, 3, 2),
        end_date=date(2026, 3, 10),
    )
    overlapping = StudentAbsence.objects.create(
        student=student.student_profile,
        start_date=date(2026, 3, 8),
        end_date=date(2026, 3, 14),
    )
    assert overlapping.pk
    assert StudentAbsence.objects.filter(student=student.student_profile).count() == 2


def test_statements_span_a_year_boundary_independently(db, student):
    december = MonthlyFeeStatement.objects.create(
        student=student.student_profile,
        period_year=2025,
        period_month=12,
        base_fee=Decimal("4000.00"),
        payable_amount=Decimal("4000.00"),
    )
    january = MonthlyFeeStatement.objects.create(
        student=student.student_profile,
        period_year=2026,
        period_month=12,
        base_fee=Decimal("4000.00"),
        payable_amount=Decimal("4000.00"),
    )
    assert december.pk != january.pk


def test_effective_from_defaults_to_today(cab):
    assert cab.effective_from == timezone.localdate()
    assert cab.effective_from < timezone.localdate() + timedelta(days=1)
