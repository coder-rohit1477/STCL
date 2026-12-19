"""The driver-facing API.

Four read endpoints, all views of the caller. As with the student portal, most
of what is under test is what must *not* appear: another driver's cab, a
student's phone or coordinates, anything financial, or the identity of whoever
left a critical comment.

Two drivers are built for most of these — one making the request and one whose
data must stay invisible — because an isolation test with a single subject
proves nothing.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from accounts.models import DriverProfile, StudentProfile
from commute.models import CabAssignment, PickupCluster, StudentAssignment
from core import domain
from engagement.models import Rating
from fleet.models import Vehicle
from rides.models import Ride

User = get_user_model()

DASHBOARD = "/api/v1/driver/dashboard/"
ROSTER = "/api/v1/driver/roster/"
ROUTE = "/api/v1/driver/route/"
PERFORMANCE = "/api/v1/driver/performance/"
ALL_ENDPOINTS = [DASHBOARD, ROSTER, ROUTE, PERFORMANCE]

PW = "demo-pass-1234"


@pytest.fixture
def fleet(db):
    """Two drivers, each with their own cab, cluster and two students."""

    def build(index: int, name: str, plate: str, licence: str, cluster_name: str):
        driver_user = User.objects.create_user(
            phone=f"+9196100{index:05d}",
            password=PW,
            full_name=f"{name} Driver",
            role=domain.ROLE_DRIVER,
        )
        driver = DriverProfile.objects.create(
            user=driver_user,
            licence_number=licence,
            identity_number=f"AADHAAR-SECRET-{index:04d}",
            verification_state="VERIFIED",
        )
        vehicle = Vehicle.objects.create(
            driver=driver,
            registration_number=plate,
            make="Tata",
            model="Winger",
            colour="White",
            seat_capacity=10,
            is_cab=True,
            verification_state="VERIFIED",
        )
        cluster = PickupCluster.objects.create(
            name=cluster_name,
            centre_latitude=Decimal("26.900000"),
            centre_longitude=Decimal("75.750000"),
            diameter_km=Decimal("4.20"),
        )
        cab = CabAssignment.objects.create(
            cluster=cluster, vehicle=vehicle, driver=driver, label=f"Cab {index:02d}"
        )
        students = []
        for seat in (1, 2):
            student_user = User.objects.create_user(
                phone=f"+9196200{index}{seat:04d}",
                password=PW,
                full_name=f"{name} Student {seat}",
                role=domain.ROLE_STUDENT,
                email=f"{name.lower()}{seat}@example.edu",
            )
            student = StudentProfile.objects.create(
                user=student_user,
                university_id=f"MUJDRV{index}{seat:04d}",
                home_address=f"{name} Road {seat}, Jaipur",
                home_latitude=Decimal("26.909700"),
                home_longitude=Decimal("75.742500"),
                base_monthly_fee=Decimal("4000.00"),
            )
            StudentAssignment.objects.create(
                student=student,
                cab_assignment=cab,
                pickup_sequence=seat,
                distance_from_centre_km=Decimal("2.10"),
                leg_distance_km=Decimal("0.00") if seat == 1 else Decimal("0.90"),
            )
            students.append(student)
        return {
            "user": driver_user,
            "driver": driver,
            "vehicle": vehicle,
            "cluster": cluster,
            "cab": cab,
            "students": students,
        }

    return {
        "alfa": build(1, "Alfa", "RJ14-DA-0001", "RJ14-LIC-AAAA", "Alfa Cluster"),
        "bravo": build(2, "Bravo", "RJ14-DB-0002", "RJ14-LIC-BBBB", "Bravo Cluster"),
    }


@pytest.fixture
def alfa(fleet):
    return fleet["alfa"]


@pytest.fixture
def bravo(fleet):
    return fleet["bravo"]


def as_text(response) -> str:
    return json.dumps(response.json())


# ------------------------------------------------------------ authentication


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_an_unauthenticated_request_is_refused(api, url):
    assert api.get(url).status_code == 401


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_signed_in_driver_is_accepted(api, alfa, url):
    assert api.login_as(alfa["user"]).get(url).status_code == 200


# ------------------------------------------------------------- authorization


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_student_cannot_reach_the_driver_endpoints(api, alfa, url):
    student_user = alfa["students"][0].user
    assert api.login_as(student_user).get(url).status_code == 403


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_an_admin_cannot_reach_the_driver_endpoints(api, admin_user, alfa, url):
    assert api.login_as(admin_user).get(url).status_code == 403


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_guardian_cannot_reach_the_driver_endpoints(api, guardian_user, alfa, url):
    assert api.login_as(guardian_user).get(url).status_code == 403


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_driver_account_with_no_profile_is_refused_not_crashed(api, db, url):
    orphan = User.objects.create_user(
        phone="+919699000001", password=PW, full_name="Profileless", role=domain.ROLE_DRIVER
    )
    assert api.login_as(orphan).get(url).status_code == 403


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_the_driver_endpoints_are_read_only(api, alfa, url):
    client = api.login_as(alfa["user"])
    assert client.post(url, {}).status_code == 405
    assert client.delete(url).status_code == 405


def test_an_unverified_driver_can_still_see_their_own_standing(api, alfa):
    """Verification gates acting on rides, not reading your own profile."""
    alfa["driver"].verification_state = domain.VERIFICATION_PENDING
    alfa["driver"].save(update_fields=["verification_state"])
    assert api.login_as(alfa["user"]).get(DASHBOARD).status_code == 200


# ----------------------------------------------------- cross-driver isolation


def test_alfa_never_sees_bravos_cab(api, alfa, bravo):
    body = as_text(api.login_as(alfa["user"]).get(DASHBOARD))
    assert alfa["vehicle"].registration_number in body
    assert bravo["vehicle"].registration_number not in body
    assert bravo["cluster"].name not in body
    assert bravo["driver"].licence_number not in body


def test_alfa_never_sees_bravos_students(api, alfa, bravo):
    for url in (ROSTER, ROUTE):
        body = as_text(api.login_as(alfa["user"]).get(url))
        for student in bravo["students"]:
            assert student.university_id not in body
            assert student.user.full_name not in body
        for student in alfa["students"]:
            assert student.user.full_name in body


def test_each_driver_sees_only_their_own_roster(api, alfa, bravo):
    for own, other in ((alfa, bravo), (bravo, alfa)):
        roster = api.login_as(own["user"]).get(ROSTER).json()
        names = {row["full_name"] for row in roster}
        assert names == {s.user.full_name for s in own["students"]}
        assert names.isdisjoint({s.user.full_name for s in other["students"]})


# ------------------------------------------------------------------- roster


def test_the_roster_exposes_exactly_the_approved_fields(api, alfa):
    row = api.login_as(alfa["user"]).get(ROSTER).json()[0]
    assert set(row) == {
        "full_name",
        "university_id",
        "pickup_sequence",
        "pickup_address",
        "distance_from_centre_km",
        "leg_distance_km",
    }


def test_the_roster_is_ordered_by_pickup_sequence(api, alfa):
    roster = api.login_as(alfa["user"]).get(ROSTER).json()
    assert [row["pickup_sequence"] for row in roster] == [1, 2]


def test_the_roster_never_exposes_a_student_phone(api, alfa):
    """G-3: no requirement asks for it, and the shipped ride serializer omits it."""
    response = api.login_as(alfa["user"]).get(ROSTER)
    assert "phone" not in as_text(response)
    for student in alfa["students"]:
        assert student.user.phone not in as_text(response)


def test_the_roster_never_exposes_student_coordinates(api, alfa):
    """G-4: the address is what a driver needs; a home pin is not."""
    response = api.login_as(alfa["user"]).get(ROSTER)
    body = as_text(response)
    assert "home_latitude" not in body
    assert "home_longitude" not in body
    assert "26.909700" not in body
    assert "75.742500" not in body


@pytest.mark.parametrize(
    "field",
    [
        "email",
        "base_monthly_fee",
        "verification_state",
        "college_name",
        "commute_weekdays",
        "payable_amount",
        "razorpay",
        "guardian",
    ],
)
def test_the_roster_never_exposes_private_student_data(api, alfa, field):
    assert field not in as_text(api.login_as(alfa["user"]).get(ROSTER))


def test_the_roster_carries_what_a_pickup_needs(api, alfa):
    row = api.login_as(alfa["user"]).get(ROSTER).json()[0]
    assert row["full_name"] == "Alfa Student 1"
    assert row["university_id"] == "MUJDRV10001"
    assert "Alfa Road 1" in row["pickup_address"]


def test_a_driver_with_no_cab_gets_an_empty_roster(api, db):
    user = User.objects.create_user(
        phone="+919699000002", password=PW, full_name="Cabless", role=domain.ROLE_DRIVER
    )
    DriverProfile.objects.create(user=user, licence_number="RJ14-LIC-NONE")
    response = api.login_as(user).get(ROSTER)
    assert response.status_code == 200
    assert response.json() == []


# -------------------------------------------------------------------- route


def test_the_route_exposes_exactly_the_approved_fields(api, alfa):
    body = api.login_as(alfa["user"]).get(ROUTE).json()
    assert set(body) == {"cab", "cluster", "total_route_km", "stops"}
    assert set(body["cab"]) == {"label", "occupied_seats", "seat_capacity"}
    assert set(body["cluster"]) == {"name", "diameter_km"}
    assert set(body["stops"][0]) == {
        "pickup_sequence",
        "full_name",
        "pickup_address",
        "leg_distance_km",
    }


def test_the_route_total_is_the_sum_of_persisted_legs(api, alfa):
    body = api.login_as(alfa["user"]).get(ROUTE).json()
    legs = [Decimal(stop["leg_distance_km"]) for stop in body["stops"]]
    assert Decimal(body["total_route_km"]) == sum(legs)
    assert Decimal(body["total_route_km"]) == Decimal("0.90")


def test_the_route_is_in_pickup_order(api, alfa):
    stops = api.login_as(alfa["user"]).get(ROUTE).json()["stops"]
    assert [s["pickup_sequence"] for s in stops] == [1, 2]


def test_the_route_carries_no_coordinates_and_no_university_id(api, alfa):
    body = as_text(api.login_as(alfa["user"]).get(ROUTE))
    assert "latitude" not in body
    assert "longitude" not in body
    assert "university_id" not in body


def test_a_driver_with_no_cab_gets_an_empty_route(api, db):
    user = User.objects.create_user(
        phone="+919699000003", password=PW, full_name="Cabless", role=domain.ROLE_DRIVER
    )
    DriverProfile.objects.create(user=user, licence_number="RJ14-LIC-NON2")
    body = api.login_as(user).get(ROUTE).json()
    assert body == {"cab": None, "cluster": None, "total_route_km": None, "stops": []}


# ---------------------------------------------------------------- dashboard


def test_the_dashboard_exposes_exactly_the_approved_blocks(api, alfa):
    body = api.login_as(alfa["user"]).get(DASHBOARD).json()
    assert set(body) == {"driver", "cab", "performance"}
    assert set(body["driver"]) == {
        "full_name",
        "licence_number",
        "verification_state",
        "verification_state_label",
        "is_online",
    }
    assert set(body["cab"]) == {
        "label",
        "registration_number",
        "make",
        "model",
        "colour",
        "occupied_seats",
        "seat_capacity",
        "cluster",
    }
    assert set(body["performance"]) == {
        "average_rating",
        "ratings_count",
        "performance_points",
        "completed_rides_count",
    }


def test_the_dashboard_reports_occupancy_as_stored(api, alfa):
    cab = api.login_as(alfa["user"]).get(DASHBOARD).json()["cab"]
    assert cab["occupied_seats"] == 2
    assert cab["seat_capacity"] == 10


def test_the_dashboard_hides_admin_review_material(api, alfa):
    body = as_text(api.login_as(alfa["user"]).get(DASHBOARD))
    assert "AADHAAR-SECRET-0001" not in body
    assert "identity_number" not in body
    assert "rejection_reason" not in body
    assert "verified_by" not in body


def test_a_driver_with_no_cab_sees_null_not_an_error(api, db):
    user = User.objects.create_user(
        phone="+919699000004", password=PW, full_name="Cabless", role=domain.ROLE_DRIVER
    )
    DriverProfile.objects.create(user=user, licence_number="RJ14-LIC-NON3")
    response = api.login_as(user).get(DASHBOARD)
    assert response.status_code == 200
    assert response.json()["cab"] is None
    assert response.json()["performance"]["average_rating"] is None


# ------------------------------------------------------------- performance


def test_performance_exposes_exactly_the_approved_fields(api, alfa):
    body = api.login_as(alfa["user"]).get(PERFORMANCE).json()
    assert set(body) == {
        "average_rating",
        "ratings_count",
        "performance_points",
        "completed_rides_count",
        "categories",
        "score_distribution",
        "recent_comments",
    }
    assert set(body["categories"]) == {"punctuality", "behaviour", "safety", "driving_quality"}


def test_an_unrated_driver_reads_null_not_zero(api, alfa):
    body = api.login_as(alfa["user"]).get(PERFORMANCE).json()
    assert body["average_rating"] is None, "unrated is not badly rated"
    assert all(value is None for value in body["categories"].values())
    assert body["ratings_count"] == 0
    assert body["score_distribution"] == {"5": 0, "4": 0, "3": 0, "2": 0, "1": 0}


def test_performance_reflects_real_ratings(api, alfa, db):
    from engagement import ratings

    ride = Ride.objects.create(
        student=alfa["students"][0],
        driver=alfa["driver"],
        state=domain.RIDE_COMPLETED,
        pickup_address="a",
        pickup_latitude="26.84",
        pickup_longitude="75.56",
        dropoff_address="b",
        dropoff_latitude="26.90",
        dropoff_longitude="75.74",
    )
    Rating.objects.create(
        ride=ride,
        rated_by=alfa["students"][0].user,
        rated_user=alfa["user"],
        score=5,
        punctuality=5,
        behaviour=4,
        comment="Great driver.",
    )
    ratings.recompute_driver_performance(alfa["driver"])

    body = api.login_as(alfa["user"]).get(PERFORMANCE).json()

    assert body["average_rating"] == "5.00"
    assert body["performance_points"] == 100
    assert body["categories"]["punctuality"] == "5.00"
    assert body["categories"]["behaviour"] == "4.00"
    assert body["categories"]["safety"] is None
    assert body["score_distribution"]["5"] == 1


def test_feedback_never_identifies_the_rater(api, alfa, db):
    """A driver who can identify their critics receives fewer honest ones."""
    from engagement import ratings

    rater = alfa["students"][0]
    ride = Ride.objects.create(
        student=rater,
        driver=alfa["driver"],
        state=domain.RIDE_COMPLETED,
        pickup_address="a",
        pickup_latitude="26.84",
        pickup_longitude="75.56",
        dropoff_address="b",
        dropoff_latitude="26.90",
        dropoff_longitude="75.74",
    )
    Rating.objects.create(
        ride=ride,
        rated_by=rater.user,
        rated_user=alfa["user"],
        score=2,
        comment="Late twice this week.",
    )
    ratings.recompute_driver_performance(alfa["driver"])

    response = api.login_as(alfa["user"]).get(PERFORMANCE)
    body = response.json()
    comment = body["recent_comments"][0]

    assert set(comment) == {"comment", "score", "created_at"}
    assert comment["comment"] == "Late twice this week."
    assert rater.user.full_name not in as_text(response)
    assert rater.university_id not in as_text(response)
    assert "rated_by" not in as_text(response)


def test_another_drivers_ratings_never_appear(api, alfa, bravo, db):
    from engagement import ratings

    ride = Ride.objects.create(
        student=bravo["students"][0],
        driver=bravo["driver"],
        state=domain.RIDE_COMPLETED,
        pickup_address="a",
        pickup_latitude="26.84",
        pickup_longitude="75.56",
        dropoff_address="b",
        dropoff_latitude="26.90",
        dropoff_longitude="75.74",
    )
    Rating.objects.create(
        ride=ride,
        rated_by=bravo["students"][0].user,
        rated_user=bravo["user"],
        score=1,
        comment="Bravo was terrible.",
    )
    ratings.recompute_driver_performance(bravo["driver"])

    body = as_text(api.login_as(alfa["user"]).get(PERFORMANCE))

    assert "Bravo was terrible." not in body
    assert json.loads(body)["ratings_count"] == 0


# ---------------------------------------------------- no financial exposure


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_no_driver_endpoint_exposes_anything_financial(api, alfa, url):
    body = as_text(api.login_as(alfa["user"]).get(url))
    for term in [
        "payable_amount",
        "base_fee",
        "base_monthly_fee",
        "reduction_rate",
        "razorpay",
        "fee_statement",
        "engine_version",
        "is_paid",
    ]:
        assert term not in body


# ------------------------------------------------------ query-parameter abuse


@pytest.mark.parametrize("param", ["driver_id", "student_id", "cab_id", "id", "public_id"])
@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_supplied_identifier_cannot_widen_scope(api, alfa, bravo, param, url):
    client = api.login_as(alfa["user"])
    clean = client.get(url)
    tampered = client.get(f"{url}?{param}={bravo['driver'].public_id}")

    assert tampered.status_code == 200
    assert tampered.json() == clean.json()
    assert bravo["vehicle"].registration_number not in as_text(tampered)


# ------------------------------------------------------------ url resolution


def test_the_rating_path_is_not_shadowed_by_the_ride_detail_route():
    """`rating/` must resolve before the `/rides/<uuid>/` catch-all."""
    from django.urls import resolve, reverse

    url = reverse("ride-rating", kwargs={"public_id": "11111111-1111-1111-1111-111111111111"})
    assert url.endswith("/rating/")
    assert resolve(url).url_name == "ride-rating"


@pytest.mark.parametrize(
    "name", ["driver-dashboard", "driver-roster", "driver-route", "driver-performance"]
)
def test_the_driver_paths_resolve_without_an_identifier(name):
    from django.urls import resolve, reverse

    url = reverse(name)
    assert resolve(url).url_name == name
    assert "<" not in url and "?" not in url
