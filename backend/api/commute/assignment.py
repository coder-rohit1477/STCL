"""Turning pickup groups into cab rosters, and writing them down.

`commute.clustering` decides *who groups with whom*, knowing nothing about the
database. This module is the other half: it reads who is eligible, hands plain
coordinates to that algorithm, decides which cab serves each group, and persists
the result in one transaction.

Allocation is a heuristic
-------------------------
Groups are offered cabs largest-first, and each takes the **smallest cab that
fits**. Largest-first stops a group of two from occupying the only ten-seater;
smallest-that-fits keeps the large cabs in reserve for the groups that need them.

That reasoning is why the heuristic behaves sensibly — it is **not** a proof.
No claim is made that this maximises cabs allocated, students served, or seat
utilisation, and arrangements that would serve more students certainly exist.
What it does guarantee is that it is deterministic, explainable in a sentence,
and never exceeds a vehicle's capacity. At this scale an exact search would be
affordable if optimality were ever wanted; it would replace `_allocate` alone.

Nobody is forced anywhere
-------------------------
Every eligible student ends the run either holding a seat or listed in
`unassigned` with a reason and enough context to explain it. Breaking the
distance rule or a vehicle's capacity to avoid an unassigned row is the exact
failure this design exists to prevent.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from accounts.models import StudentProfile
from commute import clustering
from commute.models import CabAssignment, ClusteringRun, PickupCluster, StudentAssignment
from core import domain, geo
from fleet.models import Vehicle

# -- why a student ended up without a seat -----------------------------------

NO_COORDINATES = "NO_COORDINATES"
NO_VEHICLE_WITH_SUFFICIENT_CAPACITY = "NO_VEHICLE_WITH_SUFFICIENT_CAPACITY"
NO_ELIGIBLE_VEHICLES = "NO_ELIGIBLE_VEHICLES"
CLUSTER_BELOW_MIN_SIZE = "CLUSTER_BELOW_MIN_SIZE"


@dataclass(frozen=True)
class Allocation:
    """One group, the cab serving it, and the order its stops are collected."""

    name: str
    cluster: clustering.Cluster
    vehicle: Vehicle
    stops: tuple[clustering.Stop, ...]


@dataclass(frozen=True)
class RecomputeResult:
    """What one run decided, whether or not it wrote anything."""

    changed: bool
    fingerprint: str
    students_considered: int
    students_assigned: int
    students_unassigned: int
    clusters_created: int
    cabs_allocated: int
    unassigned: list[dict] = field(default_factory=list)
    assignment_summary: list[dict] = field(default_factory=list)
    run: ClusteringRun | None = None


# ---------------------------------------------------------------- configuration


def current_config() -> dict:
    """The thresholds this run will use, in the shape stored on every cluster."""
    return {
        "max_pairwise_km": Decimal(str(settings.STCL_CLUSTER_MAX_PAIRWISE_KM)),
        "min_size": int(settings.STCL_CLUSTER_MIN_SIZE),
        "max_size": settings.STCL_CLUSTER_MAX_SIZE,
        "campus_latitude": Decimal(str(settings.STCL_CAMPUS_LATITUDE)),
        "campus_longitude": Decimal(str(settings.STCL_CAMPUS_LONGITUDE)),
        "algorithm_version": settings.STCL_CLUSTER_ALGORITHM_VERSION,
    }


def campus_point() -> tuple[Decimal, Decimal]:
    config = current_config()
    return (config["campus_latitude"], config["campus_longitude"])


# ---------------------------------------------------------------- eligibility


def eligible_students():
    """Active student accounts, in canonical order.

    Ordered explicitly by university id — never left to the database's default
    ordering, because grouping must not depend on how rows happen to come back.

    Verification state is deliberately not a filter: an unverified student still
    needs a way to get to campus, and verification gates a different concern.
    Students without coordinates are returned here and excluded later, so they
    are accounted for by name rather than silently dropped from the totals.
    """
    return (
        StudentProfile.objects.select_related("user")
        .filter(user__is_active=True, user__role=domain.ROLE_STUDENT)
        .order_by("university_id")
    )


def eligible_vehicles():
    """Verified cabs with verified drivers, smallest first.

    `driver.is_online` is intentionally not a criterion. Going offline is a
    per-shift decision about accepting single rides; a commute roster is durable
    and must not dissolve because a driver closed the app.

    Ordered by capacity then registration number, which is exactly the order
    `_allocate` consumes them in — smallest sufficient cab first, ties resolved
    by a stable natural key.
    """
    return (
        Vehicle.objects.select_related("driver", "driver__user")
        .filter(
            is_cab=True,
            is_active=True,
            verification_state=domain.VERIFICATION_VERIFIED,
            driver__verification_state=domain.VERIFICATION_VERIFIED,
        )
        .order_by("seat_capacity", "registration_number")
    )


def _has_coordinates(student: StudentProfile) -> bool:
    return student.home_latitude is not None and student.home_longitude is not None


# ---------------------------------------------------------------- allocation


def _allocate(clusters, vehicles, *, min_size):
    """Offer each group a cab, largest group first, smallest sufficient cab.

    Returns `(allocations, unplaced)` where allocations pair a cluster with a
    vehicle and unplaced pairs a cluster with the reason it got nothing.
    """
    ordered = sorted(clusters, key=lambda cluster: (-cluster.size, cluster.key))
    free = list(vehicles)  # already smallest-capacity-first
    allocations: list[tuple[clustering.Cluster, Vehicle]] = []
    unplaced: list[tuple[clustering.Cluster, str]] = []

    for cluster in ordered:
        if cluster.size < min_size:
            unplaced.append((cluster, CLUSTER_BELOW_MIN_SIZE))
            continue
        chosen = next((v for v in free if v.seat_capacity >= cluster.size), None)
        if chosen is None:
            reason = NO_ELIGIBLE_VEHICLES if not vehicles else NO_VEHICLE_WITH_SUFFICIENT_CAPACITY
            unplaced.append((cluster, reason))
            continue
        free.remove(chosen)
        allocations.append((cluster, chosen))

    # `allocations` is already in `ordered`'s sequence, which is the canonical
    # one — so cab labels and stored rows come out stable without re-sorting.
    return allocations, unplaced


def _name_for(cluster: clustering.Cluster, position: int) -> str:
    """Label a group after the nearest configured landmark, else number it."""
    landmarks = settings.STCL_PICKUP_LANDMARKS or []
    if not landmarks:
        return f"Cluster {position:02d}"

    nearest = min(
        landmarks,
        key=lambda landmark: geo.haversine_km(
            cluster.centre,
            (Decimal(str(landmark["latitude"])), Decimal(str(landmark["longitude"]))),
        ),
    )
    return str(nearest["name"])


# ---------------------------------------------------------------- fingerprint


def _json_default(value):
    """Render types `json` cannot, deterministically.

    `format(value, "f")` rather than `str(value)` so a Decimal can never reach
    the hash in scientific notation — `str(Decimal("1E+2"))` is "1E+2", which
    would hash differently from the "100" an equal value might produce.
    """
    if isinstance(value, Decimal):
        return format(value, "f")
    raise TypeError(f"{type(value).__name__} is not serialisable in a fingerprint.")


def canonical_json(payload) -> str:
    """A byte-stable rendering of `payload`.

    `sort_keys` fixes object key order, the separators strip incidental
    whitespace, and `ensure_ascii` keeps the output independent of locale. Lists
    are already built in a deterministic order by the caller; `None` renders as
    `null`. Two payloads representing the same decision always produce the same
    string.
    """
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=_json_default,
    )


def _fingerprint(payload) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _decision_payload(config, allocations, students, unassigned) -> dict:
    """Everything a run would write, in a form that can be hashed.

    This is the whole persisted decision — configuration, cluster geometry,
    membership and order, vehicle *and* driver identity, every derived distance,
    and the unassigned set. Two runs share a fingerprint if and only if writing
    them would produce identical rows, so a skipped rewrite can never leave a
    stale column behind.

    Identity is `public_id` rather than a natural key: a public id cannot be
    edited, so correcting a typo in a licence number or university id does not
    trigger a pointless rebuild and a churn of new ids. Natural keys are used
    for ordering and for the readable audit summary instead.
    """
    return {
        "config": {
            "algorithm_version": config["algorithm_version"],
            "max_pairwise_km": config["max_pairwise_km"],
            "min_size": config["min_size"],
            "max_size": config["max_size"],
            "campus_latitude": config["campus_latitude"],
            "campus_longitude": config["campus_longitude"],
        },
        "clusters": [
            {
                "name": allocation.name,
                "centre_latitude": allocation.cluster.centre[0],
                "centre_longitude": allocation.cluster.centre[1],
                "radius_km": allocation.cluster.radius_km,
                "diameter_km": allocation.cluster.diameter_km,
                "vehicle": str(allocation.vehicle.public_id),
                "driver": str(allocation.vehicle.driver.public_id),
                "stops": [
                    {
                        "student": str(students[stop.member.key].public_id),
                        "pickup_sequence": stop.sequence,
                        "distance_from_centre_km": stop.distance_from_centre_km,
                        "leg_distance_km": stop.leg_distance_km,
                    }
                    for stop in allocation.stops
                ],
            }
            for allocation in allocations
        ],
        "unassigned": sorted(
            (
                {"student": entry["student_public_id"], "reason": entry["reason"]}
                for entry in unassigned
            ),
            key=lambda entry: (entry["student"], entry["reason"]),
        ),
    }


# ---------------------------------------------------------------- the run


def _plan(config):
    """Work out the whole decision without touching a single row.

    Split out from `recompute` so the calculation can be inspected, fingerprinted
    and dry-run without any chance of a partial write.
    """
    students = list(eligible_students())
    placeable = [student for student in students if _has_coordinates(student)]
    by_key = {student.university_id: student for student in placeable}

    unassigned: list[dict] = [
        {
            "student_public_id": str(student.public_id),
            "university_id": student.university_id,
            "full_name": student.user.full_name,
            "reason": NO_COORDINATES,
            "context": {"home_address": student.home_address or None},
        }
        for student in students
        if not _has_coordinates(student)
    ]

    vehicles = list(eligible_vehicles())
    if config["max_size"] is not None:
        max_size = int(config["max_size"])
    elif vehicles:
        max_size = max(vehicle.seat_capacity for vehicle in vehicles)
    else:
        max_size = 0

    members = [
        clustering.Member(
            key=student.university_id,
            latitude=student.home_latitude,
            longitude=student.home_longitude,
        )
        for student in placeable
    ]
    clusters = clustering.build_clusters(
        members, max_pairwise_km=config["max_pairwise_km"], max_size=max_size
    )
    allocated, unplaced = _allocate(clusters, vehicles, min_size=config["min_size"])

    campus = (config["campus_latitude"], config["campus_longitude"])
    allocations = [
        Allocation(
            name=_name_for(cluster, position),
            cluster=cluster,
            vehicle=vehicle,
            stops=clustering.sequence_pickups(cluster, campus=campus),
        )
        for position, (cluster, vehicle) in enumerate(allocated, start=1)
    ]

    largest_cab_seats = max((v.seat_capacity for v in vehicles), default=0)
    for cluster, reason in unplaced:
        for member in cluster.members:
            student = by_key[member.key]
            unassigned.append(
                {
                    "student_public_id": str(student.public_id),
                    "university_id": student.university_id,
                    "full_name": student.user.full_name,
                    "reason": reason,
                    "context": {
                        "cluster_size": cluster.size,
                        "cluster_diameter_km": cluster.diameter_km,
                        "largest_eligible_cab_seats": largest_cab_seats,
                        "isolated": cluster.size == 1,
                    },
                }
            )

    unassigned.sort(key=lambda entry: entry["university_id"])
    return students, by_key, allocations, unassigned


def _summarise(allocations, unassigned) -> list[dict]:
    """A readable account of the run, in natural keys.

    Kept because a recompute rebuilds the cluster tables from nothing, so this
    is the only record of what an earlier run decided.
    """
    return [
        {
            "cluster": allocation.name,
            "cab": allocation.vehicle.registration_number,
            "driver": allocation.vehicle.driver.user.full_name,
            "licence_number": allocation.vehicle.driver.licence_number,
            "seats": allocation.vehicle.seat_capacity,
            "occupied": len(allocation.stops),
            "diameter_km": format(allocation.cluster.diameter_km, "f"),
            "route_km": format(clustering.route_distance_km(allocation.stops), "f"),
            "stops": [
                {
                    "sequence": stop.sequence,
                    "university_id": stop.member.key,
                    "distance_from_centre_km": format(stop.distance_from_centre_km, "f"),
                    "leg_distance_km": format(stop.leg_distance_km, "f"),
                }
                for stop in allocation.stops
            ],
        }
        for allocation in allocations
    ]


@transaction.atomic
def recompute(*, actor=None, dry_run: bool = False) -> RecomputeResult:
    """Regroup every eligible student and write the result.

    Safe to run repeatedly. The decision is always computed — it is cheap and
    pure — and the fingerprint decides only whether anything needs writing. When
    it matches the previous run, not one cluster, cab or seat row is touched.

    Rebuilding deletes the existing clusters rather than deactivating them, so
    the tables cannot grow without bound and a rerun leaves exactly the rows the
    algorithm just decided on. Deleting a cluster cascades to its cab assignment
    and then to its seats; the PROTECTed vehicle and driver rows are never on
    that path. `ClusteringRun` keeps the history the delete removes.

    `dry_run` computes and returns everything while writing nothing at all,
    including no audit row.
    """
    config = current_config()
    students, by_key, allocations, unassigned = _plan(config)

    fingerprint = _fingerprint(_decision_payload(config, allocations, by_key, unassigned))

    # Round-trip the reasons through the same canonical rendering used for
    # storage, so what a caller reads is exactly what lands in the audit row —
    # Decimals become strings once, in one place, rather than differing between
    # the returned result and the persisted one.
    unassigned = json.loads(canonical_json(unassigned))

    previous = ClusteringRun.objects.order_by("-computed_at", "-pk").first()
    changed = previous is None or previous.result_fingerprint != fingerprint

    assigned_count = sum(len(allocation.stops) for allocation in allocations)
    summary = _summarise(allocations, unassigned)

    result_kwargs = {
        "changed": changed,
        "fingerprint": fingerprint,
        "students_considered": len(students),
        "students_assigned": assigned_count,
        "students_unassigned": len(unassigned),
        "clusters_created": len(allocations),
        "cabs_allocated": len(allocations),
        "unassigned": unassigned,
        "assignment_summary": summary,
    }

    if dry_run:
        return RecomputeResult(**result_kwargs, run=None)

    if changed:
        # Cascades through CabAssignment to StudentAssignment.
        PickupCluster.objects.all().delete()
        _persist(config, allocations, by_key)

    run = ClusteringRun.objects.create(
        computed_at=timezone.now(),
        algorithm_version=config["algorithm_version"],
        config_snapshot=_config_snapshot(config),
        result_fingerprint=fingerprint,
        changed=changed,
        students_considered=len(students),
        students_assigned=assigned_count,
        students_unassigned=len(unassigned),
        clusters_created=len(allocations),
        cabs_allocated=len(allocations),
        unassigned=unassigned,
        assignment_summary=summary,
        triggered_by=actor,
    )
    return RecomputeResult(**result_kwargs, run=run)


def _config_snapshot(config) -> dict:
    """The config in a JSON-safe shape, stored on every cluster and run."""
    return json.loads(canonical_json(config))


def _persist(config, allocations, students) -> None:
    """Write the clusters, their cabs and their seats, in allocation order."""
    now = timezone.now()
    snapshot = _config_snapshot(config)

    for position, allocation in enumerate(allocations, start=1):
        cluster = allocation.cluster
        record = PickupCluster.objects.create(
            name=allocation.name,
            centre_latitude=cluster.centre[0],
            centre_longitude=cluster.centre[1],
            radius_km=cluster.radius_km,
            diameter_km=cluster.diameter_km,
            algorithm_version=config["algorithm_version"],
            config_snapshot=snapshot,
            computed_at=now,
        )
        cab = CabAssignment.objects.create(
            cluster=record,
            vehicle=allocation.vehicle,
            driver=allocation.vehicle.driver,
            label=f"Cab {position:02d}",
        )
        for stop in allocation.stops:
            StudentAssignment.objects.create(
                student=students[stop.member.key],
                cab_assignment=cab,
                pickup_sequence=stop.sequence,
                distance_from_centre_km=stop.distance_from_centre_km,
                leg_distance_km=stop.leg_distance_km,
            )


# ---------------------------------------------------------------- verification


def verify() -> list[str]:
    """Re-check the invariants against what is actually stored.

    Returns a list of problems, empty when everything holds. Run after a write
    so a bug surfaces as a reported failure rather than a quietly wrong roster.
    """
    config = current_config()
    problems: list[str] = []

    for cluster in PickupCluster.objects.all().order_by("name"):
        cab = cluster.cab_assignments.filter(is_active=True).select_related("vehicle").first()
        if cab is None:
            problems.append(f"{cluster.name}: no active cab assignment")
            continue

        seats = list(
            cab.student_assignments.filter(is_active=True)
            .select_related("student")
            .order_by("pickup_sequence")
        )
        points = [
            (seat.student.home_latitude, seat.student.home_longitude) for seat in seats
        ]

        widest = geo.max_pairwise_km(points)
        if widest > config["max_pairwise_km"]:
            problems.append(
                f"{cluster.name}: {widest} km across exceeds {config['max_pairwise_km']} km"
            )
        if widest != cluster.diameter_km:
            problems.append(
                f"{cluster.name}: stored diameter {cluster.diameter_km} != actual {widest}"
            )
        if len(seats) > cab.vehicle.seat_capacity:
            problems.append(
                f"{cluster.name}: {len(seats)} students in {cab.vehicle.seat_capacity} seats"
            )
        if len(seats) < config["min_size"]:
            problems.append(f"{cluster.name}: {len(seats)} students is below the minimum")

        expected = list(range(1, len(seats) + 1))
        actual = [seat.pickup_sequence for seat in seats]
        if actual != expected:
            problems.append(f"{cluster.name}: pickup sequence {actual} is not {expected}")

    duplicated = (
        StudentAssignment.objects.filter(is_active=True)
        .values("student__university_id")
        .annotate(seats=Count("pk"))
        .filter(seats__gt=1)
        .order_by("student__university_id")
    )
    for row in duplicated:
        problems.append(
            f"student {row['student__university_id']} holds {row['seats']} active seats"
        )

    return problems
