"""Pickup grouping and route ordering — the algorithm, with nothing else in it.

This module imports **no Django and no models**. It takes coordinates in and
returns groups out, which is what lets its tests run without a database and lets
the strategy be replaced later without touching persistence.

The rule it enforces
--------------------
Two students may share a cab only if **every** pair of students in that cab is
within the configured maximum distance of each other. That is complete-linkage
clustering, and it is chosen over the alternatives because they are all wrong
here in the same way:

    A ──3.5 km── B ──3.5 km── C

    centroid radius   = 3.5 km  -> a "radius <= 6 km" rule accepts this
    nearest neighbour = 3.5 km  -> a nearest-neighbour rule accepts this
    max pairwise A<->C = 7.0 km -> only complete linkage refuses it

Because the linkage distance between two groups is defined as the *largest*
distance between their members, a merge can never produce a group wider than the
threshold. The invariant holds by construction rather than by a check afterwards.

What it optimises, and what it does not
---------------------------------------
Groups grow bottom-up: the closest admissible pair merges, then the next. The
size cap only ever *refuses* a merge — it never rewinds an earlier one to pack a
group fuller. So eleven students standing together come out as groups of 4 and
7, not 10 and 1.

That means grouping optimises for **proximity, not seat utilisation**, and can
produce more groups — and so need more cabs — than an optimal packing would. The
trade is deliberate: loads come out balanced and routes short, the result is
explainable, and no student is ever put in a cab that is too far away merely to
fill a seat. No claim of optimal packing is made anywhere.

Determinism
-----------
Every student carries a unique `key` (their university id). Members are sorted by
it before anything runs, candidate merges are ranked by a tuple that ends in
those keys, and nearest-neighbour ties resolve to the lowest key. No dictionary
ordering, set iteration, randomness or clock reading influences the result — the
same input always produces the same groups, in the same order.

Distances come from `core.geo`, the project's one geodesic implementation, and
arrive already quantised to 0.01 km. Comparisons are therefore exact `Decimal`
comparisons, and the number a threshold is tested against is the same number the
interface will display.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from core import geo

_ZERO_KM = Decimal("0.00")


@dataclass(frozen=True)
class Member:
    """One student, reduced to what grouping actually needs.

    `key` is the caller's unique, stable identifier — the university id. It is
    the tie-breaker of last resort throughout this module, so it must be unique
    across the members passed to any one call.
    """

    key: str
    latitude: Decimal
    longitude: Decimal

    @property
    def point(self) -> tuple[Decimal, Decimal]:
        return (self.latitude, self.longitude)


@dataclass(frozen=True)
class Cluster:
    """A group of students who may share one cab.

    `members` is ordered by key. Pickup order is a separate concern — see
    `sequence_pickups` — because a group is decided by geography and capacity,
    while the order it is collected in depends on where the campus is.
    """

    members: tuple[Member, ...]
    centre: tuple[Decimal, Decimal]
    radius_km: Decimal
    diameter_km: Decimal

    @property
    def key(self) -> str:
        """Canonical identity: the lowest member key. Used for stable ordering."""
        return min(member.key for member in self.members)

    @property
    def size(self) -> int:
        return len(self.members)


@dataclass(frozen=True)
class Stop:
    """One student's place in a cab's morning run."""

    member: Member
    sequence: int
    distance_from_centre_km: Decimal
    leg_distance_km: Decimal


def build_clusters(
    members: Sequence[Member],
    *,
    max_pairwise_km: Decimal,
    max_size: int,
) -> list[Cluster]:
    """Group `members` so that no group is wider than `max_pairwise_km`.

    `max_size` caps how many students may share a group, and exists because a
    group is eventually served by one vehicle with a fixed number of seats.
    Neither limit is ever traded off against the other: a merge must satisfy
    both or it does not happen, and a student who fits nowhere is returned as a
    group of one rather than forced into a cab that is too far away or too full.

    Returns groups ordered by canonical key. Every member appears exactly once.
    """
    ordered = tuple(sorted(members, key=lambda member: member.key))
    if not ordered:
        return []

    # `max_size` gates *merges*, never membership. A member always belongs to
    # some group, alone if necessary — so a max_size of 0 or 1 yields all
    # singletons rather than nothing. Returning nothing here would erase those
    # students from the caller's accounting instead of letting it report that it
    # has no cab for them.
    points = [member.point for member in ordered]
    matrix = geo.distance_matrix(points)

    # Groups are tuples of indices into `ordered`, kept sorted so that the first
    # index of a group is also its lowest key.
    groups: list[tuple[int, ...]] = [(index,) for index in range(len(ordered))]

    while True:
        winner = _best_merge(groups, ordered, matrix, max_pairwise_km, max_size)
        if winner is None:
            break
        first, second = winner
        merged = tuple(sorted(groups[first] + groups[second]))
        groups = [
            group for index, group in enumerate(groups) if index not in (first, second)
        ]
        groups.append(merged)

    groups.sort(key=lambda group: ordered[group[0]].key)
    return [_describe(tuple(ordered[index] for index in group)) for group in groups]


def _best_merge(
    groups: list[tuple[int, ...]],
    ordered: tuple[Member, ...],
    matrix: list[list[Decimal]],
    max_pairwise_km: Decimal,
    max_size: int,
) -> tuple[int, int] | None:
    """The single best legal merge, or None when no pair may still be joined.

    Candidates are ranked by `(distance, lower key, higher key)`. Because member
    keys are unique, no two candidate pairs can produce the same tuple, so the
    winner is always unique — there is no residual coin-flip to worry about.
    """
    best_rank: tuple[Decimal, str, str] | None = None
    best_pair: tuple[int, int] | None = None

    for first in range(len(groups)):
        for second in range(first + 1, len(groups)):
            left, right = groups[first], groups[second]
            if len(left) + len(right) > max_size:
                continue
            # Complete linkage: the widest member-to-member gap between the two.
            linkage = max(matrix[a][b] for a in left for b in right)
            if linkage > max_pairwise_km:
                continue

            left_key, right_key = ordered[left[0]].key, ordered[right[0]].key
            low, high = min(left_key, right_key), max(left_key, right_key)
            rank = (linkage, low, high)
            if best_rank is None or rank < best_rank:
                best_rank, best_pair = rank, (first, second)

    return best_pair


def _describe(members: tuple[Member, ...]) -> Cluster:
    """Measure a finished group: where its centre is and how wide it is."""
    points = [member.point for member in members]
    centre = geo.centroid(points)
    return Cluster(
        members=members,
        centre=centre,
        radius_km=geo.radius_km(points, centre=centre),
        diameter_km=geo.max_pairwise_km(points),
    )


def sequence_pickups(
    cluster: Cluster,
    *,
    campus: tuple[Decimal, Decimal],
) -> tuple[Stop, ...]:
    """Order a group's stops into the run a driver actually makes.

    Starts at the student **furthest from campus** and repeatedly moves to the
    nearest student not yet collected, which is how a morning route is worked in
    practice: out to the far end, then inward with a filling cab.

    This is a nearest-neighbour heuristic, not an optimal tour — it can double
    back. It is deterministic and explainable in one sentence, which is what was
    wanted over sophistication, and each leg distance is reported so any detour
    is visible rather than hidden. Improving it later is a change to this
    function alone.

    Ties resolve to the lowest member key, at both the starting point and every
    subsequent step.
    """
    members = list(cluster.members)  # already ordered by key
    points = [member.point for member in members]

    start = geo.farthest_from(campus, points)
    order = [start]
    remaining = [index for index in range(len(members)) if index != start]

    while remaining:
        current = points[order[-1]]
        nearest = None
        nearest_gap: Decimal | None = None
        # `remaining` stays in ascending index order, which is ascending key
        # order, so a strict `<` leaves the lowest key holding a tie.
        for index in remaining:
            gap = geo.haversine_km(current, points[index])
            if nearest_gap is None or gap < nearest_gap:
                nearest, nearest_gap = index, gap
        order.append(nearest)
        remaining.remove(nearest)

    stops = []
    for position, index in enumerate(order):
        previous = points[order[position - 1]] if position else None
        stops.append(
            Stop(
                member=members[index],
                sequence=position + 1,
                distance_from_centre_km=geo.haversine_km(cluster.centre, points[index]),
                leg_distance_km=(
                    geo.haversine_km(previous, points[index]) if previous else _ZERO_KM
                ),
            )
        )
    return tuple(stops)


def route_distance_km(stops: Sequence[Stop]) -> Decimal:
    """Total distance a cab covers collecting these stops, in order."""
    return sum((stop.leg_distance_km for stop in stops), _ZERO_KM)
