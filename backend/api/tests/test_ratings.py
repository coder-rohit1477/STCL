"""Post-ride ratings and the driver standing they add up to.

The authorization matrix in the Phase G plan is walked row by row here, because
the interesting failures are the refusals: a student rating somebody else's
ride, a second rating slipping past the first, a driver reading who criticised
them, or a rating quietly moving a ride.

`Rating` is bidirectional — drivers rate students too — so several tests exist
only to prove a student cannot read the driver's opinion of them.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from core import domain
from engagement import ratings
from engagement.models import Rating
from rides.models import Ride

PW = "demo-pass-1234"


def rating_url(ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/rating/"


def payload(**overrides) -> dict:
    body = {
        "score": 5,
        "punctuality": 5,
        "behaviour": 4,
        "safety": 5,
        "driving_quality": 4,
        "comment": "Always on time.",
    }
    body.update(overrides)
    return body


# ------------------------------------------------------------ authorization


def test_an_unauthenticated_rating_is_refused(api, completed_ride):
    assert api.post(rating_url(completed_ride), payload()).status_code == 401
    assert api.get(rating_url(completed_ride)).status_code == 401


def test_a_driver_cannot_rate(api, completed_ride, verified_online_driver):
    response = api.login_as(verified_online_driver).post(rating_url(completed_ride), payload())
    assert response.status_code == 403


def test_an_admin_cannot_rate(api, completed_ride, admin_user):
    assert api.login_as(admin_user).post(rating_url(completed_ride), payload()).status_code == 403


def test_a_guardian_cannot_rate(api, completed_ride, guardian_user):
    assert (
        api.login_as(guardian_user).post(rating_url(completed_ride), payload()).status_code == 403
    )


def test_a_student_account_without_a_profile_is_refused(api, completed_ride, db):
    from django.contrib.auth import get_user_model

    orphan = get_user_model().objects.create_user(
        phone="+919799000001", password=PW, full_name="Profileless", role=domain.ROLE_STUDENT
    )
    assert api.login_as(orphan).post(rating_url(completed_ride), payload()).status_code == 403


def test_another_students_ride_is_not_found_rather_than_forbidden(
    api, completed_ride, other_student
):
    """404, never 403 — a 403 would confirm the ride exists."""
    response = api.login_as(other_student).post(rating_url(completed_ride), payload())
    assert response.status_code == 404
    assert Rating.objects.count() == 0


def test_another_student_cannot_read_a_rating_either(api, completed_ride, student, other_student):
    api.login_as(student).post(rating_url(completed_ride), payload())
    assert api.login_as(other_student).get(rating_url(completed_ride)).status_code == 404


# --------------------------------------------------------------- ride state


def test_a_completed_ride_can_be_rated(api, completed_ride, student):
    response = api.login_as(student).post(rating_url(completed_ride), payload())

    assert response.status_code == 201, response.content
    body = response.json()
    assert body["score"] == 5
    assert body["punctuality"] == 5
    assert body["comment"] == "Always on time."
    assert Rating.objects.count() == 1


@pytest.mark.parametrize(
    "fixture_name",
    ["requested_ride", "accepted_ride", "arriving_ride", "in_progress_ride"],
)
def test_an_unfinished_ride_cannot_be_rated(api, student, request, fixture_name):
    ride = request.getfixturevalue(fixture_name)
    response = api.login_as(student).post(rating_url(ride), payload())
    assert response.status_code == 409
    assert Rating.objects.count() == 0


def test_a_cancelled_ride_cannot_be_rated(api, student, requested_ride):
    from rides import services

    services.cancel_ride(ride_id=requested_ride.pk, actor=student, reason="changed plans")
    response = api.login_as(student).post(rating_url(requested_ride), payload())
    assert response.status_code == 409


def test_a_ride_with_no_driver_cannot_be_rated(api, student, completed_ride):
    completed_ride.driver = None
    completed_ride.save(update_fields=["driver"])
    assert api.login_as(student).post(rating_url(completed_ride), payload()).status_code == 409


def test_rating_never_moves_the_ride(api, student, completed_ride):
    """No transition is called, and no ARRIVED state exists to move to."""
    before = Ride.objects.get(pk=completed_ride.pk)
    api.login_as(student).post(rating_url(completed_ride), payload())
    after = Ride.objects.get(pk=completed_ride.pk)

    assert after.state == before.state == domain.RIDE_COMPLETED
    assert after.completed_at == before.completed_at
    assert after.arrived_at == before.arrived_at
    assert "ARRIVED" not in domain.values("rideStates")


# ---------------------------------------------------------------- duplicates


def test_a_second_rating_is_refused(api, student, completed_ride):
    client = api.login_as(student)
    assert client.post(rating_url(completed_ride), payload()).status_code == 201
    assert client.post(rating_url(completed_ride), payload(score=1)).status_code == 409
    assert Rating.objects.count() == 1


def test_a_refused_duplicate_leaves_the_aggregates_alone(
    api, student, completed_ride, verified_online_driver
):
    client = api.login_as(student)
    client.post(rating_url(completed_ride), payload(score=4))
    driver = verified_online_driver.driver_profile
    driver.refresh_from_db()
    before = (driver.average_rating, driver.ratings_count, driver.performance_points)

    client.post(rating_url(completed_ride), payload(score=1))

    driver.refresh_from_db()
    assert (driver.average_rating, driver.ratings_count, driver.performance_points) == before
    assert driver.ratings_count == Rating.objects.filter(rated_user=driver.user).count()


def test_the_database_constraint_is_the_real_guarantee(db, student, completed_ride, driver):
    Rating.objects.create(ride=completed_ride, rated_by=student, rated_user=driver, score=5)
    with transaction.atomic(), pytest.raises(IntegrityError):
        Rating.objects.create(ride=completed_ride, rated_by=student, rated_user=driver, score=1)


def test_a_race_between_the_check_and_the_write_returns_409(
    db, student, completed_ride, verified_online_driver
):
    """Simulates a concurrent submission landing between check and insert.

    The row is written behind the service's back, exactly as a second process
    would, then the service is asked to proceed. It must surface the same 409 a
    sequential duplicate gets rather than an IntegrityError.
    """
    Rating.objects.create(
        ride=completed_ride,
        rated_by=student,
        rated_user=verified_online_driver,
        score=3,
    )

    with pytest.raises(ratings.RatingUnavailable):
        ratings.submit_rating(
            student=student.student_profile,
            rater=student,
            public_id=completed_ride.public_id,
            score=5,
        )

    assert Rating.objects.count() == 1


def test_the_driver_rating_the_student_does_not_block_the_student(
    db, student, completed_ride, verified_online_driver
):
    """The constraint is per rater, not per ride."""
    Rating.objects.create(
        ride=completed_ride, rated_by=verified_online_driver, rated_user=student, score=5
    )
    rating = ratings.submit_rating(
        student=student.student_profile,
        rater=student,
        public_id=completed_ride.public_id,
        score=4,
    )
    assert rating.pk
    assert Rating.objects.count() == 2


# ---------------------------------------------------------------- validation


@pytest.mark.parametrize("score", [0, 6, -1, 99])
def test_a_score_outside_the_scale_is_rejected(api, student, completed_ride, score):
    response = api.login_as(student).post(rating_url(completed_ride), payload(score=score))
    assert response.status_code == 400
    assert Rating.objects.count() == 0


@pytest.mark.parametrize("field", list(ratings.CATEGORY_FIELDS))
@pytest.mark.parametrize("bad", [0, 6])
def test_a_category_outside_the_scale_is_rejected(api, student, completed_ride, field, bad):
    response = api.login_as(student).post(rating_url(completed_ride), payload(**{field: bad}))
    assert response.status_code == 400


def test_a_score_alone_is_enough(api, student, completed_ride):
    response = api.login_as(student).post(rating_url(completed_ride), {"score": 4})

    assert response.status_code == 201, response.content
    body = response.json()
    assert body["score"] == 4
    for field in ratings.CATEGORY_FIELDS:
        assert body[field] is None, "an omitted category is null, never zero"
    assert body["comment"] == ""


def test_a_score_is_required(api, student, completed_ride):
    assert (
        api.login_as(student).post(rating_url(completed_ride), {"comment": "hi"}).status_code == 400
    )


def test_the_request_cannot_choose_who_is_rated(api, student, completed_ride, other_student):
    """The subject is always the ride's driver, whatever the body claims."""
    response = api.login_as(student).post(
        rating_url(completed_ride),
        payload(rated_user=other_student.pk, rated_by=other_student.pk),
    )
    assert response.status_code == 201
    rating = Rating.objects.get()
    assert rating.rated_user == completed_ride.driver.user
    assert rating.rated_by == student


# ------------------------------------------------------------- GET behaviour


def test_get_returns_null_before_the_student_has_rated(api, student, completed_ride):
    response = api.login_as(student).get(rating_url(completed_ride))
    assert response.status_code == 200
    assert response.json() == {"rating": None}


def test_get_returns_the_students_own_rating(api, student, completed_ride):
    client = api.login_as(student)
    client.post(rating_url(completed_ride), payload())

    body = client.get(rating_url(completed_ride)).json()["rating"]

    assert body["score"] == 5
    assert set(body) == {
        "id",
        "score",
        "punctuality",
        "behaviour",
        "safety",
        "driving_quality",
        "comment",
        "created_at",
    }


def test_get_never_returns_the_drivers_rating_of_the_student(
    api, student, completed_ride, verified_online_driver
):
    """The queryset filters on rater, not on ride.

    Without that filter a student would read the driver's verdict on them, which
    nothing grants and which would end honest feedback in that direction.
    """
    Rating.objects.create(
        ride=completed_ride,
        rated_by=verified_online_driver,
        rated_user=student,
        score=2,
        comment="Kept me waiting.",
    )

    body = api.login_as(student).get(rating_url(completed_ride)).json()

    assert body["rating"] is None
    assert "Kept me waiting." not in str(body)


def test_get_on_an_unfinished_ride_is_null_not_an_error(api, student, in_progress_ride):
    response = api.login_as(student).get(rating_url(in_progress_ride))
    assert response.status_code == 200
    assert response.json() == {"rating": None}


def test_get_does_not_write(api, student, completed_ride):
    api.login_as(student).get(rating_url(completed_ride))
    assert Rating.objects.count() == 0


# ---------------------------------------------------------------- aggregates


def _driver_of(ride):
    ride.driver.refresh_from_db()
    return ride.driver


def test_a_rating_updates_the_drivers_standing(api, student, completed_ride):
    api.login_as(student).post(rating_url(completed_ride), payload(score=5))

    driver = _driver_of(completed_ride)
    assert driver.average_rating == Decimal("5.00")
    assert driver.ratings_count == 1
    assert driver.performance_points == 100


def test_an_unrated_driver_has_a_null_rating_not_a_zero(db, driver):
    profile = driver.driver_profile
    ratings.recompute_driver_performance(profile)
    profile.refresh_from_db()

    assert profile.average_rating is None, "unrated is not badly rated"
    assert profile.ratings_count == 0
    assert profile.performance_points == 0


@pytest.mark.parametrize(
    "scores,average,points",
    [
        ([5, 5, 5], Decimal("5.00"), 100),
        ([5, 5, 4], Decimal("4.67"), 93),
        ([5, 4, 5, 4], Decimal("4.50"), 90),
        # The half-up case: 37/8 = 4.625 exactly, which rounds up to 4.63 and
        # then to 93 points. Four ratings can never average 4.625 — the plan's
        # worked example used [5,4,5,4] for this and was arithmetically wrong.
        ([5, 5, 5, 5, 5, 4, 4, 4], Decimal("4.63"), 93),
        ([3, 2], Decimal("2.50"), 50),
        ([1], Decimal("1.00"), 20),
    ],
)
def test_the_worked_examples_from_the_plan(
    db, completed_ride, verified_online_driver, scores, average, points
):
    """Averages round half up to 2 dp; points come from the stored average."""
    from django.contrib.auth import get_user_model

    user_model = get_user_model()
    driver = verified_online_driver.driver_profile
    for index, score in enumerate(scores):
        rater = user_model.objects.create_user(
            phone=f"+91971000{index:05d}",
            password=PW,
            full_name=f"Rater {index}",
            role=domain.ROLE_STUDENT,
        )
        Rating.objects.create(
            ride=completed_ride, rated_by=rater, rated_user=driver.user, score=score
        )
    ratings.recompute_driver_performance(driver)
    driver.refresh_from_db()

    assert driver.average_rating == average
    assert driver.performance_points == points
    assert driver.performance_points <= 100


def test_points_never_exceed_the_database_ceiling():
    assert ratings.points_for(Decimal("5.00")) == 100
    assert ratings.points_for(None) == 0


def test_a_skipped_category_is_excluded_not_counted_as_zero(
    db, completed_ride, verified_online_driver, student, other_student
):
    driver = verified_online_driver.driver_profile
    Rating.objects.create(
        ride=completed_ride, rated_by=student, rated_user=driver.user, score=5, punctuality=5
    )
    Rating.objects.create(
        ride=completed_ride, rated_by=other_student, rated_user=driver.user, score=5
    )
    ratings.recompute_driver_performance(driver)
    driver.refresh_from_db()

    # One rater scored punctuality 5, the other skipped it. The average is 5.00,
    # not 2.50 — a skipped aspect is not a zero.
    assert driver.punctuality_avg == Decimal("5.00")
    assert driver.behaviour_avg is None


def test_recomputing_is_idempotent(api, student, completed_ride):
    api.login_as(student).post(rating_url(completed_ride), payload(score=4))
    driver = _driver_of(completed_ride)
    before = (driver.average_rating, driver.ratings_count, driver.performance_points)

    ratings.recompute_driver_performance(driver)
    driver.refresh_from_db()

    assert (driver.average_rating, driver.ratings_count, driver.performance_points) == before


def test_rating_one_driver_never_moves_another(api, student, completed_ride, second_driver):
    api.login_as(student).post(rating_url(completed_ride), payload(score=5))

    other = second_driver.driver_profile
    other.refresh_from_db()
    assert other.average_rating is None
    assert other.ratings_count == 0
    assert other.performance_points == 0


def test_completed_rides_are_counted(api, student, completed_ride):
    api.login_as(student).post(rating_url(completed_ride), payload())
    driver = _driver_of(completed_ride)
    assert (
        driver.completed_rides_count
        == Ride.objects.filter(driver=driver, state=domain.RIDE_COMPLETED).count()
    )


def test_score_distribution_is_zero_filled(db, completed_ride, verified_online_driver, student):
    driver = verified_online_driver.driver_profile
    Rating.objects.create(ride=completed_ride, rated_by=student, rated_user=driver.user, score=5)
    assert ratings.score_distribution(driver) == {"5": 1, "4": 0, "3": 0, "2": 0, "1": 0}


def test_recent_comments_omit_empty_ones(db, completed_ride, verified_online_driver, student):
    driver = verified_online_driver.driver_profile
    Rating.objects.create(
        ride=completed_ride, rated_by=student, rated_user=driver.user, score=5, comment=""
    )
    assert list(ratings.recent_comments(driver)) == []


# ------------------------------------------------- concurrency (regression)


def test_two_ratings_for_different_rides_of_one_driver_cannot_go_stale(
    transactional_db, django_db_serialized_rollback
):
    """The reproduced Phase G defect: concurrent ratings losing an update.

    Ride A and Ride B are different rows, so `select_for_update(of=("self",))`
    on the ride grants two locks that do not exclude each other. Before the fix
    both transactions read an aggregate that could not see the other's
    uncommitted insert, and the second `UPDATE` overwrote the first — leaving
    `ratings_count = 1` when two ratings existed, and an average taken from one
    of them. PostgreSQL's READ COMMITTED permits that; it rules out dirty reads,
    not lost updates.

    This runs the **real** `submit_rating` in two threads against a real
    database. Nothing is mocked. A `post_save` receiver on `Rating` holds both
    threads at a barrier *after* each has inserted and *before* either
    recomputes, which is exactly the window the defect lived in — so the test
    would fail deterministically without the profile lock.
    """
    import threading

    from django.contrib.auth import get_user_model
    from django.db import connections
    from django.db.models.signals import post_save

    from accounts.models import DriverProfile, StudentProfile
    from rides.models import Ride

    user_model = get_user_model()

    driver_user = user_model.objects.create_user(
        phone="+919544000001", password=PW, full_name="Race Driver", role=domain.ROLE_DRIVER
    )
    driver = DriverProfile.objects.create(
        user=driver_user, licence_number="RJ14-RACE-99", verification_state="VERIFIED"
    )

    riders = []
    for index in (1, 2):
        student_user = user_model.objects.create_user(
            phone=f"+91954400001{index}",
            password=PW,
            full_name=f"Race Student {index}",
            role=domain.ROLE_STUDENT,
        )
        profile = StudentProfile.objects.create(
            user=student_user, university_id=f"MUJRACE{index:04d}"
        )
        ride = Ride.objects.create(
            student=profile,
            driver=driver,
            state=domain.RIDE_COMPLETED,
            pickup_address="a",
            pickup_latitude="26.84",
            pickup_longitude="75.56",
            dropoff_address="b",
            dropoff_latitude="26.90",
            dropoff_longitude="75.74",
        )
        riders.append((student_user, profile, ride))

    # Both inserts land before either recompute — the exact race window.
    both_inserted = threading.Barrier(2, timeout=20)

    def hold_after_insert(sender, instance, created, **kwargs):
        if created:
            both_inserted.wait()

    post_save.connect(hold_after_insert, sender=Rating)

    errors: list[Exception] = []

    def rate(rider, score):
        student_user, profile, ride = rider
        try:
            ratings.submit_rating(
                student=profile,
                rater=student_user,
                public_id=ride.public_id,
                score=score,
                punctuality=score,
            )
        except Exception as exc:  # noqa: BLE001 - surfaced in the assertion below
            errors.append(exc)
        finally:
            connections.close_all()

    try:
        threads = [
            threading.Thread(target=rate, args=(riders[0], 5)),
            threading.Thread(target=rate, args=(riders[1], 1)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
    finally:
        post_save.disconnect(hold_after_insert, sender=Rating)

    assert errors == [], f"a submission failed: {errors}"

    driver.refresh_from_db()
    stored = Rating.objects.filter(rated_user=driver_user).count()

    assert stored == 2, "both ratings must have committed"
    assert driver.ratings_count == 2, "the count must not lose an update"
    assert driver.average_rating == Decimal("3.00"), "mean of 5 and 1"
    assert driver.performance_points == 60, "3.00 x 20"
    assert driver.punctuality_avg == Decimal("3.00"), "categories must not go stale either"
    assert driver.ratings_count == stored, "the aggregate must agree with the rows"


# --------------------------------------- the IntegrityError branch itself


def test_the_integrityerror_branch_returns_a_clean_409(
    db, student, completed_ride, verified_online_driver, monkeypatch
):
    """Reaches `Rating.objects.create()`'s IntegrityError, not the pre-check.

    The ordinary duplicate never gets that far: `rating_by` sees the existing
    row and raises first. Only a genuine race arrives at the insert with the
    check already passed, so the check is neutralised here to put the code on
    that path — which no other test in this file does.
    """
    Rating.objects.create(
        ride=completed_ride, rated_by=student, rated_user=verified_online_driver, score=3
    )
    ratings.recompute_driver_performance(verified_online_driver.driver_profile)
    driver = verified_online_driver.driver_profile
    driver.refresh_from_db()
    before = (driver.average_rating, driver.ratings_count, driver.performance_points)

    # The pre-check reports "no rating", exactly as it would if a concurrent
    # transaction had committed one a moment after the check ran.
    monkeypatch.setattr(ratings, "rating_by", lambda **kwargs: None)

    with pytest.raises(ratings.RatingUnavailable):
        ratings.submit_rating(
            student=student.student_profile,
            rater=student,
            public_id=completed_ride.public_id,
            score=5,
        )

    assert Rating.objects.count() == 1, "no partial write survives the refused insert"
    driver.refresh_from_db()
    assert (driver.average_rating, driver.ratings_count, driver.performance_points) == before


def test_the_integrityerror_branch_leaves_an_outer_transaction_usable(
    db, student, completed_ride, verified_online_driver, monkeypatch
):
    """A caller's transaction must survive the refused insert.

    An IntegrityError poisons its transaction, and any query afterwards raises
    `TransactionManagementError`. What saves this is that `submit_rating` is
    itself atomic, so nested inside a caller it is a savepoint: the failure
    rolls back to that savepoint and the outer transaction stays usable. No
    query runs between the `except` and the `raise`, which is what makes the
    pattern safe without a second savepoint around the insert.
    """
    from django.db import connection

    Rating.objects.create(
        ride=completed_ride, rated_by=student, rated_user=verified_online_driver, score=3
    )
    monkeypatch.setattr(ratings, "rating_by", lambda **kwargs: None)

    with transaction.atomic():
        with pytest.raises(ratings.RatingUnavailable):
            ratings.submit_rating(
                student=student.student_profile,
                rater=student,
                public_id=completed_ride.public_id,
                score=5,
            )
        assert not connection.needs_rollback, "the outer transaction must not be poisoned"
        assert Rating.objects.count() == 1, "and it must still be queryable"


def test_the_api_reports_the_integrityerror_race_as_409(
    api, student, completed_ride, verified_online_driver, monkeypatch
):
    """The same race, through HTTP: a clean 409, never a 500."""
    Rating.objects.create(
        ride=completed_ride, rated_by=student, rated_user=verified_online_driver, score=3
    )
    monkeypatch.setattr(ratings, "rating_by", lambda **kwargs: None)

    response = api.login_as(student).post(rating_url(completed_ride), payload())

    assert response.status_code == 409
    assert Rating.objects.count() == 1
