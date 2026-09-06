"""The pickup-grouping algorithm, tested without a database.

`commute.clustering` imports no Django, so none of these take the `db` fixture
and the whole file runs in milliseconds. That is the point of the split: the
rule being protected here is a business rule, not a persistence detail.

Coordinates are built from a helper that walks a known number of kilometres
north or east of a base point, so a test says "3.5 km apart" rather than a
lat/long literal whose distance the reader has to take on trust.
"""

from __future__ import annotations

import random
from decimal import Decimal

import pytest

from commute import clustering
from commute.clustering import Member
from core import geo

SIX_KM = Decimal("6.0")

#: Jaipur, near the campus — far from a pole or the antimeridian, so a degree of
#: latitude is a stable 111.19 km and the helpers below stay readable.
BASE_LAT = Decimal("26.850000")
BASE_LON = Decimal("75.750000")

CAMPUS = (Decimal("26.843100"), Decimal("75.565100"))

#: Kilometres per degree of latitude at this latitude. Longitude degrees are
#: shorter by cos(lat), which `east` accounts for.
_KM_PER_DEG_LAT = Decimal("111.195")


def north(km: float, *, lon_offset: float = 0.0) -> tuple[Decimal, Decimal]:
    """A point `km` kilometres north of the base point."""
    latitude = BASE_LAT + (Decimal(str(km)) / _KM_PER_DEG_LAT)
    return (
        latitude.quantize(Decimal("0.000001")),
        (BASE_LON + Decimal(str(lon_offset))).quantize(Decimal("0.000001")),
    )


def member(key: str, point: tuple[Decimal, Decimal]) -> Member:
    return Member(key=key, latitude=point[0], longitude=point[1])


def line(*distances_km: float) -> list[Member]:
    """Members strung out north from the base point, keyed S01, S02, ...

    Their pairwise distance is the difference between their offsets, which makes
    a test's intent readable: `line(0, 3.5, 7)` is three students 3.5 km apart.
    """
    return [member(f"S{i:02d}", north(km)) for i, km in enumerate(distances_km, start=1)]


def keysets(clusters) -> list[list[str]]:
    return [[m.key for m in cluster.members] for cluster in clusters]


def build(members, *, max_pairwise_km=SIX_KM, max_size=10):
    return clustering.build_clusters(
        members, max_pairwise_km=max_pairwise_km, max_size=max_size
    )


# ------------------------------------------------------------------ the helper


def test_the_distance_helper_is_honest():
    """If `north` is wrong, every distance-based test below is meaningless."""
    assert geo.haversine_km(north(0), north(5)) == Decimal("5.00")
    assert geo.haversine_km(north(0), north(6)) == Decimal("6.00")


# -------------------------------------------------------------- geographic rule


def test_two_students_within_the_threshold_share_a_cab():
    assert keysets(build(line(0, 4))) == [["S01", "S02"]]


def test_two_students_beyond_the_threshold_do_not():
    assert keysets(build(line(0, 6.5))) == [["S01"], ["S02"]]


def test_the_centroid_counterexample():
    """Three students on a 7 km line must not share a cab.

    Every member is 3.5 km from the centre, so a "radius <= 6 km" rule accepts
    this, and each student's nearest neighbour is 3.5 km away, so a
    nearest-neighbour rule accepts it too. The pair S01<->S03 is 7 km apart, and
    that is what complete linkage refuses. This is the whole reason the
    invariant is pairwise.
    """
    members = line(0, 3.5, 7)

    assert geo.radius_km([m.point for m in members]) <= SIX_KM, "radius rule would pass"
    assert geo.haversine_km(members[0].point, members[1].point) <= SIX_KM
    assert geo.haversine_km(members[1].point, members[2].point) <= SIX_KM
    assert geo.haversine_km(members[0].point, members[2].point) > SIX_KM

    groups = keysets(build(members))
    assert ["S01", "S02", "S03"] not in groups
    for group in groups:
        assert not ("S01" in group and "S03" in group)


def test_a_chain_never_collapses_into_one_group():
    """A-B and B-C are each under the limit, A-C is not. Linkage must win."""
    groups = keysets(build(line(0, 5, 10)))
    for group in groups:
        assert not ("S01" in group and "S03" in group)


def test_every_member_appears_exactly_once():
    members = line(0, 1, 2, 9, 10, 20)
    seen = [key for group in keysets(build(members)) for key in group]
    assert sorted(seen) == sorted(m.key for m in members)


# ------------------------------------------------------------------- boundary


def test_exactly_six_kilometres_is_inclusive():
    """6.00 km merges: the threshold is <=, not <."""
    members = line(0, 6)
    assert geo.haversine_km(members[0].point, members[1].point) == Decimal("6.00")
    assert keysets(build(members)) == [["S01", "S02"]]


def test_six_point_zero_one_is_refused():
    members = [member("S01", north(0)), member("S02", north(6.02))]
    assert geo.haversine_km(members[0].point, members[1].point) > SIX_KM
    assert keysets(build(members)) == [["S01"], ["S02"]]


def test_quantisation_decides_the_boundary():
    """Distances are compared at the 0.01 km they are rounded to.

    6.004 km rounds down to 6.00 and merges; 6.006 rounds up to 6.01 and does
    not. The number the rule is applied to is the number a screen would show.
    """
    just_under = [member("S01", north(0)), member("S02", north(6.004))]
    just_over = [member("S01", north(0)), member("S02", north(6.006))]

    assert geo.haversine_km(just_under[0].point, just_under[1].point) == Decimal("6.00")
    assert geo.haversine_km(just_over[0].point, just_over[1].point) == Decimal("6.01")
    assert keysets(build(just_under)) == [["S01", "S02"]]
    assert keysets(build(just_over)) == [["S01"], ["S02"]]


def test_decimal_scale_does_not_affect_the_comparison():
    """Decimal("6.00") <= Decimal("6.0") — value, not representation."""
    members = line(0, 6)
    assert keysets(build(members, max_pairwise_km=Decimal("6"))) == [["S01", "S02"]]
    assert keysets(build(members, max_pairwise_km=Decimal("6.000"))) == [["S01", "S02"]]


# ------------------------------------------------------------------- capacity


def test_a_group_fills_to_exactly_its_capacity():
    members = [member(f"S{i:02d}", north(i * 0.1)) for i in range(1, 11)]
    groups = build(members, max_size=10)
    assert len(groups) == 1
    assert groups[0].size == 10


def test_eleven_students_cannot_share_one_ten_seat_cab():
    members = [member(f"S{i:02d}", north(i * 0.1)) for i in range(1, 12)]
    groups = build(members, max_size=10)

    assert len(groups) > 1
    assert all(cluster.size <= 10 for cluster in groups)
    assert sum(cluster.size for cluster in groups) == 11


def test_capacity_splits_are_balanced_rather_than_greedy():
    """A capped merge does not fill one group before starting another.

    Eleven students standing almost on top of each other come out as 4 and 7,
    not 10 and 1. That is inherent to merging bottom-up: groups grow in parallel,
    and the cap only ever refuses the merge that would break it — it never
    rewinds earlier merges to pack a group fuller.

    This is worth pinning down because it has a real consequence. Grouping
    optimises for *proximity*, not for seat utilisation, so it can produce more
    groups — and therefore need more cabs — than an optimal packing would.
    Balanced loads and shorter routes are a fair trade at this scale, but the
    behaviour is a property of the algorithm rather than an accident, so it is
    asserted rather than left to be rediscovered.
    """
    members = [member(f"S{i:02d}", north(i * 0.1)) for i in range(1, 12)]
    assert sorted(cluster.size for cluster in build(members, max_size=10)) == [4, 7]


def test_capacity_of_one_leaves_everyone_alone():
    groups = build(line(0, 0.1, 0.2), max_size=1)
    assert keysets(groups) == [["S01"], ["S02"], ["S03"]]


def test_capacity_of_zero_still_accounts_for_everyone():
    """A cap of zero refuses every merge — it does not erase the students.

    When no cab exists the caller needs to report "no vehicle for you" by name.
    If grouping returned nothing here, those students would vanish from the
    run's accounting entirely, which is the one outcome that must never happen.
    """
    assert keysets(build(line(0, 0.1), max_size=0)) == [["S01"], ["S02"]]


def test_capacity_is_never_exceeded_on_random_input():
    """A property check over seeded-random layouts — reproducible, not flaky."""
    rng = random.Random(20260906)
    for _ in range(40):
        members = [
            member(f"S{i:02d}", north(rng.uniform(0, 30), lon_offset=rng.uniform(-0.2, 0.2)))
            for i in range(1, rng.randint(2, 25))
        ]
        capacity = rng.randint(1, 8)
        for cluster in build(members, max_size=capacity):
            assert cluster.size <= capacity
            assert cluster.diameter_km <= SIX_KM


# ---------------------------------------------------------------- determinism


def test_repeated_runs_are_identical():
    members = line(0, 1, 2, 3, 9, 10, 11, 25)
    first = keysets(build(members))
    for _ in range(20):
        assert keysets(build(members)) == first


def test_input_order_does_not_change_the_result():
    """Shuffling the input must not move a single student."""
    members = line(0, 1, 2, 3, 9, 10, 11, 25)
    expected = keysets(build(members))

    rng = random.Random(4242)
    for _ in range(20):
        shuffled = members[:]
        rng.shuffle(shuffled)
        assert keysets(build(shuffled)) == expected


def test_equidistant_candidates_resolve_the_same_way_every_time():
    """Three students in a row, both gaps identical — the tie must be stable."""
    members = line(0, 2, 4)
    first = keysets(build(members, max_size=2))
    for _ in range(20):
        assert keysets(build(members, max_size=2)) == first
    # S01 holds the lowest key, so it takes the first merge.
    assert first == [["S01", "S02"], ["S03"]]


def test_clusters_come_back_in_canonical_key_order():
    groups = build(line(0, 0.5, 20, 20.5, 40))
    assert [cluster.key for cluster in groups] == sorted(c.key for c in groups)


def test_members_within_a_cluster_are_key_ordered():
    for cluster in build(line(0, 0.5, 1, 1.5)):
        assert [m.key for m in cluster.members] == sorted(m.key for m in cluster.members)


# ------------------------------------------------------------------- geometry


def test_a_cluster_reports_its_true_diameter():
    cluster = build(line(0, 2, 4))[0]
    assert cluster.diameter_km == geo.max_pairwise_km([m.point for m in cluster.members])
    assert cluster.diameter_km == Decimal("4.00")


def test_a_cluster_reports_its_centre_and_radius():
    cluster = build(line(0, 4))[0]
    assert cluster.centre == geo.centroid([m.point for m in cluster.members])
    assert cluster.radius_km == Decimal("2.00")


def test_a_singleton_has_zero_width():
    cluster = build([member("S01", north(0))])[0]
    assert cluster.size == 1
    assert cluster.diameter_km == Decimal("0.00")
    assert cluster.radius_km == Decimal("0.00")
    assert cluster.centre == north(0)


# ------------------------------------------------------------------ degenerate


def test_no_members_gives_no_clusters():
    assert build([]) == []


def test_one_member_gives_one_cluster():
    assert keysets(build([member("S01", north(0))])) == [["S01"]]


def test_co_located_students_group_together():
    members = [member(f"S{i:02d}", north(0)) for i in range(1, 5)]
    groups = build(members)
    assert len(groups) == 1
    assert groups[0].diameter_km == Decimal("0.00")


def test_everyone_far_apart_gives_all_singletons():
    assert keysets(build(line(0, 20, 40, 60))) == [["S01"], ["S02"], ["S03"], ["S04"]]


# ------------------------------------------------------------------ sequencing


def sequence(cluster):
    return clustering.sequence_pickups(cluster, campus=CAMPUS)


def test_the_route_starts_furthest_from_campus():
    """Campus is south-west, so the northernmost student is collected first."""
    cluster = build(line(0, 2, 4))[0]
    stops = sequence(cluster)
    distances = [geo.haversine_km(CAMPUS, stop.member.point) for stop in stops]
    assert distances[0] == max(distances)
    assert stops[0].member.key == "S03"


def test_the_route_then_works_inward():
    cluster = build(line(0, 2, 4))[0]
    assert [stop.member.key for stop in sequence(cluster)] == ["S03", "S02", "S01"]


def test_sequence_numbers_are_one_to_n():
    cluster = build(line(0, 1, 2, 3))[0]
    stops = sequence(cluster)
    assert [stop.sequence for stop in stops] == [1, 2, 3, 4]


def test_every_member_is_collected_exactly_once():
    cluster = build(line(0, 1, 2, 3))[0]
    stops = sequence(cluster)
    assert sorted(stop.member.key for stop in stops) == sorted(m.key for m in cluster.members)


def test_the_first_leg_is_zero():
    cluster = build(line(0, 2, 4))[0]
    assert sequence(cluster)[0].leg_distance_km == Decimal("0.00")


def test_legs_match_the_distance_between_consecutive_stops():
    cluster = build(line(0, 1, 2.5, 4))[0]
    stops = sequence(cluster)
    for previous, current in zip(stops, stops[1:], strict=False):
        expected = geo.haversine_km(previous.member.point, current.member.point)
        assert current.leg_distance_km == expected


def test_distance_from_centre_is_measured_from_the_cluster_centre():
    cluster = build(line(0, 2, 4))[0]
    for stop in sequence(cluster):
        assert stop.distance_from_centre_km == geo.haversine_km(
            cluster.centre, stop.member.point
        )


def test_sequencing_is_stable_across_runs():
    cluster = build(line(0, 1, 2, 3, 4))[0]
    first = [stop.member.key for stop in sequence(cluster)]
    for _ in range(20):
        assert [stop.member.key for stop in sequence(cluster)] == first


def test_a_start_tie_resolves_to_the_lowest_key():
    """Two students exactly as far from campus: the lower key starts the run."""
    far = geo.haversine_km(CAMPUS, north(3))
    twin_a = member("S01", north(3))
    twin_b = member("S02", north(3))
    assert geo.haversine_km(CAMPUS, twin_b.point) == far

    cluster = build([twin_a, twin_b])[0]
    assert sequence(cluster)[0].member.key == "S01"


def test_a_single_stop_route():
    cluster = build([member("S01", north(0))])[0]
    stops = sequence(cluster)
    assert len(stops) == 1
    assert stops[0].sequence == 1
    assert stops[0].leg_distance_km == Decimal("0.00")


def test_route_distance_sums_the_legs():
    cluster = build(line(0, 1, 2.5))[0]
    stops = sequence(cluster)
    assert clustering.route_distance_km(stops) == sum(
        (stop.leg_distance_km for stop in stops), Decimal("0.00")
    )


def test_route_distance_of_a_single_stop_is_zero():
    cluster = build([member("S01", north(0))])[0]
    assert clustering.route_distance_km(sequence(cluster)) == Decimal("0.00")


# -------------------------------------------------------------- the invariant


@pytest.mark.parametrize("capacity", [2, 3, 5, 10])
def test_no_cluster_ever_exceeds_the_threshold(capacity):
    rng = random.Random(99 + capacity)
    members = [
        member(f"S{i:02d}", north(rng.uniform(0, 25), lon_offset=rng.uniform(-0.15, 0.15)))
        for i in range(1, 20)
    ]
    for cluster in build(members, max_size=capacity):
        points = [m.point for m in cluster.members]
        assert geo.max_pairwise_km(points) <= SIX_KM
        assert cluster.size <= capacity
