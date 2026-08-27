"""The map layer and ETA.

These tests hold two lines:

* the map adds **no** source of truth — every coordinate it draws comes from a
  persisted `RideLocationPing`
* the payload never claims to be Google Maps, or traffic-aware, unless it is
"""

from __future__ import annotations

import urllib.parse
from decimal import Decimal

import pytest
from django.test import override_settings

from core import domain
from rides import maps
from rides.models import RideLocationPing

PICKUP = (Decimal("26.843100"), Decimal("75.565100"))
DROPOFF = (Decimal("26.909700"), Decimal("75.742500"))


def track_url(ride) -> str:
    return f"/api/v1/rides/{ride.public_id}/track/"


def simulate_url(ride) -> str:
    return f"/api/v1/driver/rides/{ride.public_id}/location/simulate/"


# ------------------------------------------------------------------- ETA


def test_eta_scales_with_distance():
    near = maps.eta_minutes(Decimal("2"))
    far = maps.eta_minutes(Decimal("20"))
    assert near is not None and far is not None
    assert far > near


def test_eta_matches_the_documented_speed():
    # 22 km at 22 km/h is one hour.
    assert maps.eta_minutes(Decimal("22")) == 60


def test_eta_is_never_under_a_minute():
    assert maps.eta_minutes(Decimal("0.05")) == maps.MINIMUM_ETA_MINUTES


def test_eta_is_zero_at_the_destination():
    assert maps.eta_minutes(Decimal("0")) == 0


def test_eta_is_none_without_a_distance():
    assert maps.eta_minutes(None) is None


def test_eta_is_deterministic():
    assert maps.eta_minutes(Decimal("7.5")) == maps.eta_minutes(Decimal("7.5"))


def test_the_payload_declares_the_eta_basis(api, student, arriving_ride):
    body = api.login_as(student).get(track_url(arriving_ride)).json()
    assert body["eta_basis"] == "ESTIMATE_FIXED_SPEED"
    # Nothing in the payload claims traffic awareness.
    assert "traffic" not in str(body).lower()


# ------------------------------------------------------------- canvas plan


def test_canvas_projects_into_the_unit_square():
    plan = maps.canvas_plan(pickup=PICKUP, dropoff=DROPOFF)

    for point in (plan["pickup"], plan["dropoff"]):
        assert 0.0 <= point["x"] <= 1.0
        assert 0.0 <= point["y"] <= 1.0


def test_canvas_flips_latitude_for_screen_coordinates():
    """The more northerly point must sit higher on the canvas."""
    plan = maps.canvas_plan(pickup=PICKUP, dropoff=DROPOFF)
    # DROPOFF is further north, so its y must be smaller.
    assert plan["dropoff"]["y"] < plan["pickup"]["y"]


def test_canvas_handles_a_degenerate_route():
    plan = maps.canvas_plan(pickup=PICKUP, dropoff=PICKUP)
    assert 0.0 <= plan["pickup"]["x"] <= 1.0
    assert 0.0 <= plan["pickup"]["y"] <= 1.0


def test_canvas_includes_the_driver_and_trail():
    trail = [PICKUP, (Decimal("26.87"), Decimal("75.65"))]
    plan = maps.canvas_plan(pickup=PICKUP, dropoff=DROPOFF, driver=trail[-1], trail=trail)
    assert plan["driver"] is not None
    assert len(plan["trail"]) == 2


def test_canvas_omits_the_driver_before_any_ping():
    plan = maps.canvas_plan(pickup=PICKUP, dropoff=DROPOFF)
    assert plan["driver"] is None
    assert plan["trail"] == []


# ------------------------------------------------------- Google Static Maps


def test_no_static_url_without_a_key():
    assert maps.static_map_url(pickup=PICKUP, dropoff=DROPOFF) is None
    assert maps.maps_configured() is False
    assert maps.map_mode() == domain.MAP_MODE_CANVAS


@override_settings(GOOGLE_MAPS_API_KEY="test-maps-key")
def test_a_key_switches_the_mode_to_google():
    assert maps.maps_configured() is True
    assert maps.map_mode() == domain.MAP_MODE_GOOGLE_STATIC


@override_settings(GOOGLE_MAPS_API_KEY="test-maps-key")
def test_the_static_url_is_well_formed():
    url = maps.static_map_url(
        pickup=PICKUP,
        dropoff=DROPOFF,
        driver=(Decimal("26.87"), Decimal("75.65")),
        trail=[PICKUP, (Decimal("26.86"), Decimal("75.60"))],
    )
    assert url is not None
    assert url.startswith(maps.STATIC_MAPS_URL)

    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert query["key"] == ["test-maps-key"]
    assert query["size"] == [maps.STATIC_MAP_SIZE]

    markers = query["markers"]
    assert any("label:P" in marker for marker in markers)
    assert any("label:D" in marker for marker in markers)
    assert any("label:C" in marker for marker in markers)

    # The path runs pickup -> trail -> dropoff.
    path = query["path"][0]
    assert path.startswith("weight:4|color:0x1d4ed8ff|")
    assert f"{PICKUP[0]},{PICKUP[1]}" in path
    assert f"{DROPOFF[0]},{DROPOFF[1]}" in path


@override_settings(GOOGLE_MAPS_API_KEY="test-maps-key")
def test_the_static_url_omits_the_driver_marker_before_any_ping():
    url = maps.static_map_url(pickup=PICKUP, dropoff=DROPOFF)
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert not any("label:C" in marker for marker in query["markers"])


@override_settings(GOOGLE_MAPS_API_KEY="test-maps-key")
def test_the_track_payload_switches_to_google(api, student, arriving_ride):
    body = api.login_as(student).get(track_url(arriving_ride)).json()

    assert body["map"]["mode"] == domain.MAP_MODE_GOOGLE_STATIC
    assert body["map"]["is_google"] is True
    assert body["map"]["static_url"].startswith(maps.STATIC_MAPS_URL)
    # The canvas plan is still supplied, so a client can fall back offline.
    assert body["map"]["canvas"]["pickup"] is not None


def test_the_track_payload_labels_the_fallback(api, student, arriving_ride):
    body = api.login_as(student).get(track_url(arriving_ride)).json()

    assert body["map"]["mode"] == domain.MAP_MODE_CANVAS
    assert body["map"]["is_google"] is False
    assert body["map"]["static_url"] is None


# ------------------------------------------- the map has no own truth source


def test_the_map_driver_position_comes_from_a_persisted_ping(
    api, student, verified_online_driver, arriving_ride
):
    api.login_as(verified_online_driver)
    api.post(simulate_url(arriving_ride))

    ping = RideLocationPing.objects.filter(ride=arriving_ride).first()

    api.logout_user().login_as(student)
    body = api.get(track_url(arriving_ride)).json()

    # The map's driver point is a projection of exactly that row.
    assert Decimal(body["latest"]["latitude"]) == ping.latitude
    expected = maps.canvas_plan(
        pickup=(arriving_ride.pickup_latitude, arriving_ride.pickup_longitude),
        dropoff=(arriving_ride.dropoff_latitude, arriving_ride.dropoff_longitude),
        driver=(ping.latitude, ping.longitude),
        trail=[(ping.latitude, ping.longitude)],
    )
    assert body["map"]["canvas"]["driver"] == expected["driver"]


def test_no_pings_means_no_driver_on_the_map(api, student, arriving_ride):
    body = api.login_as(student).get(track_url(arriving_ride)).json()

    assert body["latest"] is None
    assert body["map"]["canvas"]["driver"] is None
    assert body["eta_minutes"] is None


def test_the_map_moves_only_when_the_backend_does(
    api, student, verified_online_driver, arriving_ride
):
    api.login_as(verified_online_driver)
    api.post(simulate_url(arriving_ride))

    api.logout_user().login_as(student)
    first = api.get(track_url(arriving_ride)).json()

    # Polling again with no new ping must return the same position.
    unchanged = api.get(track_url(arriving_ride)).json()
    assert unchanged["map"]["canvas"]["driver"] == first["map"]["canvas"]["driver"]

    # A new ping moves it.
    api.logout_user().login_as(verified_online_driver)
    api.post(simulate_url(arriving_ride))
    api.logout_user().login_as(student)
    moved = api.get(track_url(arriving_ride)).json()
    assert moved["map"]["canvas"]["driver"] != first["map"]["canvas"]["driver"]


def test_the_simulated_feed_is_still_deterministic(api, verified_online_driver, arriving_ride):
    """Phase 2's determinism must survive the map layer."""
    api.login_as(verified_online_driver)
    first = [api.post(simulate_url(arriving_ride)).json() for _ in range(4)]
    coordinates = [(p["latitude"], p["longitude"]) for p in first]

    RideLocationPing.objects.filter(ride=arriving_ride).delete()
    second = [api.post(simulate_url(arriving_ride)).json() for _ in range(4)]

    assert [(p["latitude"], p["longitude"]) for p in second] == coordinates


def test_route_distance_is_the_whole_trip(api, student, arriving_ride):
    body = api.login_as(student).get(track_url(arriving_ride)).json()
    expected = maps.route_distance_km(arriving_ride)
    assert Decimal(body["route_distance_km"]) == expected


# ----------------------------------------------------------- authorization


def test_the_student_gets_the_map(api, student, arriving_ride):
    assert api.login_as(student).get(track_url(arriving_ride)).status_code == 200


def test_the_assigned_driver_gets_the_map(api, verified_online_driver, arriving_ride):
    body = api.login_as(verified_online_driver).get(track_url(arriving_ride)).json()
    assert body["map"]["mode"] == domain.MAP_MODE_CANVAS


def test_an_authorised_guardian_gets_the_map(api, guardian_link, arriving_ride):
    body = api.login_as(guardian_link.user).get(track_url(arriving_ride)).json()
    assert body["map"]["canvas"]["pickup"] is not None
    assert "eta_minutes" in body


def test_a_revoked_guardian_gets_no_map(api, guardian_link, arriving_ride):
    """Phase 3 authorization must still gate the Phase 4 map."""
    guardian_link.can_view_live_location = False
    guardian_link.save(update_fields=["can_view_live_location"])

    assert api.login_as(guardian_link.user).get(track_url(arriving_ride)).status_code == 403


def test_an_unlinked_guardian_gets_no_map(api, other_guardian_user, arriving_ride):
    assert api.login_as(other_guardian_user).get(track_url(arriving_ride)).status_code == 404


def test_another_student_gets_no_map(api, other_student, arriving_ride):
    assert api.login_as(other_student).get(track_url(arriving_ride)).status_code == 404


def test_unauthenticated_gets_no_map(api, arriving_ride):
    assert api.get(track_url(arriving_ride)).status_code == 401


@pytest.mark.parametrize("fixture_name", ["requested_ride", "accepted_ride"])
def test_a_ride_not_under_way_has_no_leg_but_still_maps(api, student, request, fixture_name):
    """The route is drawable before the driver sets off; the driver is not."""
    ride = request.getfixturevalue(fixture_name)
    body = api.login_as(student).get(track_url(ride)).json()

    assert body["is_trackable"] is False
    assert body["leg"] is None
    assert body["map"]["canvas"]["pickup"] is not None
    assert body["map"]["canvas"]["dropoff"] is not None
    assert body["map"]["canvas"]["driver"] is None
