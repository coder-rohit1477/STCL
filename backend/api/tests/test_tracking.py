"""Location persistence, retrieval, and the controlled simulated feed.

The point of these tests: every location the student sees came out of the
database, and the simulation is deterministic enough to demo and to assert on.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from core import domain
from rides import tracking
from rides.models import Ride, RideLocationPing


def location(ride: Ride) -> str:
    return f"/api/v1/driver/rides/{ride.public_id}/location/"


def simulate(ride: Ride) -> str:
    return f"/api/v1/driver/rides/{ride.public_id}/location/simulate/"


def track(ride: Ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/track/"


SAMPLE = {"latitude": "26.840000", "longitude": "75.560000"}


# ------------------------------------------------------- the pure geometry


def test_interpolate_hits_both_ends():
    start = (Decimal("26.000000"), Decimal("75.000000"))
    end = (Decimal("27.000000"), Decimal("76.000000"))

    assert tracking.interpolate(start, end, 0.0) == start
    assert tracking.interpolate(start, end, 1.0) == end


def test_interpolate_midpoint():
    start = (Decimal("26.000000"), Decimal("75.000000"))
    end = (Decimal("27.000000"), Decimal("76.000000"))
    assert tracking.interpolate(start, end, 0.5) == (
        Decimal("26.500000"),
        Decimal("75.500000"),
    )


def test_interpolate_clamps_out_of_range_fractions():
    start = (Decimal("26.000000"), Decimal("75.000000"))
    end = (Decimal("27.000000"), Decimal("76.000000"))
    assert tracking.interpolate(start, end, -5.0) == start
    assert tracking.interpolate(start, end, 99.0) == end


def test_approach_origin_sits_beyond_the_pickup():
    pickup = (Decimal("26.843100"), Decimal("75.565100"))
    dropoff = (Decimal("26.909700"), Decimal("75.742500"))
    origin = tracking.approach_origin(pickup, dropoff)

    # Roughly APPROACH_DISTANCE_KM from the pickup...
    gap = tracking.distance_km(origin, pickup)
    assert Decimal("1.5") < gap < Decimal("2.5")
    # ...and further from the drop-off than the pickup is.
    assert tracking.distance_km(origin, dropoff) > tracking.distance_km(pickup, dropoff)


def test_approach_origin_handles_a_degenerate_route():
    point = (Decimal("26.843100"), Decimal("75.565100"))
    origin = tracking.approach_origin(point, point)
    assert origin != point


def test_leg_for_state_only_tracks_rides_under_way():
    assert tracking.leg_for_state(domain.RIDE_DRIVER_ARRIVING) == "APPROACH"
    assert tracking.leg_for_state(domain.RIDE_IN_PROGRESS) == "TRIP"
    for state in (
        domain.RIDE_REQUESTED,
        domain.RIDE_ACCEPTED,
        domain.RIDE_COMPLETED,
        domain.RIDE_CANCELLED,
    ):
        assert tracking.leg_for_state(state) is None


# --------------------------------------------------- location persistence


def test_driver_location_is_persisted(api, verified_online_driver, arriving_ride):
    response = api.login_as(verified_online_driver).post(location(arriving_ride), SAMPLE)

    assert response.status_code == 201, response.content
    assert response.json()["is_simulated"] is False

    ping = RideLocationPing.objects.get(ride=arriving_ride)
    assert str(ping.latitude) == SAMPLE["latitude"]
    assert str(ping.longitude) == SAMPLE["longitude"]
    assert ping.is_simulated is False
    assert ping.recorded_at is not None


def test_multiple_pings_accumulate_in_order(api, verified_online_driver, arriving_ride):
    api.login_as(verified_online_driver)
    for offset in range(3):
        api.post(
            location(arriving_ride),
            {"latitude": f"26.84{offset}000", "longitude": "75.560000"},
        )

    pings = list(RideLocationPing.objects.filter(ride=arriving_ride).order_by("recorded_at"))
    assert len(pings) == 3
    assert [str(p.latitude) for p in pings] == [
        "26.840000",
        "26.841000",
        "26.842000",
    ]


def test_location_rejected_before_the_driver_sets_off(api, verified_online_driver, accepted_ride):
    response = api.login_as(verified_online_driver).post(location(accepted_ride), SAMPLE)
    assert response.status_code == 400
    assert "under way" in str(response.json()).lower()
    assert RideLocationPing.objects.count() == 0


def test_location_rejected_after_completion(api, verified_online_driver, completed_ride):
    response = api.login_as(verified_online_driver).post(location(completed_ride), SAMPLE)
    assert response.status_code == 400


def test_location_accepted_during_the_trip(api, verified_online_driver, in_progress_ride):
    response = api.login_as(verified_online_driver).post(location(in_progress_ride), SAMPLE)
    assert response.status_code == 201


def test_student_cannot_post_a_driver_location(api, student, arriving_ride):
    assert api.login_as(student).post(location(arriving_ride), SAMPLE).status_code == 403
    assert RideLocationPing.objects.count() == 0


def test_other_driver_cannot_post_to_your_ride(api, second_driver, arriving_ride):
    response = api.login_as(second_driver).post(location(arriving_ride), SAMPLE)
    assert response.status_code == 404
    assert RideLocationPing.objects.count() == 0


def test_unauthenticated_cannot_post_a_location(api, arriving_ride):
    assert api.post(location(arriving_ride), SAMPLE).status_code == 401


def test_malformed_coordinates_rejected(api, verified_online_driver, arriving_ride):
    api.login_as(verified_online_driver)
    response = api.post(location(arriving_ride), {"latitude": "not-a-number"})
    assert response.status_code == 400
    assert "latitude" in response.json()


# ------------------------------------------------------- the simulated feed


def test_simulated_ping_is_persisted_and_flagged(api, verified_online_driver, arriving_ride):
    response = api.login_as(verified_online_driver).post(simulate(arriving_ride))

    assert response.status_code == 201
    assert response.json()["is_simulated"] is True

    ping = RideLocationPing.objects.get(ride=arriving_ride)
    assert ping.is_simulated is True


def test_simulation_is_deterministic(api, verified_online_driver, arriving_ride):
    """The same ride from the same state must produce the same points."""
    api.login_as(verified_online_driver)
    first_run = [api.post(simulate(arriving_ride)).json() for _ in range(4)]
    coordinates = [(p["latitude"], p["longitude"]) for p in first_run]

    # Clear the trail and replay: identical sequence.
    RideLocationPing.objects.filter(ride=arriving_ride).delete()
    second_run = [api.post(simulate(arriving_ride)).json() for _ in range(4)]

    assert [(p["latitude"], p["longitude"]) for p in second_run] == coordinates


def test_simulation_walks_towards_the_pickup_on_the_approach(
    api, verified_online_driver, arriving_ride
):
    api.login_as(verified_online_driver)
    pickup = (arriving_ride.pickup_latitude, arriving_ride.pickup_longitude)

    distances = []
    for _ in range(5):
        body = api.post(simulate(arriving_ride)).json()
        point = (Decimal(body["latitude"]), Decimal(body["longitude"]))
        distances.append(tracking.distance_km(point, pickup))

    assert distances == sorted(distances, reverse=True), (
        "each approach step must get closer to the pickup"
    )


def test_simulation_walks_towards_the_destination_on_the_trip(
    api, verified_online_driver, in_progress_ride
):
    api.login_as(verified_online_driver)
    dropoff = (in_progress_ride.dropoff_latitude, in_progress_ride.dropoff_longitude)

    distances = []
    for _ in range(5):
        body = api.post(simulate(in_progress_ride)).json()
        point = (Decimal(body["latitude"]), Decimal(body["longitude"]))
        distances.append(tracking.distance_km(point, dropoff))

    assert distances == sorted(distances, reverse=True)


def test_the_trip_leg_restarts_from_the_pickup(api, verified_online_driver, arriving_ride):
    """Approach pings must not inflate progress once the trip begins."""
    api.login_as(verified_online_driver)
    for _ in range(4):
        api.post(simulate(arriving_ride))

    api.post(f"/api/v1/driver/rides/{arriving_ride.public_id}/start/")

    first_trip_point = api.post(simulate(arriving_ride)).json()
    assert Decimal(first_trip_point["latitude"]) == arriving_ride.pickup_latitude
    assert Decimal(first_trip_point["longitude"]) == arriving_ride.pickup_longitude


def test_simulation_progress_saturates_at_the_leg_end(
    api, verified_online_driver, in_progress_ride
):
    api.login_as(verified_online_driver)
    for _ in range(tracking.SIMULATION_STEPS + 4):
        api.post(simulate(in_progress_ride))

    body = api.get(track(in_progress_ride)).json()
    assert body["leg_progress"] == 1.0

    last = RideLocationPing.objects.filter(ride=in_progress_ride).first()
    assert last.latitude == in_progress_ride.dropoff_latitude


def test_simulation_rejected_when_the_ride_is_not_under_way(
    api, verified_online_driver, accepted_ride
):
    assert api.login_as(verified_online_driver).post(simulate(accepted_ride)).status_code == 400


def test_student_cannot_drive_the_simulation(api, student, arriving_ride):
    assert api.login_as(student).post(simulate(arriving_ride)).status_code == 403


# ------------------------------------------------------ location retrieval


def test_student_reads_the_latest_location(api, student, verified_online_driver, arriving_ride):
    api.login_as(verified_online_driver)
    for _ in range(3):
        api.post(simulate(arriving_ride))
    expected = RideLocationPing.objects.filter(ride=arriving_ride).first()

    api.logout_user().login_as(student)
    body = api.get(track(arriving_ride)).json()

    assert body["state"] == domain.RIDE_DRIVER_ARRIVING
    assert body["leg"] == "APPROACH"
    assert body["is_trackable"] is True
    assert Decimal(body["latest"]["latitude"]) == expected.latitude
    assert Decimal(body["latest"]["longitude"]) == expected.longitude
    assert len(body["trail"]) == 3


def test_trail_is_oldest_first_so_a_path_can_be_drawn(
    api, student, verified_online_driver, arriving_ride
):
    api.login_as(verified_online_driver)
    for _ in range(4):
        api.post(simulate(arriving_ride))

    api.logout_user().login_as(student)
    trail = api.get(track(arriving_ride)).json()["trail"]

    timestamps = [row["recorded_at"] for row in trail]
    assert timestamps == sorted(timestamps)


def test_track_reports_no_location_before_any_ping(
    api, student, verified_online_driver, arriving_ride
):
    body = api.login_as(student).get(track(arriving_ride)).json()
    assert body["latest"] is None
    assert body["trail"] == []
    assert body["distance_remaining_km"] is None


def test_track_reports_distance_remaining(api, student, verified_online_driver, arriving_ride):
    api.login_as(verified_online_driver).post(simulate(arriving_ride))

    api.logout_user().login_as(student)
    body = api.get(track(arriving_ride)).json()
    assert Decimal(body["distance_remaining_km"]) > 0


def test_track_is_not_trackable_before_the_driver_sets_off(api, student, accepted_ride):
    body = api.login_as(student).get(track(accepted_ride)).json()
    assert body["is_trackable"] is False
    assert body["leg"] is None
    assert body["leg_progress"] == 0.0


def test_track_keeps_the_trail_after_completion(
    api, student, verified_online_driver, in_progress_ride
):
    """History remains readable; it is simply no longer a live feed."""
    api.login_as(verified_online_driver)
    for _ in range(3):
        api.post(simulate(in_progress_ride))
    api.post(f"/api/v1/driver/rides/{in_progress_ride.public_id}/complete/")

    api.logout_user().login_as(student)
    body = api.get(track(in_progress_ride)).json()
    assert body["state"] == domain.RIDE_COMPLETED
    assert body["is_trackable"] is False
    assert len(body["trail"]) == 3


def test_assigned_driver_can_read_the_track(api, verified_online_driver, arriving_ride):
    api.login_as(verified_online_driver)
    api.post(simulate(arriving_ride))
    assert api.get(track(arriving_ride)).status_code == 200


def test_other_student_cannot_read_the_track(api, other_student, arriving_ride):
    assert api.login_as(other_student).get(track(arriving_ride)).status_code == 404


def test_other_driver_cannot_read_the_track(api, second_driver, arriving_ride):
    assert api.login_as(second_driver).get(track(arriving_ride)).status_code == 404


def test_unauthenticated_cannot_read_the_track(api, arriving_ride):
    assert api.get(track(arriving_ride)).status_code == 401


def test_real_and_simulated_pings_share_one_shape(
    api, student, verified_online_driver, arriving_ride
):
    """A client cannot tell the feeds apart beyond the `is_simulated` flag."""
    api.login_as(verified_online_driver)
    api.post(location(arriving_ride), SAMPLE)
    api.post(simulate(arriving_ride))

    api.logout_user().login_as(student)
    trail = api.get(track(arriving_ride)).json()["trail"]

    assert len(trail) == 2
    assert {row["is_simulated"] for row in trail} == {True, False}
    for row in trail:
        assert set(row) == {"latitude", "longitude", "recorded_at", "is_simulated"}


# ------------------------------------------------- the simulate_ride command


@pytest.mark.django_db
def test_simulate_ride_command_walks_the_whole_lifecycle(accepted_ride, capsys):
    from django.core.management import call_command

    call_command("simulate_ride", ride=str(accepted_ride.public_id), pings=3)

    ride = Ride.objects.get(pk=accepted_ride.pk)
    assert ride.state == domain.RIDE_COMPLETED
    assert ride.arriving_at is not None
    assert ride.arrived_at is not None
    assert ride.started_at is not None
    assert ride.completed_at is not None
    # Pings on both legs, all persisted.
    assert RideLocationPing.objects.filter(ride=ride).count() == 9


@pytest.mark.django_db
def test_simulate_ride_command_can_stop_early(accepted_ride):
    from django.core.management import call_command

    call_command(
        "simulate_ride",
        ride=str(accepted_ride.public_id),
        pings=2,
        until=domain.RIDE_IN_PROGRESS,
    )

    ride = Ride.objects.get(pk=accepted_ride.pk)
    assert ride.state == domain.RIDE_IN_PROGRESS
    assert ride.completed_at is None


@pytest.mark.django_db
def test_simulate_ride_command_refuses_a_ride_without_a_driver(requested_ride):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    with pytest.raises(CommandError, match="no driver"):
        call_command("simulate_ride", ride=str(requested_ride.public_id))


@pytest.mark.django_db
def test_simulate_ride_command_refuses_outside_demo_mode(accepted_ride, settings):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    settings.STCL_DEMO_MODE = False
    with pytest.raises(CommandError, match="STCL_DEMO_MODE"):
        call_command("simulate_ride", ride=str(accepted_ride.public_id))
