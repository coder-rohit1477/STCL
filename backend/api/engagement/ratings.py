"""Post-ride ratings, and the driver standing they add up to.

A student rates a driver **after a completed ride** — the SRS's Feedback and
Rating module, and the wording of the project brief ("Student can rate driver
after completed rides"). `Rating` has carried a non-null `ride` since Phase 0
and `docs/DOMAIN_MODEL.md` describes it as "post-ride"; this module is the
service that was always missing, not a new design.

What the caller may decide, and what it may not
-----------------------------------------------
A request carries scores and a comment. It does **not** carry who is being
rated: `rated_user` is resolved server-side from `ride.driver.user`, so a client
cannot aim a rating at a driver who did not drive them. Combined with the
`cannot_rate_self` constraint, self-rating is impossible rather than merely
forbidden.

Aggregates
----------
Every figure on `DriverProfile` is **recomputed from every rating**, never
incremented. An incremental counter drifts the first time a transaction rolls
back; a recomputation cannot disagree with the rows it summarises.

`performance_points` is derived from the **stored, quantised** `average_rating`
rather than the raw mean. That follows the rule Phase B set and Phase E kept:
decide on the quantised value, so the number the system acts on is the number it
shows. A driver displaying 4.63 always scores 93.

A rating never moves a ride. `Ride.transition_to` is not imported here.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count
from rest_framework.exceptions import APIException, NotFound

from accounts.models import DriverProfile, StudentProfile
from core import domain
from engagement.models import Rating
from rides.models import Ride

#: The four aspects a rater may break their overall score down by. Names match
#: the columns Phase C migrated — note the British spelling of `behaviour`.
CATEGORY_FIELDS = ("punctuality", "behaviour", "safety", "driving_quality")

#: What a driver may rate a student on. Safety and driving quality are the
#: driver's own job, not the passenger's, so a driver's rating cannot carry them.
STUDENT_CATEGORY_FIELDS = ("punctuality", "behaviour")

#: Where each category's average is stored on the driver's profile.
CATEGORY_AVERAGE_FIELDS = {
    "punctuality": "punctuality_avg",
    "behaviour": "behaviour_avg",
    "safety": "safety_avg",
    "driving_quality": "driving_avg",
}

#: Ratings and their averages are held to 2 decimal places.
_RATING_PLACES = Decimal("0.01")
_WHOLE = Decimal("1")

#: A five-star average maps to a hundred points, which is exactly the ceiling
#: `driver_performance_points_max_100` allows. The constraint cannot be tripped.
POINTS_PER_STAR = Decimal("20")


class RatingUnavailable(APIException):
    """The ride cannot be rated in its current state, or has been rated already.

    409 rather than 400: the request is well-formed and the caller is entitled
    to make it — the *ride* is simply not in a state where a rating is possible,
    which is a conflict with the world rather than a bad input.
    """

    status_code = 409
    default_code = "rating_unavailable"


def _quantise(value) -> Decimal | None:
    if value is None:
        return None
    return Decimal(value).quantize(_RATING_PLACES, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------- eligibility


def rateable_ride(*, student: StudentProfile, public_id) -> Ride:
    """The student's own ride, if it exists at all.

    A ride belonging to someone else raises **NotFound, not PermissionDenied** —
    the same posture `RideDetailView` already takes, so a caller cannot use the
    response code to discover that a ride exists.
    """
    ride = (
        Ride.objects.select_related("student", "driver", "driver__user")
        .filter(public_id=public_id)
        .first()
    )
    if ride is None or ride.student_id != student.pk:
        raise NotFound("No such ride.")
    return ride


def driven_ride(*, driver: DriverProfile, public_id) -> Ride:
    """A ride this driver drove, if it exists at all.

    Someone else's ride is a 404 for the same reason `rateable_ride` gives:
    the response code must not reveal that the ride exists.
    """
    ride = (
        Ride.objects.select_related("student", "student__user", "driver")
        .filter(public_id=public_id)
        .first()
    )
    if ride is None or ride.driver_id != driver.pk:
        raise NotFound("No such ride.")
    return ride


def _assert_completed(ride: Ride) -> None:
    if ride.state != domain.RIDE_COMPLETED:
        raise RatingUnavailable(
            f"This ride is {ride.state.lower().replace('_', ' ')}. "
            f"A ride can only be rated once it has been completed."
        )


def _assert_rateable(ride: Ride) -> None:
    """Refuse a ride that cannot carry a rating yet, or at all."""
    _assert_completed(ride)
    if ride.driver_id is None:
        raise RatingUnavailable("This ride has no driver to rate.")


# ------------------------------------------------------------------- reading


def rating_by(*, ride: Ride, rater) -> Rating | None:
    """The rating **this caller** left on this ride, if any.

    Filtered by rater, not by ride. `Rating` is bidirectional — a driver rates
    the student as well — so a query by ride alone would let a student read the
    driver's opinion of them. Nothing grants that, and it would end honest
    feedback in one direction.
    """
    return Rating.objects.filter(ride=ride, rated_by=rater).first()


# ------------------------------------------------------------------- writing


@transaction.atomic
def submit_rating(
    *,
    student: StudentProfile,
    rater,
    public_id,
    score: int,
    comment: str = "",
    **categories,
) -> Rating:
    """Record one student's rating of the driver who completed their ride.

    Locked on the ride row for the whole decision, so two submissions for the
    same ride serialise instead of racing. The row lock is not the guarantee
    though — `unique(ride, rated_by)` is, and an `IntegrityError` from a request
    that slipped between the check and the write is turned into the same 409 a
    sequential duplicate would get.

    The aggregate recomputation runs inside this transaction, after the insert,
    so nobody can observe a rating without its aggregate or an aggregate
    counting a rating that later rolls back.
    """
    ride = (
        # `of=("self",)` locks the ride row only. `Ride.driver` is nullable, so
        # select_related builds a LEFT OUTER JOIN, and PostgreSQL refuses
        # FOR UPDATE on the nullable side of one.
        Ride.objects.select_for_update(of=("self",))
        .select_related("student", "driver", "driver__user")
        .filter(public_id=public_id)
        .first()
    )
    if ride is None or ride.student_id != student.pk:
        raise NotFound("No such ride.")

    _assert_rateable(ride)

    if rating_by(ride=ride, rater=rater) is not None:
        raise RatingUnavailable("You have already rated this ride.")

    try:
        rating = Rating.objects.create(
            ride=ride,
            rated_by=rater,
            # Never client-supplied: the subject is whoever actually drove.
            rated_user=ride.driver.user,
            score=score,
            comment=comment or "",
            **{field: categories.get(field) for field in CATEGORY_FIELDS},
        )
    except IntegrityError as error:
        # A concurrent request won the race between the check above and this
        # write. The constraint is what makes that safe; this turns it into the
        # same answer the loser would have got a moment earlier.
        raise RatingUnavailable("You have already rated this ride.") from error

    recompute_driver_performance(ride.driver)
    return rating


@transaction.atomic
def submit_student_rating(
    *,
    driver: DriverProfile,
    rater,
    public_id,
    score: int,
    comment: str = "",
    punctuality: int | None = None,
    behaviour: int | None = None,
) -> Rating:
    """Record a driver's rating of the student they carried: the SRS's
    "vice-versa".

    The same guarantees as `submit_rating`: the ride row is locked, the subject
    is resolved from the ride and never taken from the client, and
    `unique(ride, rated_by)` turns a race into the same 409 as a repeat. The
    student never reads it: `rating_by` filters by rater, so the student's own
    `GET` returns only what *they* wrote. Only the transport office sees how a
    student is rated, as an aggregate.
    """
    ride = (
        Ride.objects.select_for_update(of=("self",))
        .select_related("student", "student__user")
        .filter(public_id=public_id)
        .first()
    )
    if ride is None or ride.driver_id != driver.pk:
        raise NotFound("No such ride.")

    _assert_completed(ride)

    if rating_by(ride=ride, rater=rater) is not None:
        raise RatingUnavailable("You have already rated this ride.")

    try:
        return Rating.objects.create(
            ride=ride,
            rated_by=rater,
            rated_user=ride.student.user,
            score=score,
            comment=comment or "",
            punctuality=punctuality,
            behaviour=behaviour,
        )
    except IntegrityError as error:
        raise RatingUnavailable("You have already rated this ride.") from error


# ---------------------------------------------------------------- aggregates


@transaction.atomic
def recompute_driver_performance(driver: DriverProfile) -> DriverProfile:
    """Rebuild a driver's standing from every rating they have received.

    From scratch, never incrementally. `average_rating` is quantised to two
    places, and `performance_points` is derived from that stored value rather
    than from the raw mean, so the score and the star rating can never tell
    different stories.

    A driver with no ratings keeps `average_rating = None` — unrated is not the
    same as badly rated, and a zero there would say the wrong thing. Points are
    0 in that case because the column cannot be null; the API returns both, so
    the pair is unambiguous.

    Serialisation
    -------------
    The profile row is **locked before the aggregate is read**, and held until
    the enclosing transaction commits. Without that, two ratings for two
    *different* rides of the same driver do not contend: they lock different
    `Ride` rows, both read an aggregate that cannot see the other's uncommitted
    insert, and the second `UPDATE` overwrites the first with a count that is
    already wrong. That is the classic lost update, and PostgreSQL's default
    READ COMMITTED permits it — it rules out dirty reads, not this.

    Taking the row lock first makes the second caller wait, and because each
    statement under READ COMMITTED takes a fresh snapshot, its aggregate then
    sees the rating the first caller committed.

    `@transaction.atomic` is what makes both invocation modes safe. Called
    standalone it opens the transaction `select_for_update` requires; called
    from `submit_rating` it becomes a savepoint inside that transaction, and a
    savepoint does not release a row lock — so the lock still spans the whole
    submission rather than being dropped halfway through it.

    Lock order is **Ride -> DriverProfile**, matching `submit_rating`. Nothing
    in the project takes them the other way round: the only other DriverProfile
    lock is `accounts.verification._locked_driver`, and that module never
    imports `rides.models` at all.
    """
    # Re-read under the lock: the instance the caller handed us may predate a
    # concurrent write, and it is the locked row this function must work from.
    driver = DriverProfile.objects.select_for_update().select_related("user").get(pk=driver.pk)

    ratings = Rating.objects.filter(rated_user=driver.user)

    overall = ratings.aggregate(mean=Avg("score"), total=Count("pk"))
    driver.average_rating = _quantise(overall["mean"])
    driver.ratings_count = overall["total"]

    for field, column in CATEGORY_AVERAGE_FIELDS.items():
        # Averaged over the ratings that scored this aspect. A skipped category
        # is null and simply not counted — never treated as a zero, which would
        # drag an average down for feedback nobody gave.
        mean = ratings.exclude(**{f"{field}__isnull": True}).aggregate(mean=Avg(field))["mean"]
        setattr(driver, column, _quantise(mean))

    driver.completed_rides_count = Ride.objects.filter(
        driver=driver, state=domain.RIDE_COMPLETED
    ).count()
    driver.performance_points = points_for(driver.average_rating)

    driver.save(
        update_fields=[
            "average_rating",
            "ratings_count",
            *CATEGORY_AVERAGE_FIELDS.values(),
            "completed_rides_count",
            "performance_points",
            "updated_at",
        ]
    )
    return driver


def points_for(average_rating: Decimal | None) -> int:
    """A 0-100 standing from a 1-5 average.

    Five stars is a hundred points exactly, which is the ceiling the
    `performance_points <= 100` constraint allows — so the arithmetic cannot
    produce a value the database would refuse.
    """
    if average_rating is None:
        return 0
    return int((Decimal(average_rating) * POINTS_PER_STAR).quantize(_WHOLE, rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------- reporting


def score_distribution(driver: DriverProfile) -> dict[str, int]:
    """How many ratings the driver received at each star, zero-filled.

    Zero-filled because a missing "1 star: 0" reads as absent data rather than
    as good news — the same reasoning as the admin dashboard's tallies.
    """
    counted = {
        str(row["score"]): row["total"]
        for row in Rating.objects.filter(rated_user=driver.user)
        .values("score")
        .annotate(total=Count("pk"))
    }
    return {str(star): counted.get(str(star), 0) for star in range(5, 0, -1)}


def recent_comments(driver: DriverProfile, limit: int = 5):
    """The driver's most recent written feedback — without who wrote it.

    A driver who can identify their critics receives fewer honest ones, so the
    rater is not carried here and is not in the serializer either.
    """
    return (
        Rating.objects.filter(rated_user=driver.user)
        .exclude(comment="")
        .order_by("-created_at", "-pk")[:limit]
    )
