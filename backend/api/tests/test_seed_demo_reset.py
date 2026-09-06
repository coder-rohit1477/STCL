"""`seed_demo --reset` must always rebuild the same clean demonstration state.

The bug this file guards: approving the pending driver is a **one-way** move,
because VERIFIED is terminal in the shared contract. `--reset` wiped the
activity rows but left that approval standing, so once the Admin -> Driver
Verification walkthrough had been rehearsed the dataset held no driver awaiting
review — the demo step could not be repeated, and `verify_phase6` failed on
"a driver awaits verification".

The distinction these tests pin down:

* an **ordinary** `seed_demo` run still never undoes a real approval
* an explicit **`--reset`** always restores the documented clean state

The verification rules themselves are unchanged, and the last test in this file
asserts that: PENDING -> VERIFIED through the admin, VERIFIED terminal, approval
does not put a driver online, REJECTED -> resubmit -> PENDING, and no
self-verification.
"""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command

from accounts import verification
from accounts.models import DriverProfile
from core import domain

PENDING_DRIVER_PHONE = "+919000000606"
REJECTED_DRIVER_PHONE = "+919000000707"
VERIFIED_DRIVER_PHONE = "+919000000202"
ADMIN_PHONE = "+919000000303"


def _profile(phone: str = PENDING_DRIVER_PHONE) -> DriverProfile:
    return DriverProfile.objects.get(user__phone=phone)


def _seed(*args) -> str:
    """Run seed_demo with `args`, returning what it printed."""
    out = StringIO()
    call_command("seed_demo", *args, stdout=out)
    return out.getvalue()


@pytest.fixture
def seeded(db, settings):
    """A freshly reset demo dataset, the state `make demo-reset` produces."""
    settings.STCL_DEMO_MODE = True
    return _seed("--reset")


# ------------------------------------------------------------------ the bug


def test_1_fresh_reset_creates_the_pending_driver(seeded):
    """A clean demo state always contains a driver awaiting verification."""
    profile = _profile()
    assert profile.verification_state == domain.VERIFICATION_PENDING
    assert profile.is_online is False
    # The admin has something to review, not an empty document set.
    assert profile.has_submitted_documents
    assert profile.licence_number
    assert profile.identity_number


def test_2_approval_through_the_service_verifies_the_driver(seeded, django_user_model):
    """The demo step itself: an admin approves, and the driver becomes VERIFIED."""
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)

    verification.approve(public_id=_profile().public_id, actor=admin)

    profile = _profile()
    assert profile.verification_state == domain.VERIFICATION_VERIFIED
    # Approval grants eligibility, never availability.
    assert profile.is_online is False


def test_3_reset_restores_the_driver_after_an_approval(seeded, django_user_model):
    """The regression: --reset must undo a rehearsed approval."""
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)
    verification.approve(public_id=_profile().public_id, actor=admin)
    assert _profile().verification_state == domain.VERIFICATION_VERIFIED

    _seed("--reset")

    profile = _profile()
    assert profile.verification_state == domain.VERIFICATION_PENDING
    assert profile.is_online is False
    assert profile.has_submitted_documents
    # The approval's audit trail is cleared too, not just the state.
    assert profile.verified_at is None
    assert profile.verified_by is None


def test_4_reset_is_idempotent(seeded, django_user_model):
    """Running --reset repeatedly keeps producing the same clean state."""
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)
    verification.approve(public_id=_profile().public_id, actor=admin)

    for _ in range(3):
        _seed("--reset")
        profile = _profile()
        assert profile.verification_state == domain.VERIFICATION_PENDING
        assert profile.is_online is False


def test_5_printed_status_matches_the_database(seeded, django_user_model):
    """The seeder must never caption a driver's state inaccurately.

    It once printed "VERIFIED, awaiting admin review" — a line that contradicts
    itself and would mislead anyone reading the demo output.
    """
    assert "Rahul Verma — PENDING, awaiting admin review" in seeded
    assert _profile().verification_state == domain.VERIFICATION_PENDING

    admin = django_user_model.objects.get(phone=ADMIN_PHONE)
    verification.approve(public_id=_profile().public_id, actor=admin)
    printed = _seed()

    assert _profile().verification_state == domain.VERIFICATION_VERIFIED
    assert "Rahul Verma — VERIFIED" in printed
    assert "VERIFIED, awaiting admin review" not in printed
    assert "awaiting admin review" not in printed


# --------------------------------------------- the distinction being preserved


def test_an_ordinary_seed_run_never_undoes_an_approval(seeded, django_user_model):
    """Only the explicit --reset path restores the fixture.

    A plain re-run is a top-up, not a rebuild: it must leave a real approval
    alone, which is the behaviour `_pending_driver` was written to protect.
    """
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)
    verification.approve(public_id=_profile().public_id, actor=admin)

    _seed()
    assert _profile().verification_state == domain.VERIFICATION_VERIFIED

    _seed("--accounts-only")
    assert _profile().verification_state == domain.VERIFICATION_VERIFIED

    _seed("--reset")
    assert _profile().verification_state == domain.VERIFICATION_PENDING


def test_reset_leaves_the_other_demo_drivers_at_their_documented_states(seeded):
    """The clean state has one driver of each kind, however often it is rebuilt."""
    _seed("--reset")

    assert _profile(VERIFIED_DRIVER_PHONE).verification_state == domain.VERIFICATION_VERIFIED
    assert _profile(VERIFIED_DRIVER_PHONE).is_online is True
    assert _profile(REJECTED_DRIVER_PHONE).verification_state == domain.VERIFICATION_REJECTED
    assert _profile().verification_state == domain.VERIFICATION_PENDING


# ------------------------------------- the verification rules are NOT relaxed


def test_reset_does_not_weaken_any_verification_rule(seeded, django_user_model):
    """The fix is fixture teardown only — the business rules still hold."""
    admin = django_user_model.objects.get(phone=ADMIN_PHONE)

    # PENDING -> VERIFIED works through the admin.
    verification.approve(public_id=_profile().public_id, actor=admin)
    assert _profile().verification_state == domain.VERIFICATION_VERIFIED

    # VERIFIED is still terminal: a driver cannot swap approved documents...
    with pytest.raises(verification.VerificationUnavailable):
        verification.submit_documents(driver=_profile(), licence_number="RJ14-2026-9999")

    # ...and cannot be rejected out of it either.
    with pytest.raises(verification.VerificationUnavailable):
        verification.reject(
            public_id=_profile().public_id, actor=admin, reason="should not be possible"
        )

    # REJECTED -> resubmit -> PENDING still works, and stays offline.
    rejected = _profile(REJECTED_DRIVER_PHONE)
    assert rejected.verification_state == domain.VERIFICATION_REJECTED
    verification.submit_documents(
        driver=rejected,
        licence_number="RJ14-2026-0707C",
        identity_number="AADHAAR-XXXX-0707C",
    )
    resubmitted = _profile(REJECTED_DRIVER_PHONE)
    assert resubmitted.verification_state == domain.VERIFICATION_PENDING
    assert resubmitted.is_online is False


def test_a_driver_cannot_self_verify_through_the_api(seeded, api, django_user_model):
    """The submission serializer has no field that could set a state."""
    driver_user = django_user_model.objects.get(phone=PENDING_DRIVER_PHONE)

    response = api.login_as(driver_user).post(
        "/api/v1/driver/documents/",
        {
            "licence_number": "RJ14-2026-0606",
            "verification_state": domain.VERIFICATION_VERIFIED,
            "is_verified": True,
        },
    )

    assert response.status_code == 200, response.content
    assert _profile().verification_state == domain.VERIFICATION_PENDING


# ------------------------------------------------------------ commute rows


def test_reset_clears_commute_rows_and_their_protected_parents(seeded, db):
    """`--reset` must survive the commute tables, several of which are PROTECTed.

    The failure this guards is specific, and would only surface once the demo
    dataset grows: `MonthlyFeeStatement.student` and `FeePayment.statement` are
    PROTECTed because they are financial records, and `CabAssignment.vehicle`
    and `.driver` are PROTECTed so a roster cannot vanish with the account
    behind it. Deleting a stray account cascades
    User -> DriverProfile -> Vehicle, which walks straight into those
    constraints unless the commute rows are deleted first.

    So this builds one row in every commute table, hangs the roster off a
    *stray* (non-demo) driver — the kind `--reset` removes — and asserts the
    reset still completes and leaves the documented demo state intact.

    What it asserts is that **these** rows are gone, by identity, rather than
    that the tables are empty. `--reset` wipes and then rebuilds: the roster,
    holiday, absences and statements that follow it belong to the seeded
    fixture, and counting to zero would only prove the seeder had stopped
    working.
    """
    from datetime import date
    from decimal import Decimal

    from django.contrib.auth import get_user_model

    from accounts.models import DriverProfile, StudentProfile
    from commute.models import (
        CabAssignment,
        CollegeHoliday,
        FeePayment,
        MonthlyFeeStatement,
        PickupCluster,
        StudentAbsence,
        StudentAssignment,
    )
    from fleet.models import Vehicle

    user_model = get_user_model()
    student = StudentProfile.objects.first()

    stray_user = user_model.objects.create_user(
        phone="+919000009999", password="x", full_name="Stray Driver", role=domain.ROLE_DRIVER
    )
    stray_driver = DriverProfile.objects.create(user=stray_user, licence_number="RJ14-STRAY-01")
    stray_vehicle = Vehicle.objects.create(
        driver=stray_driver, registration_number="RJ14-ST-0001", make="Tata", model="Winger"
    )

    cluster = PickupCluster.objects.create(
        name="Vaishali Nagar",
        centre_latitude=Decimal("26.909700"),
        centre_longitude=Decimal("75.742500"),
    )
    cab = CabAssignment.objects.create(
        cluster=cluster, vehicle=stray_vehicle, driver=stray_driver
    )
    StudentAssignment.objects.create(student=student, cab_assignment=cab, pickup_sequence=1)
    statement = MonthlyFeeStatement.objects.create(
        student=student,
        period_year=2026,
        period_month=9,
        base_fee=Decimal("4000.00"),
        payable_amount=Decimal("4000.00"),
    )
    FeePayment.objects.create(statement=statement, amount=Decimal("4000.00"))
    StudentAbsence.objects.create(
        student=student, start_date=date(2026, 9, 1), end_date=date(2026, 9, 5)
    )
    CollegeHoliday.objects.create(
        name="Diwali", start_date=date(2026, 11, 5), end_date=date(2026, 11, 20)
    )

    stray_rows = {
        PickupCluster: cluster.public_id,
        CabAssignment: cab.public_id,
        MonthlyFeeStatement: statement.public_id,
    }

    _seed("--reset")

    for model, public_id in stray_rows.items():
        assert not model.objects.filter(public_id=public_id).exists(), (
            f"a hand-made {model.__name__} survived --reset"
        )
    assert not CollegeHoliday.objects.filter(name="Diwali").exists()
    assert not StudentAbsence.objects.filter(end_date=date(2026, 9, 5)).exists()
    assert not Vehicle.objects.filter(registration_number="RJ14-ST-0001").exists()
    assert not user_model.objects.filter(phone="+919000009999").exists()

    # Nothing seeds a fee payment: settling a statement has no interface, and a
    # demo dataset does not invent one. See docs/MENTOR_DEMO.md.
    assert FeePayment.objects.count() == 0

    # And the rebuild happened: the reset ends on the documented dataset, not on
    # empty tables.
    assert PickupCluster.objects.exists()
    assert StudentAssignment.objects.exists()
    assert MonthlyFeeStatement.objects.exists()
    assert _profile().verification_state == domain.VERIFICATION_PENDING


# ------------------------------------------------- driver standing after reset
#
# The second demo blocker. `_wipe_activity` deletes rides, which cascades their
# ratings away, but `average_rating`, `ratings_count`, the four category
# averages and `performance_points` are columns on `DriverProfile` that no
# delete can reach. A reset therefore left a driver claiming a rating that no
# longer existed — `ratings_count: 1` beside a score distribution of all zeros,
# on the one screen the driver demonstration opens.


def _drivers():
    from accounts.models import DriverProfile

    return list(DriverProfile.objects.select_related("user"))


def test_every_driver_standing_agrees_with_the_ratings_behind_it(seeded):
    """No driver may claim a rating the database cannot show."""
    from engagement.models import Rating

    for driver in _drivers():
        ratings = Rating.objects.filter(rated_user=driver.user)
        assert driver.ratings_count == ratings.count(), (
            f"{driver.user.full_name} claims {driver.ratings_count} ratings, "
            f"the database holds {ratings.count()}"
        )
        if not ratings.exists():
            assert driver.average_rating is None
        else:
            assert driver.average_rating is not None


def test_the_seeded_totals_add_up(seeded):
    """Every rating belongs to exactly one driver's count."""
    from engagement.models import Rating

    assert sum(driver.ratings_count for driver in _drivers()) == Rating.objects.count()


def test_an_unrated_driver_carries_the_unrated_representation(seeded):
    """Unrated is not badly rated, and must never be shown as zero stars.

    `average_rating` and every category stay **null**; only `ratings_count` and
    `performance_points` are zero, because those columns cannot be null. The
    pair is what makes the state unambiguous to a client.
    """
    unrated = [driver for driver in _drivers() if driver.ratings_count == 0]
    assert unrated, "the fixture must leave at least one driver unrated"

    for driver in unrated:
        assert driver.average_rating is None
        assert driver.punctuality_avg is None
        assert driver.behaviour_avg is None
        assert driver.safety_avg is None
        assert driver.driving_avg is None
        assert driver.performance_points == 0


def test_reset_clears_a_standing_whose_ratings_are_gone(seeded, django_user_model):
    """The regression itself.

    Rate a ride, confirm the standing moved, then reset. The rides go, their
    ratings go with them, and the profile must follow — not keep pointing at
    ratings that no longer exist.

    Without `_reconcile_driver_performance` this fails on the first assertion
    after the reset, exactly as the shipped dataset did.
    """
    from accounts.models import DriverProfile
    from engagement import ratings as rating_service
    from engagement.models import Rating
    from rides.models import Ride

    driver = DriverProfile.objects.get(user__phone=VERIFIED_DRIVER_PHONE)
    ride = Ride.objects.filter(driver=driver, state=domain.RIDE_COMPLETED).first()
    assert ride is not None

    # Clear the seeded ratings for this ride so there is a clean one to submit.
    Rating.objects.filter(ride=ride).delete()
    rating_service.recompute_driver_performance(driver)

    rating_service.submit_rating(
        student=ride.student,
        rater=ride.student.user,
        public_id=ride.public_id,
        score=1,
        punctuality=1,
    )
    driver.refresh_from_db()
    assert driver.ratings_count >= 1

    _seed("--reset")

    driver = DriverProfile.objects.get(user__phone=VERIFIED_DRIVER_PHONE)
    assert driver.ratings_count == Rating.objects.filter(rated_user=driver.user).count()
    assert driver.performance_points == rating_service.points_for(driver.average_rating)


def test_accounts_only_also_reconciles_standings(seeded):
    """The reconciliation is not conditional on a full seed.

    `--accounts-only` wipes the activity and seeds none back, so every driver
    must come out unrated rather than carrying a figure from the run before.
    """
    from accounts.models import DriverProfile
    from engagement.models import Rating

    _seed("--reset", "--accounts-only")

    assert Rating.objects.count() == 0
    for driver in DriverProfile.objects.all():
        assert driver.ratings_count == 0
        assert driver.average_rating is None
        assert driver.performance_points == 0
        assert driver.completed_rides_count == 0


# ------------------------------------------------------ the fleet fixture
#
# The roster only comes out as documented if the fleet does. These pin the
# assumptions the dataset design rests on, so a change to a capacity or a flag
# fails here rather than silently reshaping the demonstration.


def test_the_cab_fleet_is_exactly_as_specified(seeded):
    """Six verified cabs, the documented capacities, all in the shared fleet."""
    from commute import demo
    from fleet.models import Vehicle

    for spec in demo.CAB_DRIVERS:
        vehicle = Vehicle.objects.get(registration_number=spec.registration_number)
        assert vehicle.is_cab is True
        assert vehicle.is_active is True
        assert vehicle.seat_capacity == spec.seat_capacity
        assert vehicle.verification_state == domain.VERIFICATION_VERIFIED
        assert vehicle.driver.user.phone == spec.phone
        assert vehicle.driver.verification_state == domain.VERIFICATION_VERIFIED

    assert sorted(v.seat_capacity for v in Vehicle.objects.filter(is_cab=True)) == [
        6,
        7,
        7,
        8,
        10,
        12,
    ]


def test_the_ride_demo_driver_is_not_a_commute_cab(seeded):
    """David Kumar's own car must stay out of the shared fleet.

    A four-seat Dzire flagged `is_cab` would add a seventh cab, seat the student
    the demonstration means to leave unassigned, and quietly delete the
    `NO_VEHICLE_WITH_SUFFICIENT_CAPACITY` case from the run report. `_vehicle`
    converges the flag for exactly that reason.
    """
    from fleet.models import Vehicle

    dzire = Vehicle.objects.get(registration_number="RJ14-CA-2026")
    assert dzire.is_cab is False
    assert dzire.seat_capacity == 4
    assert dzire.driver.user.phone == VERIFIED_DRIVER_PHONE


def test_the_named_demo_identities_survive_the_commute_seeding(seeded):
    """Sarah, Priya and Arjun are *placed*, never re-created.

    The whole ride, payment, guardian, SOS and complaint demonstration hangs off
    Sarah's account. Seeding the commute roster must give her a seat and leave
    everything else about her alone.
    """
    from accounts.models import StudentProfile
    from commute.models import StudentAssignment
    from payments.models import Payment
    from rides.models import Ride

    sarah = StudentProfile.objects.get(university_id="MUJ2427010101")
    assert sarah.user.phone == "+919000000101"
    assert sarah.user.full_name == "Sarah Sharma"
    assert sarah.home_address == "Vaishali Nagar, Jaipur"
    assert sarah.home_latitude is not None and sarah.home_longitude is not None

    # Her demo still exists: three completed, one cancelled, one under way.
    # The open request belongs to Priya, so it is not counted here.
    assert Ride.objects.filter(student=sarah).count() >= 5
    assert Ride.objects.filter(student=sarah, state=domain.RIDE_IN_PROGRESS).exists()
    assert Ride.objects.filter(student=sarah, state=domain.RIDE_CANCELLED).exists()
    assert Payment.objects.filter(ride__student=sarah).exists()
    assert sarah.guardians.filter(authorised_at__isnull=False).exists()

    # And she is on a cab, so the portal she signs into is not empty.
    assert StudentAssignment.objects.filter(student=sarah, is_active=True).exists()

    for university_id, phone in (
        ("MUJ2427010808", "+919000000808"),
        ("MUJ2427010909", "+919000000909"),
    ):
        profile = StudentProfile.objects.get(university_id=university_id)
        assert profile.user.phone == phone
        assert StudentAssignment.objects.filter(student=profile, is_active=True).exists()


def test_the_roster_is_the_documented_size(seeded):
    """46 students, 9 drivers, 6 cabs, 44 seated, 2 left out — with reasons."""
    from accounts.models import DriverProfile, StudentProfile
    from commute.models import CabAssignment, ClusteringRun, StudentAssignment

    assert StudentProfile.objects.count() == 46
    assert DriverProfile.objects.count() == 9
    assert CabAssignment.objects.filter(is_active=True).count() == 6
    assert StudentAssignment.objects.filter(is_active=True).count() == 44

    run = ClusteringRun.objects.order_by("-computed_at", "-pk").first()
    assert run.students_considered == 46
    assert run.students_assigned == 44
    assert {row["reason"] for row in run.unassigned} == {
        "NO_COORDINATES",
        "NO_VEHICLE_WITH_SUFFICIENT_CAPACITY",
    }


# ------------------------------------------------------- roster invariants
#
# These deliberately re-derive everything from the students' own coordinates
# rather than reading the figures the algorithm stored. If the roster and its
# own description ever disagreed, reading the stored number would hide it.


def test_the_seeded_roster_passes_its_own_verification(seeded):
    from commute import assignment

    assert assignment.verify() == []


def test_no_cab_is_over_capacity(seeded):
    from commute.models import CabAssignment

    for cab in CabAssignment.objects.filter(is_active=True).select_related("vehicle"):
        seats = cab.student_assignments.filter(is_active=True).count()
        assert seats <= cab.vehicle.seat_capacity, (
            f"{cab.label} seats {seats} in {cab.vehicle.seat_capacity}"
        )
        assert cab.is_over_capacity is False


def test_no_group_is_wider_than_the_configured_maximum(seeded, settings):
    """The 6 km rule, recomputed from scratch.

    `geo.max_pairwise_km` over the members' actual home coordinates — not
    `cluster.diameter_km`, which is what the algorithm *said*. The stored figure
    is checked against it separately, so a disagreement is caught rather than
    averaged away.
    """
    from commute.models import PickupCluster
    from core import geo

    limit = settings.STCL_CLUSTER_MAX_PAIRWISE_KM
    for cluster in PickupCluster.objects.all():
        cab = cluster.cab_assignments.filter(is_active=True).first()
        seats = cab.student_assignments.filter(is_active=True).select_related("student")
        points = [(s.student.home_latitude, s.student.home_longitude) for s in seats]
        widest = geo.max_pairwise_km(points)
        assert widest <= limit, f"{cluster.name} is {widest} km across, limit {limit}"
        assert widest == cluster.diameter_km


def test_the_widest_group_is_wide_enough_to_be_worth_showing(seeded):
    """A rule that never has to decide anything demonstrates nothing.

    One neighbourhood is deliberately spread, so the number on screen is a real
    measurement against a real limit rather than a rounding artefact.
    """
    from decimal import Decimal

    from commute.models import PickupCluster

    widest = max(cluster.diameter_km for cluster in PickupCluster.objects.all())
    assert widest > Decimal("3.00")


def test_no_student_holds_two_seats(seeded):
    from django.db.models import Count

    from commute.models import StudentAssignment

    duplicated = (
        StudentAssignment.objects.filter(is_active=True)
        .values("student_id")
        .annotate(seats=Count("pk"))
        .filter(seats__gt=1)
    )
    assert list(duplicated) == []


def test_one_cluster_one_cab_one_driver(seeded):
    from commute.models import CabAssignment

    cabs = list(CabAssignment.objects.filter(is_active=True))
    assert len({cab.cluster_id for cab in cabs}) == len(cabs)
    assert len({cab.vehicle_id for cab in cabs}) == len(cabs)
    assert len({cab.driver_id for cab in cabs}) == len(cabs)


def test_pickup_sequences_are_one_based_and_contiguous(seeded):
    from commute.models import CabAssignment

    for cab in CabAssignment.objects.filter(is_active=True):
        seats = cab.student_assignments.filter(is_active=True).order_by("pickup_sequence")
        assert [s.pickup_sequence for s in seats] == list(range(1, seats.count() + 1))


def test_the_landmark_names_match_the_seeded_neighbourhoods(seeded, settings):
    """Group names come from configuration; the two must not drift apart.

    `STCL_PICKUP_LANDMARKS` is what turns "Cluster 03" into "Malviya Nagar" on a
    student's portal. It lives in settings because a deployment replaces it, so
    nothing but this test ties it back to the fixture it was written for.
    """
    from commute.models import PickupCluster

    configured = {landmark["name"] for landmark in settings.STCL_PICKUP_LANDMARKS}
    named = {cluster.name for cluster in PickupCluster.objects.all()}
    assert named, "the roster must produce named groups"
    assert named <= configured
    # Every group is named after a different place.
    assert len(named) == PickupCluster.objects.count()


# ----------------------------------------------------------------- determinism


def test_two_resets_decide_the_same_roster(seeded):
    """The clustering fingerprint is the formal determinism proof.

    It covers configuration, cluster geometry, membership, pickup order, vehicle
    and driver identity and every derived distance — so two runs sharing one
    means two runs that would write identical rows.
    """
    from commute.models import ClusteringRun

    first = ClusteringRun.objects.order_by("-computed_at", "-pk").first().result_fingerprint
    _seed("--reset")
    second = ClusteringRun.objects.order_by("-computed_at", "-pk").first().result_fingerprint

    assert first == second


def test_two_resets_bill_the_same_amounts(db, settings):
    """Pinned to a month, the fee run is reproducible to the rupee."""
    from commute.models import MonthlyFeeStatement

    settings.STCL_DEMO_MODE = True

    def statements():
        return sorted(
            (
                row.student.university_id,
                row.period_year,
                row.period_month,
                str(row.base_fee),
                str(row.reduction_rate),
                row.reduction_reason,
                str(row.payable_amount),
            )
            for row in MonthlyFeeStatement.objects.select_related("student")
        )

    _seed("--reset", "--fees-month", "2026-05")
    first = statements()
    _seed("--reset", "--fees-month", "2026-05")

    assert first == statements()
    assert first, "the run must produce statements"


def test_the_three_fee_rules_are_all_demonstrable(seeded):
    """Each rule fires somewhere in the dataset, and says so in the breakdown."""
    from commute.models import MonthlyFeeStatement

    reasons = set(MonthlyFeeStatement.objects.values_list("reduction_reason", flat=True))
    assert MonthlyFeeStatement.REDUCTION_COLLEGE_HOLIDAY in reasons
    assert MonthlyFeeStatement.REDUCTION_EXTENDED_ABSENCE in reasons
    assert MonthlyFeeStatement.REDUCTION_NONE in reasons

    # Rule A is a rule, not the absence of one: it fires and reduces nothing.
    fired_short = [
        statement
        for statement in MonthlyFeeStatement.objects.all()
        if any(
            rule["code"] == "PERSONAL_SHORT_HOLIDAY" and rule["fired"]
            for rule in statement.breakdown.get("rules", [])
        )
    ]
    assert fired_short, "no statement demonstrates the personal-holiday rule"
    for statement in fired_short:
        assert statement.reduction_reason == MonthlyFeeStatement.REDUCTION_NONE


def test_a_reduction_never_exceeds_half(seeded):
    from decimal import Decimal

    from commute.models import MonthlyFeeStatement

    for statement in MonthlyFeeStatement.objects.all():
        assert Decimal("0.000") <= statement.reduction_rate <= Decimal("0.500")
        assert statement.payable_amount > 0


# ------------------------------------------------- the demo month is the month
#
# `--fees-month` exists so a run can be pinned. It is only worth anything if the
# month it pins is the month the student portal then calls "current" — otherwise
# the current-fee screen is empty, which is half the blocker this dataset fixes.


def test_the_pinned_month_is_the_month_the_portal_calls_current(
    db, settings, api, django_user_model, monkeypatch
):
    """`--fees-month 2026-05` must put a statement on `/student/fees/current/`.

    The view reads `timezone.localdate()` to decide what "this month" means, so
    the clock is moved into the pinned month here rather than the view being
    changed. What is under test is the seeder's promise: the month it bills as
    current is the month the portal resolves to, and the statement is there.
    """
    from datetime import date

    from django.utils import timezone

    settings.STCL_DEMO_MODE = True
    _seed("--reset", "--fees-month", "2026-05")

    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: date(2026, 5, 15))

    sarah = django_user_model.objects.get(phone="+919000000101")
    response = api.login_as(sarah).get("/api/v1/student/fees/current/")

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["period"] == {"year": 2026, "month": 5}
    assert body["statement"] is not None, "the pinned month must not resolve to an empty screen"
    assert body["statement"]["period_year"] == 2026
    assert body["statement"]["period_month"] == 5
    assert body["statement"]["payable_amount"] is not None


def test_the_default_month_is_this_month(seeded, api, django_user_model):
    """With no `--fees-month`, the current-fee screen is populated today."""
    from django.utils import timezone

    today = timezone.localdate()
    sarah = django_user_model.objects.get(phone="+919000000101")
    response = api.login_as(sarah).get("/api/v1/student/fees/current/")

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["period"] == {"year": today.year, "month": today.month}
    assert body["statement"] is not None


def test_the_fee_history_covers_three_months(seeded, api, django_user_model):
    """The list screen is a history, not a single row."""
    sarah = django_user_model.objects.get(phone="+919000000101")
    response = api.login_as(sarah).get("/api/v1/student/fees/")

    assert response.status_code == 200, response.content
    body = response.json()
    assert len(body) == 3
    # Newest first, and every month distinct.
    periods = [(row["period_year"], row["period_month"]) for row in body]
    assert periods == sorted(periods, reverse=True)
    assert len(set(periods)) == 3


def test_a_bad_fees_month_is_refused(db, settings):
    from django.core.management.base import CommandError

    settings.STCL_DEMO_MODE = True
    for bad in ("2026", "2026-13", "May-2026", "not-a-month"):
        with pytest.raises(CommandError):
            _seed("--reset", "--fees-month", bad)


# ------------------------------------------------------ the portal is not empty


def test_the_student_portal_shows_a_cab(seeded, api, django_user_model):
    """The blocker, from the outside: Sarah's commute screen has content."""
    sarah = django_user_model.objects.get(phone="+919000000101")
    response = api.login_as(sarah).get("/api/v1/student/commute/")

    assert response.status_code == 200, response.content
    assignment = response.json()["assignment"]
    assert assignment is not None
    assert assignment["cab"]["occupied_seats"] >= 1
    assert assignment["cluster"]["name"]
    assert assignment["driver"]["full_name"]
    assert assignment["vehicle"]["registration_number"]
    assert assignment["pickup_sequence"] >= 1


def test_the_driver_endpoints_show_a_roster(seeded, api_factory, django_user_model):
    """And the driver half, which has no UI to check it with."""
    from commute import demo

    spec = demo.CAB_DRIVERS[0]
    driver = django_user_model.objects.get(phone=spec.phone)
    client = api_factory().login_as(driver)

    dashboard = client.get("/api/v1/driver/dashboard/")
    assert dashboard.status_code == 200, dashboard.content
    assert dashboard.json()["cab"] is not None

    roster = client.get("/api/v1/driver/roster/")
    assert roster.status_code == 200, roster.content
    assert len(roster.json()) >= 1

    route = client.get("/api/v1/driver/route/")
    assert route.status_code == 200, route.content
    assert route.json()["stops"]
    assert route.json()["total_route_km"] is not None

    performance = client.get("/api/v1/driver/performance/")
    assert performance.status_code == 200, performance.content
    body = performance.json()
    # This driver is rated, so the distribution must account for every rating.
    assert sum(body["score_distribution"].values()) == body["ratings_count"]


def test_a_rated_drivers_distribution_matches_its_count(seeded, api_factory, django_user_model):
    """The visible symptom of the aggregate bug, checked through the API.

    A driver reporting `ratings_count: 1` beside a distribution of all zeros is
    exactly what the shipped dataset did. Every rated driver's distribution must
    now sum to their count.
    """
    from commute import demo

    for spec in demo.CAB_DRIVERS:
        driver = django_user_model.objects.get(phone=spec.phone)
        body = api_factory().login_as(driver).get("/api/v1/driver/performance/").json()
        assert sum(body["score_distribution"].values()) == body["ratings_count"]
        if body["ratings_count"] == 0:
            assert body["average_rating"] is None
            assert all(value is None for value in body["categories"].values())
