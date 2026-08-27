"""Driver location tracking, including the controlled simulated feed.

Two ways a location reaches the database, both through the same table and the
same shape:

1. **A real device** posts its GPS to `POST /driver/rides/<id>/location/`.
   Persisted with `is_simulated=False`.
2. **The simulated feed** advances one deterministic step along the ride's route
   and persists it with `is_simulated=True`.

The simulation is *controlled*, not random: the next point is a pure function of
the ride's route and how many simulated steps that leg already has. Calling it
twice from the same state produces the same two points, in the same order, every
run — which is what makes it demonstrable and testable.

Google Maps replaces `interpolate` and `approach_origin` with real routing
later; nothing else in the stack changes, because the persisted rows are already
plain lat/long samples.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

from core import domain

#: Simulated steps per leg. Step 0 is the leg's origin; STEPS is its end.
SIMULATION_STEPS = 8

#: How far from the pickup the driver "starts" when they set off, in km.
APPROACH_DISTANCE_KM = 2.0

_SIX_PLACES = Decimal("0.000001")
_EARTH_RADIUS_KM = 6371.0088


def _q(value: float | Decimal) -> Decimal:
    """Quantise to the 6 decimal places the model stores."""
    return Decimal(str(float(value))).quantize(_SIX_PLACES, rounding=ROUND_HALF_UP)


def interpolate(
    start: tuple[Decimal, Decimal],
    end: tuple[Decimal, Decimal],
    fraction: float,
) -> tuple[Decimal, Decimal]:
    """Point `fraction` of the way from `start` to `end` (0.0 → start, 1.0 → end).

    Straight-line interpolation in lat/long space. Over a few kilometres this is
    visually indistinguishable from a road route, and it keeps the prototype free
    of a routing API.
    """
    fraction = max(0.0, min(1.0, fraction))
    lat = float(start[0]) + (float(end[0]) - float(start[0])) * fraction
    lon = float(start[1]) + (float(end[1]) - float(start[1])) * fraction
    return _q(lat), _q(lon)


def approach_origin(
    pickup: tuple[Decimal, Decimal],
    dropoff: tuple[Decimal, Decimal],
    distance_km: float = APPROACH_DISTANCE_KM,
) -> tuple[Decimal, Decimal]:
    """Where the driver is when they set off towards `pickup`.

    Placed `distance_km` beyond the pickup on the far side from the drop-off, so
    the approach leg and the trip leg run in roughly the same direction and the
    trail reads as one continuous journey. Deterministic — no randomness.
    """
    lat1, lon1 = float(pickup[0]), float(pickup[1])
    lat2, lon2 = float(dropoff[0]), float(dropoff[1])

    # Unit vector pointing from drop-off towards pickup, then continue past it.
    delta_lat = lat1 - lat2
    delta_lon = (lon1 - lon2) * math.cos(math.radians(lat1))
    magnitude = math.hypot(delta_lat, delta_lon)

    if magnitude == 0:
        # Degenerate route; offset due south so there is still a visible leg.
        degrees = distance_km / 111.32
        return _q(lat1 - degrees), _q(lon1)

    degrees = distance_km / 111.32
    lat = lat1 + (delta_lat / magnitude) * degrees
    lon = lon1 + (delta_lon / magnitude) * degrees / max(math.cos(math.radians(lat1)), 1e-9)
    return _q(lat), _q(lon)


def distance_km(
    a: tuple[Decimal, Decimal],
    b: tuple[Decimal, Decimal],
) -> Decimal:
    """Great-circle distance in km between two points, to 2 decimal places."""
    phi1, phi2 = math.radians(float(a[0])), math.radians(float(b[0]))
    delta_phi = phi2 - phi1
    delta_lambda = math.radians(float(b[1]) - float(a[1]))
    h = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    km = 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(h))
    return Decimal(str(km)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def leg_for_state(state: str) -> str | None:
    """Which leg of the journey a ride state is on.

    `APPROACH` — driver heading to the pickup point.
    `TRIP`     — driver carrying the student to the destination.
    `None`     — nothing to track (not yet under way, or already finished).
    """
    if state == domain.RIDE_DRIVER_ARRIVING:
        return "APPROACH"
    if state == domain.RIDE_IN_PROGRESS:
        return "TRIP"
    return None


def leg_endpoints(ride) -> tuple[tuple[Decimal, Decimal], tuple[Decimal, Decimal]]:
    """Start and end coordinates of the ride's current leg."""
    pickup = (ride.pickup_latitude, ride.pickup_longitude)
    dropoff = (ride.dropoff_latitude, ride.dropoff_longitude)
    leg = leg_for_state(ride.state)

    if leg == "APPROACH":
        return approach_origin(pickup, dropoff), pickup
    if leg == "TRIP":
        return pickup, dropoff
    raise ValueError(f"Ride in state {ride.state} has no trackable leg.")


def next_simulated_point(ride, steps_taken: int) -> tuple[Decimal, Decimal, float]:
    """The next point on the current leg, given how many steps it already has.

    Returns `(latitude, longitude, progress)` where progress is 0.0–1.0 along
    this leg. The first call for a leg returns its origin, so the trail always
    starts where the driver actually was.
    """
    start, end = leg_endpoints(ride)
    step = min(steps_taken, SIMULATION_STEPS)
    progress = step / SIMULATION_STEPS
    latitude, longitude = interpolate(start, end, progress)
    return latitude, longitude, progress


def leg_progress(ride, steps_taken: int) -> float:
    """Progress along the current leg as a 0.0–1.0 fraction."""
    if leg_for_state(ride.state) is None:
        return 0.0
    return min(steps_taken, SIMULATION_STEPS) / SIMULATION_STEPS
