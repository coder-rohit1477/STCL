"""Drivers rate the students they carry: the SRS's "vice-versa".

And the student's history says which rides they have rated, without one
request per ride.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from engagement import ratings
from engagement.models import Rating


def url(ride) -> str:
    return f"/api/v1/driver/rides/{ride.public_id}/rating/"


# ------------------------------------------------------------ authorization


def test_unauthenticated_is_refused(api, completed_ride):
    assert api.post(url(completed_ride), {"score": 4}).status_code == 401
    assert api.get(url(completed_ride)).status_code == 401


def test_a_student_cannot_use_the_driver_endpoint(api, completed_ride, student):
    assert api.login_as(student).post(url(completed_ride), {"score": 4}).status_code == 403


def test_a_driver_who_did_not_drive_it_gets_404(api, completed_ride, second_driver):
    response = api.login_as(second_driver).post(url(completed_ride), {"score": 4})
    assert response.status_code == 404
    assert api.get(url(completed_ride)).status_code == 404
    assert not Rating.objects.exists()


# ------------------------------------------------------------ the rating


def test_the_driver_rates_the_student(api, completed_ride, verified_online_driver, student):
    client = api.login_as(verified_online_driver)
    assert client.get(url(completed_ride)).json() == {"rating": None}

    response = client.post(
        url(completed_ride), {"score": 4, "punctuality": 5, "comment": "Ready at the gate."}
    )

    assert response.status_code == 201, response.content
    body = response.json()
    assert (body["score"], body["punctuality"], body["behaviour"]) == (4, 5, None)
    rating = Rating.objects.get()
    assert rating.rated_by == verified_online_driver
    assert rating.rated_user == student
    assert client.get(url(completed_ride)).json()["rating"]["id"] == body["id"]


def test_safety_and_driving_cannot_be_put_on_a_student(api, completed_ride, verified_online_driver):
    response = api.login_as(verified_online_driver).post(
        url(completed_ride), {"score": 3, "safety": 1, "driving_quality": 1}
    )
    assert response.status_code == 201
    rating = Rating.objects.get()
    assert rating.safety is None and rating.driving_quality is None


def test_the_target_cannot_be_chosen(api, completed_ride, verified_online_driver, other_student):
    api.login_as(verified_online_driver).post(
        url(completed_ride),
        {"score": 1, "rated_user": str(other_student.pk), "student": str(other_student.pk)},
    )
    assert Rating.objects.get().rated_user == completed_ride.student.user


def test_only_once(api, completed_ride, verified_online_driver):
    client = api.login_as(verified_online_driver)
    assert client.post(url(completed_ride), {"score": 4}).status_code == 201
    second = client.post(url(completed_ride), {"score": 1})
    assert second.status_code == 409
    assert second.json()["detail"] == "You have already rated this ride."
    assert Rating.objects.get().score == 4


def test_an_unfinished_ride_cannot_be_rated(api, in_progress_ride, verified_online_driver):
    response = api.login_as(verified_online_driver).post(url(in_progress_ride), {"score": 4})
    assert response.status_code == 409
    assert "only be rated once it has been completed" in response.json()["detail"]


@pytest.mark.parametrize("score", [0, 6, None, "great"])
def test_the_score_is_validated(api, completed_ride, verified_online_driver, score):
    body = {} if score is None else {"score": score}
    assert api.login_as(verified_online_driver).post(url(completed_ride), body).status_code == 400


def test_both_directions_coexist_and_stay_private(
    api_factory, completed_ride, verified_online_driver, student
):
    driver = api_factory().login_as(verified_online_driver)
    rider = api_factory().login_as(student)
    assert driver.post(url(completed_ride), {"score": 2, "comment": "Late."}).status_code == 201
    student_url = f"/api/v1/rides/{completed_ride.public_id}/rating/"
    assert rider.get(student_url).json() == {"rating": None}, "the student must not read it"
    assert rider.post(student_url, {"score": 5}).status_code == 201
    assert driver.get(url(completed_ride)).json()["rating"]["score"] == 2
    assert rider.get(student_url).json()["rating"]["score"] == 5


def test_a_student_rating_does_not_touch_the_drivers_standing(
    api, completed_ride, verified_online_driver
):
    profile = verified_online_driver.driver_profile
    api.login_as(verified_online_driver).post(url(completed_ride), {"score": 1})
    profile.refresh_from_db()
    assert profile.ratings_count == 0
    assert profile.average_rating is None


def test_the_service_refuses_a_ride_it_did_not_drive(completed_ride, second_driver):
    from rest_framework.exceptions import NotFound

    with pytest.raises(NotFound):
        ratings.submit_student_rating(
            driver=second_driver.driver_profile,
            rater=second_driver,
            public_id=completed_ride.public_id,
            score=3,
        )


# ------------------------------------------------------------ admin sees it


def test_the_admin_register_shows_how_drivers_rate_a_student(
    api, admin_api, completed_ride, verified_online_driver, student
):
    before = next(
        r for r in admin_api.get("/api/v1/admin/students/").json() if r["phone"] == student.phone
    )
    assert (before["average_rating"], before["ratings_count"]) == (None, 0)

    api.login_as(verified_online_driver).post(url(completed_ride), {"score": 3})
    after = next(
        r for r in admin_api.get("/api/v1/admin/students/").json() if r["phone"] == student.phone
    )
    assert Decimal(after["average_rating"]) == Decimal("3.00")
    assert after["ratings_count"] == 1
    assert after["ride_count"] == before["ride_count"], "the rating join must not inflate counts"


# ------------------------------------------------------------ history


def test_history_says_which_rides_i_rated(
    api, completed_ride, student, verified_online_driver, api_factory
):
    rider = api.login_as(student)
    row = rider.get("/api/v1/rides/").json()[0]
    assert row["my_rating_score"] is None

    # The driver's rating of the student is not "mine".
    api_factory().login_as(verified_online_driver).post(url(completed_ride), {"score": 1})
    assert rider.get("/api/v1/rides/").json()[0]["my_rating_score"] is None

    rider.post(f"/api/v1/rides/{completed_ride.public_id}/rating/", {"score": 5})
    assert rider.get("/api/v1/rides/").json()[0]["my_rating_score"] == 5


def test_history_costs_the_same_queries_for_one_ride_or_many(api, student, completed_ride, trip):
    from rides.models import Ride

    rider = api.login_as(student)
    with CaptureQueriesContext(connection) as one:
        rider.get("/api/v1/rides/")
    base = Ride.objects.get(pk=completed_ride.pk)
    for _ in range(5):
        Ride.objects.create(
            student=base.student,
            state="CANCELLED",
            pickup_address="A",
            pickup_latitude=base.pickup_latitude,
            pickup_longitude=base.pickup_longitude,
            dropoff_address="B",
            dropoff_latitude=base.dropoff_latitude,
            dropoff_longitude=base.dropoff_longitude,
        )
    with CaptureQueriesContext(connection) as six:
        assert len(rider.get("/api/v1/rides/").json()) == 6
    assert len(six) == len(one)


# ------------------------------------------------------------ driver trip history

HISTORY = "/api/v1/driver/rides/history/"


def test_trip_history_lists_finished_trips_with_my_score(
    api_factory, completed_ride, verified_online_driver, student
):
    driver = api_factory().login_as(verified_online_driver)
    rows = driver.get(HISTORY).json()
    assert [r["id"] for r in rows] == [str(completed_ride.public_id)]
    assert rows[0]["student"]["full_name"] == student.full_name
    assert rows[0]["my_rating_score"] is None

    # The student's rating of the driver is not the driver's own.
    api_factory().login_as(student).post(
        f"/api/v1/rides/{completed_ride.public_id}/rating/", {"score": 1}
    )
    assert driver.get(HISTORY).json()[0]["my_rating_score"] is None

    driver.post(url(completed_ride), {"score": 4})
    assert driver.get(HISTORY).json()[0]["my_rating_score"] == 4


def test_trip_history_leaves_out_rides_in_flight(api, in_progress_ride, verified_online_driver):
    assert api.login_as(verified_online_driver).get(HISTORY).json() == []


def test_trip_history_is_only_my_trips(api, completed_ride, second_driver):
    assert api.login_as(second_driver).get(HISTORY).json() == []


def test_trip_history_is_for_drivers(api, completed_ride, student):
    assert api.get(HISTORY).status_code == 401
    assert api.login_as(student).get(HISTORY).status_code == 403


def test_trip_history_costs_the_same_queries_for_one_trip_or_many(
    api, completed_ride, verified_online_driver
):
    from rides.models import Ride

    client = api.login_as(verified_online_driver)
    with CaptureQueriesContext(connection) as one:
        client.get(HISTORY)
    base = Ride.objects.get(pk=completed_ride.pk)
    for _ in range(5):
        base.pk = None
        base.public_id = uuid.uuid4()
        base.save()
        base = Ride.objects.get(pk=completed_ride.pk)
    with CaptureQueriesContext(connection) as six:
        assert len(client.get(HISTORY).json()) == 6
    assert len(six) == len(one)
