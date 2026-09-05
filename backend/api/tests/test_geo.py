"""The canonical geodesic module.

Three things are being protected here.

1. **Correctness** — the distances are right, checked against values that can be
   derived independently rather than against whatever the code happened to
   return.
2. **Delegation** — `rides.fares.haversine_km` and `rides.tracking.distance_km`
   now call this module, and every fare, ETA and route distance the project
   computes must be unchanged to the last digit.
3. **Determinism** — clustering will make grouping decisions from these numbers.
   Anything that varies between runs, or between a pair visited in one order and
   the other, would make a cab roster depend on iteration order.

No database is touched, so none of these tests take the `db` fixture.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from core import geo
from rides import fares, tracking

# Real Jaipur coordinates — the same ones seed_demo and the mobile app use.
MUJ = (Decimal("26.843100"), Decimal("75.565100"))
VAISHALI = (Decimal("26.909700"), Decimal("75.742500"))
STATION = (Decimal("26.919600"), Decimal("75.788700"))
MANSAROVAR = (Decimal("26.850500"), Decimal("75.762800"))
JAGATPURA = (Decimal("26.818000"), Decimal("75.848000"))

#: A spread deliberately wider than STCL's own data — equator, prime meridian,
#: southern hemisphere and a far-eastern longitude — so the delegation check
#: covers more than one corner of the globe.
COORDINATE_TABLE = [
    MUJ,
    VAISHALI,
    STATION,
    MANSAROVAR,
    JAGATPURA,
    (Decimal("0.000000"), Decimal("0.000000")),
    (Decimal("1.000000"), Decimal("0.000000")),
    (Decimal("-33.868800"), Decimal("151.209300")),
]


# --------------------------------------------------------------- correctness


def test_identical_points_are_zero_apart():
    assert geo.haversine_km(MUJ, MUJ) == Decimal("0.00")


def test_distance_is_symmetric():
    """Exactly equal, not approximately — clustering compares these directly."""
    assert geo.haversine_km(MUJ, VAISHALI) == geo.haversine_km(VAISHALI, MUJ)


def test_one_degree_of_latitude_at_the_equator():
    """R x 1 degree in radians = 6371.0088 x 0.0174533 = 111.195 km.

    An anchor derived from the earth radius rather than copied from the code,
    so a wrong radius or a wrong formula fails here.
    """
    assert geo.haversine_km((0, 0), (1, 0)) == Decimal("111.20")


def test_a_known_jaipur_distance_is_plausible():
    """MUJ to Vaishali Nagar is about 19 km as the crow flies."""
    gap = geo.haversine_km(MUJ, VAISHALI)
    assert Decimal("19.0") <= gap <= Decimal("19.2")


def test_jaipur_distances_are_pinned():
    """Exact anchors: a refactor that shifts a fare by a paisa fails here."""
    assert geo.haversine_km(MUJ, VAISHALI) == Decimal("19.09")
    assert geo.haversine_km(MUJ, STATION) == Decimal("23.75")


def test_distance_across_the_antimeridian():
    """0.2 degrees of longitude at the equator, not 359.8."""
    assert geo.haversine_km((0, 179.9), (0, -179.9)) == Decimal("22.24")


def test_antipodal_points_do_not_raise():
    """Half the circumference. The asin clamp makes this safe at the limit."""
    assert geo.haversine_km((0, 0), (0, 180)) == Decimal("20015.11")
    assert geo.haversine_km((90, 0), (-90, 0)) == Decimal("20015.11")


def test_result_is_a_decimal_with_two_places():
    gap = geo.haversine_km(MUJ, VAISHALI)
    assert isinstance(gap, Decimal)
    assert gap.as_tuple().exponent == -2


def test_float_and_decimal_inputs_agree():
    """Coordinates arrive as Decimal from the database and float from maths."""
    as_float = (float(MUJ[0]), float(MUJ[1]))
    assert geo.haversine_km(as_float, VAISHALI) == geo.haversine_km(MUJ, VAISHALI)


# ---------------------------------------------------------------- delegation


@pytest.mark.parametrize("a", COORDINATE_TABLE)
@pytest.mark.parametrize("b", COORDINATE_TABLE)
def test_fares_haversine_delegates_exactly(a, b):
    """The fare's distance is unchanged for every pair in the table."""
    assert fares.haversine_km(a[0], a[1], b[0], b[1]) == geo.haversine_km(a, b)


@pytest.mark.parametrize("a", COORDINATE_TABLE)
@pytest.mark.parametrize("b", COORDINATE_TABLE)
def test_tracking_distance_delegates_exactly(a, b):
    """Tracking, ETA, route distance and subscription route matching, unchanged."""
    assert tracking.distance_km(a, b) == geo.haversine_km(a, b)


def test_the_two_entry_points_agree_with_each_other():
    """Guards against a future divergence, not a present one.

    Both now delegate to `geo`, so today this holds trivially. It is kept
    because the failure it catches is someone later giving one of them its own
    formula again — which is exactly the state this module was created to end.
    """
    for a in COORDINATE_TABLE:
        for b in COORDINATE_TABLE:
            assert fares.haversine_km(a[0], a[1], b[0], b[1]) == tracking.distance_km(a, b)


def test_earth_radius_constant_is_unchanged():
    """A different radius would move every fare the project has ever quoted."""
    assert geo.EARTH_RADIUS_KM == 6371.0088
    assert fares.EARTH_RADIUS_KM == geo.EARTH_RADIUS_KM


# -------------------------------------------------------------------- matrix


def test_matrix_is_square():
    matrix = geo.distance_matrix(COORDINATE_TABLE)
    assert len(matrix) == len(COORDINATE_TABLE)
    assert all(len(row) == len(COORDINATE_TABLE) for row in matrix)


def test_matrix_diagonal_is_zero():
    matrix = geo.distance_matrix(COORDINATE_TABLE)
    assert all(matrix[i][i] == Decimal("0.00") for i in range(len(matrix)))


def test_matrix_is_exactly_symmetric():
    """`==`, not `approx`. Mirroring the upper triangle is what guarantees it."""
    matrix = geo.distance_matrix(COORDINATE_TABLE)
    for i in range(len(matrix)):
        for j in range(len(matrix)):
            assert matrix[i][j] == matrix[j][i]


def test_matrix_entries_match_the_pairwise_call():
    points = [MUJ, VAISHALI, STATION, MANSAROVAR]
    matrix = geo.distance_matrix(points)
    for i, a in enumerate(points):
        for j, b in enumerate(points):
            assert matrix[i][j] == geo.haversine_km(a, b)


def test_matrix_of_no_points_is_empty():
    assert geo.distance_matrix([]) == []


def test_matrix_of_one_point_is_a_single_zero():
    assert geo.distance_matrix([MUJ]) == [[Decimal("0.00")]]


# ------------------------------------------------------------------ centroid


def test_centroid_of_one_point_is_that_point():
    assert geo.centroid([VAISHALI]) == (VAISHALI[0], VAISHALI[1])


def test_centroid_of_two_points_is_the_midpoint():
    assert geo.centroid([(0, 0), (0, 2)]) == (Decimal("0.000000"), Decimal("1.000000"))


def test_centroid_of_a_symmetric_square_is_its_centre():
    corners = [(1, 1), (1, -1), (-1, 1), (-1, -1)]
    assert geo.centroid(corners) == (Decimal("0.000000"), Decimal("0.000000"))


def test_centroid_of_no_points_is_an_error():
    with pytest.raises(ValueError, match="at least one point"):
        geo.centroid([])


def test_centroid_is_quantised_to_six_places():
    latitude, longitude = geo.centroid([MUJ, VAISHALI, STATION])
    assert latitude.as_tuple().exponent == -6
    assert longitude.as_tuple().exponent == -6


def test_centroid_lies_among_its_points():
    """A centre outside the spread of its members would be a sign error."""
    points = [MUJ, VAISHALI, STATION, MANSAROVAR, JAGATPURA]
    latitude, longitude = geo.centroid(points)
    assert min(p[0] for p in points) <= latitude <= max(p[0] for p in points)
    assert min(p[1] for p in points) <= longitude <= max(p[1] for p in points)


# ---------------------------------------------------------------- aggregates


def test_max_pairwise_of_empty_and_singleton_is_zero():
    assert geo.max_pairwise_km([]) == Decimal("0.00")
    assert geo.max_pairwise_km([MUJ]) == Decimal("0.00")


def test_max_pairwise_finds_the_widest_pair():
    points = [MUJ, VAISHALI, STATION]
    assert geo.max_pairwise_km(points) == geo.haversine_km(MUJ, STATION)


def test_max_pairwise_equals_the_largest_matrix_entry():
    matrix = geo.distance_matrix(COORDINATE_TABLE)
    largest = max(cell for row in matrix for cell in row)
    assert geo.max_pairwise_km(COORDINATE_TABLE) == largest


def test_max_pairwise_is_the_cluster_diameter_rule():
    """The invariant clustering will enforce: a tight group is under threshold."""
    tight = [VAISHALI, (Decimal("26.915000"), Decimal("75.750000"))]
    assert geo.max_pairwise_km(tight) <= Decimal("6.0")
    assert geo.max_pairwise_km([MUJ, STATION]) > Decimal("6.0")


def test_radius_of_empty_is_zero():
    assert geo.radius_km([]) == Decimal("0.00")


def test_radius_is_measured_from_the_centroid_by_default():
    points = [MUJ, VAISHALI, STATION]
    centre = geo.centroid(points)
    assert geo.radius_km(points) == max(geo.haversine_km(centre, p) for p in points)


def test_radius_accepts_an_explicit_centre():
    points = [VAISHALI, STATION]
    assert geo.radius_km(points, centre=MUJ) == geo.haversine_km(MUJ, STATION)


def test_farthest_from_returns_the_furthest_index():
    points = [VAISHALI, STATION, MANSAROVAR]
    assert geo.farthest_from(MUJ, points) == 1


def test_farthest_from_breaks_ties_on_the_lowest_index():
    """Two points equidistant from the origin: order must not depend on chance."""
    equidistant = [(0, 1), (0, -1), (1, 0)]
    assert geo.farthest_from((0, 0), equidistant) == 0


def test_farthest_from_of_no_points_is_an_error():
    with pytest.raises(ValueError, match="at least one point"):
        geo.farthest_from(MUJ, [])


# --------------------------------------------------------------- determinism


def test_repeated_runs_are_identical():
    """No RNG, no set or dict iteration, no clock — same input, same output."""
    first = geo.distance_matrix(COORDINATE_TABLE)
    for _ in range(10):
        assert geo.distance_matrix(COORDINATE_TABLE) == first


def test_centroid_is_stable_across_runs():
    first = geo.centroid(COORDINATE_TABLE)
    assert all(geo.centroid(COORDINATE_TABLE) == first for _ in range(10))


def test_matrix_does_not_depend_on_input_order():
    """Reversing the input permutes the matrix; it does not change the values."""
    forward = geo.distance_matrix(COORDINATE_TABLE)
    backward = geo.distance_matrix(list(reversed(COORDINATE_TABLE)))
    size = len(COORDINATE_TABLE)
    for i in range(size):
        for j in range(size):
            assert backward[i][j] == forward[size - 1 - i][size - 1 - j]


# ---------------------------------------------------------------- regression


def test_fare_quotes_are_unchanged():
    """The fare is the most visible consumer; it must not move by a paisa."""
    trips = [(MUJ, VAISHALI), (VAISHALI, STATION), (MUJ, JAGATPURA)]
    expected = [
        (Decimal("19.09"), Decimal("259.08")),
        (Decimal("4.71"), Decimal("86.52")),
        (Decimal("28.21"), Decimal("368.52")),
    ]
    for (pickup, dropoff), want in zip(trips, expected, strict=True):
        assert fares.quote_for_trip(pickup[0], pickup[1], dropoff[0], dropoff[1]) == want


def test_subscription_route_matching_still_works():
    """`Subscription.matches_route` compares through `tracking.distance_km`."""
    from payments.models import Subscription

    plan = Subscription(
        pickup_latitude=MUJ[0],
        pickup_longitude=MUJ[1],
        dropoff_latitude=VAISHALI[0],
        dropoff_longitude=VAISHALI[1],
    )
    assert plan.matches_route(
        pickup_latitude=MUJ[0],
        pickup_longitude=MUJ[1],
        dropoff_latitude=VAISHALI[0],
        dropoff_longitude=VAISHALI[1],
    )
    assert not plan.matches_route(
        pickup_latitude=STATION[0],
        pickup_longitude=STATION[1],
        dropoff_latitude=VAISHALI[0],
        dropoff_longitude=VAISHALI[1],
    )
