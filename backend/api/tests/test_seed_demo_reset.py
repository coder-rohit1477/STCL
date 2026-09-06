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

    _seed("--reset")

    for model in (
        PickupCluster,
        CabAssignment,
        StudentAssignment,
        CollegeHoliday,
        StudentAbsence,
        MonthlyFeeStatement,
        FeePayment,
    ):
        assert model.objects.count() == 0, f"{model.__name__} survived --reset"
    assert not user_model.objects.filter(phone="+919000009999").exists()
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
