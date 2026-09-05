"""Deterministic fixed-fare calculation.

The SRS specifies **fixed pricing** and explicitly excludes AI/dynamic/surge
pricing, so this module is intentionally a pure function of distance: the same
pickup and drop-off always produce the same fare, regardless of time of day,
demand or driver availability.

Formula
-------
    distance_km = great-circle distance between pickup and drop-off
    fare        = BASE_FARE + (distance_km * PER_KM_RATE)
    fare        = max(fare, MINIMUM_FARE), rounded to 2 decimal places

Rates are module constants rather than settings because a prototype fare table
is a domain decision, not deployment configuration. Amounts are INR.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from core import geo

BASE_FARE = Decimal("30.00")
PER_KM_RATE = Decimal("12.00")
MINIMUM_FARE = Decimal("50.00")

#: Re-exported from `core.geo`, which now owns the constant. Kept as a public
#: name here because it was one before.
EARTH_RADIUS_KM = geo.EARTH_RADIUS_KM

_TWO_PLACES = Decimal("0.01")


def haversine_km(
    lat1: Decimal | float,
    lon1: Decimal | float,
    lat2: Decimal | float,
    lon2: Decimal | float,
) -> Decimal:
    """Great-circle distance in kilometres between two coordinates.

    Used instead of a Google Distance Matrix call so the prototype has no
    external dependency and no API key. When Maps is integrated in a later
    phase, only this function needs replacing — the fare formula is unchanged.

    The arithmetic moved to `core.geo.haversine_km`, which is the project's one
    geodesic implementation. This signature — four scalars rather than two
    pairs — is what the fare code reads best, so it stays.
    """
    return geo.haversine_km((lat1, lon1), (lat2, lon2))


def quote_fare(distance_km: Decimal) -> Decimal:
    """Fare for a given distance, floored at MINIMUM_FARE."""
    fare = BASE_FARE + (distance_km * PER_KM_RATE)
    fare = max(fare, MINIMUM_FARE)
    return fare.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def quote_for_trip(
    pickup_latitude: Decimal | float,
    pickup_longitude: Decimal | float,
    dropoff_latitude: Decimal | float,
    dropoff_longitude: Decimal | float,
) -> tuple[Decimal, Decimal]:
    """Return `(distance_km, fare_amount)` for a trip.

    Both values are returned so the client can show the student how the fare was
    reached — the SRS requires transparent pricing.
    """
    distance_km = haversine_km(
        pickup_latitude, pickup_longitude, dropoff_latitude, dropoff_longitude
    )
    return distance_km, quote_fare(distance_km)


def fare_breakdown(distance_km: Decimal) -> dict[str, object]:
    """Human-readable components behind a fare, for the confirmation screen."""
    distance_component = (distance_km * PER_KM_RATE).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
    return {
        "base_fare": str(BASE_FARE),
        "per_km_rate": str(PER_KM_RATE),
        "distance_km": str(distance_km),
        "distance_component": str(distance_component),
        "minimum_fare": str(MINIMUM_FARE),
        "total": str(quote_fare(distance_km)),
        "pricing_model": "FIXED",
    }
