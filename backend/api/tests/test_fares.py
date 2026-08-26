"""Fixed-fare calculation.

The SRS mandates fixed pricing and excludes surge/AI pricing, so the property
that matters most is determinism: identical input, identical fare, always.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from rides import fares

MUJ = (Decimal("26.843100"), Decimal("75.565100"))
VAISHALI = (Decimal("26.909700"), Decimal("75.742500"))


def test_distance_between_known_points_is_plausible():
    distance = fares.haversine_km(*MUJ, *VAISHALI)
    # Manipal University Jaipur to Vaishali Nagar is roughly 19 km as the crow flies.
    assert Decimal("18") < distance < Decimal("21")


def test_identical_points_are_zero_distance():
    assert fares.haversine_km(*MUJ, *MUJ) == Decimal("0.00")


def test_fare_is_deterministic():
    first = fares.quote_for_trip(*MUJ, *VAISHALI)
    second = fares.quote_for_trip(*MUJ, *VAISHALI)
    assert first == second


def test_fare_is_symmetric():
    there = fares.quote_for_trip(*MUJ, *VAISHALI)
    back = fares.quote_for_trip(*VAISHALI, *MUJ)
    assert there == back


def test_fare_follows_the_documented_formula():
    distance = Decimal("10.00")
    expected = fares.BASE_FARE + distance * fares.PER_KM_RATE
    assert fares.quote_fare(distance) == expected.quantize(Decimal("0.01"))


def test_short_trip_is_floored_at_the_minimum_fare():
    assert fares.quote_fare(Decimal("0.10")) == fares.MINIMUM_FARE
    assert fares.quote_fare(Decimal("0.00")) == fares.MINIMUM_FARE


def test_fare_increases_monotonically_with_distance():
    previous = fares.quote_fare(Decimal("2.00"))
    for km in ("5.00", "10.00", "25.00", "40.00"):
        current = fares.quote_fare(Decimal(km))
        assert current > previous
        previous = current


def test_fare_is_quantised_to_two_decimal_places():
    fare = fares.quote_fare(Decimal("7.777"))
    assert fare.as_tuple().exponent == -2


def test_breakdown_totals_match_the_quote():
    distance = Decimal("19.09")
    breakdown = fares.fare_breakdown(distance)
    assert breakdown["pricing_model"] == "FIXED"
    assert Decimal(breakdown["total"]) == fares.quote_fare(distance)
    assert Decimal(breakdown["distance_component"]) == (distance * fares.PER_KM_RATE).quantize(
        Decimal("0.01")
    )


@pytest.mark.parametrize("hour", [0, 8, 9, 18, 23])
def test_fare_does_not_depend_on_time_of_day(monkeypatch, hour):
    """No surge pricing: the clock must not influence the fare."""
    import datetime

    from django.utils import timezone

    fixed_now = datetime.datetime(2026, 8, 26, hour, 0, tzinfo=datetime.UTC)
    monkeypatch.setattr(timezone, "now", lambda: fixed_now)

    _, fare = fares.quote_for_trip(*MUJ, *VAISHALI)
    assert fare == Decimal("259.08")


def test_quote_endpoint_matches_the_library(api, student):
    trip = {
        "pickup_address": "MUJ Gate 1",
        "pickup_latitude": str(MUJ[0]),
        "pickup_longitude": str(MUJ[1]),
        "dropoff_address": "Vaishali Nagar",
        "dropoff_latitude": str(VAISHALI[0]),
        "dropoff_longitude": str(VAISHALI[1]),
    }
    body = api.login_as(student).post("/api/v1/rides/quote/", trip).json()

    distance, fare = fares.quote_for_trip(*MUJ, *VAISHALI)
    assert Decimal(body["distance_km"]) == distance
    assert Decimal(body["fare_amount"]) == fare
    assert body["currency"] == "INR"
    assert body["breakdown"]["pricing_model"] == "FIXED"


def test_quote_requires_authentication(api):
    assert api.post("/api/v1/rides/quote/", {}).status_code == 401
