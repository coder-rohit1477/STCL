"""Canonical geodesic calculations for STCL.

Every distance, centre and proximity decision in the project comes from here.
The module exists because there were already **two** independent haversine
implementations — `rides.fares.haversine_km` and `rides.tracking.distance_km` —
and pickup clustering would have made a third. Three copies of one formula is
three chances for the fare, the tracking ETA and the cab grouping to disagree
about how far apart two points are.

Both originals were mathematically identical: the same earth radius, the same
formula, the same order of float operations and the same rounding. They are now
thin adapters over `haversine_km` below, with their public signatures unchanged,
so nothing that called them had to move.

Precision
---------
Distances are quantised to 0.01 km (10 m) **once, here**, and every caller
decides on the quantised value. That is deliberate: the number a clustering
algorithm compares against its threshold is the same number the panel prints, so
a group can never display a distance that contradicts why it was formed.

Coordinates are quantised to 6 decimal places, matching the
`DecimalField(max_digits=9, decimal_places=6)` columns they are stored in.

Straight lines, not roads
-------------------------
This is great-circle distance. A real pickup route is longer than the line
between its ends. That is the right measure for deciding *relative* proximity,
and it is what the existing fare model already uses — but a figure produced here
is as-the-crow-flies, and any UI showing one should say so rather than implying
a driving distance.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

#: Mean earth radius (IUGG). The value both original implementations used; it is
#: reproduced rather than chosen, so no existing distance moves by a centimetre.
EARTH_RADIUS_KM = 6371.0088

#: Distances are reported to 10 m, coordinates to roughly 0.1 m.
_KM_PLACES = Decimal("0.01")
_DEGREE_PLACES = Decimal("0.000001")

_ZERO_KM = Decimal("0.00")

#: A (latitude, longitude) pair. `Decimal` when it came from the database,
#: `float` when it came from a calculation — both are converted identically.
Coordinate = tuple[Decimal | float, Decimal | float]


def _quantise_km(value: float) -> Decimal:
    return Decimal(str(value)).quantize(_KM_PLACES, rounding=ROUND_HALF_UP)


def _quantise_degrees(value: float) -> Decimal:
    return Decimal(str(value)).quantize(_DEGREE_PLACES, rounding=ROUND_HALF_UP)


def haversine_km(a: Coordinate, b: Coordinate) -> Decimal:
    """Great-circle distance between two points in kilometres, to 2 dp.

    The arithmetic is reproduced from the two implementations this replaced,
    operation for operation, so every fare, ETA and route distance the project
    has ever computed is unchanged.

    The one addition is the clamp on `asin`, which is defensive rather than a
    fix for a known failure: rounding can in principle push the term fractionally
    above 1.0 for near-antipodal points, and `asin` raises `ValueError` there.
    Exactly antipodal inputs reach 1.0 cleanly and were always fine. Wherever
    the earlier code returned a value the clamp is a no-op, so results are
    bit-identical.
    """
    phi1, phi2 = math.radians(float(a[0])), math.radians(float(b[0]))
    delta_phi = phi2 - phi1
    delta_lambda = math.radians(float(b[1]) - float(a[1]))

    h = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    km = 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))
    return _quantise_km(km)


def distance_matrix(points: Sequence[Coordinate]) -> list[list[Decimal]]:
    """Symmetric N x N matrix of pairwise distances.

    The upper triangle is computed and mirrored rather than each half being
    evaluated independently. Two float evaluations with the arguments swapped
    can differ in the last bit before quantisation; mirroring makes exact
    symmetry structural rather than merely overwhelmingly likely. Clustering
    reads this matrix, and an asymmetric entry there would let a merge decision
    depend on which way round the pair happened to be visited.
    """
    size = len(points)
    matrix = [[_ZERO_KM] * size for _ in range(size)]
    for i in range(size):
        for j in range(i + 1, size):
            gap = haversine_km(points[i], points[j])
            matrix[i][j] = gap
            matrix[j][i] = gap
    return matrix


def centroid(points: Sequence[Coordinate]) -> tuple[Decimal, Decimal]:
    """The mean position of `points`, as (latitude, longitude) to 6 dp.

    A three-dimensional unit-vector mean, not an arithmetic average of latitude
    and longitude. Over a cluster a few kilometres wide the two agree to within
    millimetres, but the vector mean has no degenerate case at the antimeridian
    or the poles, and it is simply the correct answer for points on a sphere.
    """
    if not points:
        raise ValueError("centroid() requires at least one point.")

    x = y = z = 0.0
    for latitude, longitude in points:
        phi = math.radians(float(latitude))
        lam = math.radians(float(longitude))
        x += math.cos(phi) * math.cos(lam)
        y += math.cos(phi) * math.sin(lam)
        z += math.sin(phi)

    count = len(points)
    x, y, z = x / count, y / count, z / count

    mean_longitude = math.degrees(math.atan2(y, x))
    mean_latitude = math.degrees(math.atan2(z, math.hypot(x, y)))
    return _quantise_degrees(mean_latitude), _quantise_degrees(mean_longitude)


def max_pairwise_km(points: Sequence[Coordinate]) -> Decimal:
    """The largest distance between any two of `points` — a cluster's diameter.

    This is the quantity a capacity-constrained clustering rule tests against
    its threshold, and it is exactly complete-linkage distance.

    Zero for an empty or single-point set: one student is trivially within any
    threshold of themselves, so a singleton group is always valid.
    """
    if len(points) < 2:
        return _ZERO_KM
    return max(
        haversine_km(points[i], points[j])
        for i in range(len(points))
        for j in range(i + 1, len(points))
    )


def radius_km(points: Sequence[Coordinate], centre: Coordinate | None = None) -> Decimal:
    """The largest distance from `centre` to any of `points`.

    `centre` defaults to the centroid of `points`, which is what a pickup
    cluster's radius means. Zero for an empty set.
    """
    if not points:
        return _ZERO_KM
    origin = centre if centre is not None else centroid(points)
    return max(haversine_km(origin, point) for point in points)


def farthest_from(origin: Coordinate, points: Sequence[Coordinate]) -> int:
    """Index of the point in `points` furthest from `origin`.

    Ties resolve to the **lowest** index. Pickup sequencing starts from the
    student farthest from campus and works inward, so two students equidistant
    to the centimetre must not have their order decided by iteration order.
    """
    if not points:
        raise ValueError("farthest_from() requires at least one point.")

    best_index = 0
    best_distance = haversine_km(origin, points[0])
    for index in range(1, len(points)):
        distance = haversine_km(origin, points[index])
        if distance > best_distance:
            best_index, best_distance = index, distance
    return best_index
