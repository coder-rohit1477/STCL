"""Turning pickup groups into stored cab rosters.

Where `test_clustering.py` protects the grouping rule, this file protects
everything around it: who is eligible, which cab serves a group, what gets
written, what happens on a rerun, and what a student is told when there is no
seat for them.

The fingerprint tests are the load-bearing ones. A recompute skips writing when
the fingerprint matches, so anything the fingerprint fails to cover is a column
that can silently go stale — which is why there is a test for the driver behind
a vehicle changing, and one for a student moving house without changing groups.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from accounts.models import DriverProfile, StudentProfile
from commute import assignment
from commute.models import CabAssignment, ClusteringRun, PickupCluster, StudentAssignment
from core import domain, geo
from fleet.models import Vehicle

User = get_user_model()

BASE_LAT = Decimal("26.850000")
BASE_LON = Decimal("75.750000")
_KM_PER_DEG_LAT = Decimal("111.195")


def north(km: float) -> tuple[Decimal, Decimal]:
    latitude = BASE_LAT + (Decimal(str(km)) / _KM_PER_DEG_LAT)
    return latitude.quantize(Decimal("0.000001")), BASE_LON


# ------------------------------------------------------------------ factories


@pytest.fixture
def make_student(db):
    counter = {"n": 0}

    def _make(km: float | None = None, *, active: bool = True) -> StudentProfile:
        counter["n"] += 1
        index = counter["n"]
        user = User.objects.create_user(
            phone=f"+9198000{index:05d}",
            password="demo-pass-1234",
            full_name=f"Student {index:02d}",
            role=domain.ROLE_STUDENT,
            is_active=active,
        )
        point = north(km) if km is not None else (None, None)
        return StudentProfile.objects.create(
            user=user,
            university_id=f"MUJ{index:07d}",
            home_address=f"Stop {index}",
            home_latitude=point[0],
            home_longitude=point[1],
        )

    return _make


@pytest.fixture
def make_cab(db):
    counter = {"n": 0}

    def _make(
        seats: int = 10,
        *,
        is_cab: bool = True,
        vehicle_active: bool = True,
        vehicle_verified: bool = True,
        driver_verified: bool = True,
    ) -> Vehicle:
        counter["n"] += 1
        index = counter["n"]
        user = User.objects.create_user(
            phone=f"+9197000{index:05d}",
            password="demo-pass-1234",
            full_name=f"Driver {index:02d}",
            role=domain.ROLE_DRIVER,
        )
        driver = DriverProfile.objects.create(
            user=user,
            licence_number=f"RJ14-D-{index:04d}",
            verification_state=(
                domain.VERIFICATION_VERIFIED if driver_verified else domain.VERIFICATION_PENDING
            ),
        )
        return Vehicle.objects.create(
            driver=driver,
            registration_number=f"RJ14-CB-{index:04d}",
            make="Tata",
            model="Winger",
            seat_capacity=seats,
            is_cab=is_cab,
            is_active=vehicle_active,
            verification_state=(
                domain.VERIFICATION_VERIFIED if vehicle_verified else domain.VERIFICATION_PENDING
            ),
        )

    return _make


def rosters() -> dict[str, list[str]]:
    """`{registration_number: [university_id in pickup order]}`."""
    out = {}
    for cab in CabAssignment.objects.select_related("vehicle").all():
        seats = cab.student_assignments.select_related("student").order_by("pickup_sequence")
        out[cab.vehicle.registration_number] = [s.student.university_id for s in seats]
    return out


# ---------------------------------------------------------------- happy path


def test_a_run_writes_clusters_cabs_and_seats(make_student, make_cab):
    make_cab(seats=10)
    for km in (0, 1, 2):
        make_student(km)

    result = assignment.recompute()

    assert result.changed is True
    assert result.clusters_created == 1
    assert result.cabs_allocated == 1
    assert result.students_assigned == 3
    assert result.students_unassigned == 0
    assert PickupCluster.objects.count() == 1
    assert CabAssignment.objects.count() == 1
    assert StudentAssignment.objects.count() == 3
    assert assignment.verify() == []


def test_stored_geometry_matches_the_students(make_student, make_cab):
    make_cab(seats=10)
    for km in (0, 2, 4):
        make_student(km)
    assignment.recompute()

    cluster = PickupCluster.objects.get()
    assert cluster.diameter_km == Decimal("4.00")
    assert cluster.radius_km == Decimal("2.00")
    assert cluster.computed_at is not None
    assert cluster.config_snapshot["max_pairwise_km"] == "6.0"


def test_pickup_sequence_starts_furthest_from_campus(make_student, make_cab, settings):
    make_cab(seats=10)
    for km in (0, 2, 4):
        make_student(km)
    assignment.recompute()

    seats = list(StudentAssignment.objects.select_related("student").order_by("pickup_sequence"))
    campus = (settings.STCL_CAMPUS_LATITUDE, settings.STCL_CAMPUS_LONGITUDE)
    gaps = [
        geo.haversine_km(campus, (s.student.home_latitude, s.student.home_longitude)) for s in seats
    ]
    assert gaps[0] == max(gaps)
    assert [s.pickup_sequence for s in seats] == [1, 2, 3]
    assert seats[0].leg_distance_km == Decimal("0.00")


def test_students_too_far_apart_get_separate_cabs(make_student, make_cab):
    make_cab(seats=10)
    make_cab(seats=10)
    make_student(0)
    make_student(1)
    make_student(30)

    assignment.recompute()

    assert PickupCluster.objects.count() == 2
    assert sorted(len(v) for v in rosters().values()) == [1, 2]
    assert assignment.verify() == []


# ---------------------------------------------------------------- allocation


def test_the_smallest_sufficient_cab_is_chosen(make_student, make_cab):
    make_cab(seats=10)
    small = make_cab(seats=4)
    for km in (0, 0.5, 1):
        make_student(km)

    assignment.recompute()

    cab = CabAssignment.objects.select_related("vehicle").get()
    assert cab.vehicle == small, "a 3-student group should not take the 10-seater"


def test_large_cabs_are_kept_for_large_groups(make_student, make_cab):
    big = make_cab(seats=10)
    small = make_cab(seats=3)
    for km in (0, 0.2, 0.4, 0.6, 0.8, 1.0):  # one group of 6
        make_student(km)
    for km in (40, 40.2):  # a distant pair
        make_student(km)

    assignment.recompute()

    by_size = {len(v): k for k, v in rosters().items()}
    assert by_size[6] == big.registration_number
    assert by_size[2] == small.registration_number


def test_a_group_larger_than_every_cab_is_left_unassigned(make_student, make_cab):
    make_cab(seats=2)
    for km in (0, 0.2, 0.4):
        make_student(km)

    result = assignment.recompute()

    # Capacity caps the group at 2, so one student has no seat.
    assert result.students_unassigned >= 1
    assert all(
        cab.occupied_seats <= cab.vehicle.seat_capacity
        for cab in CabAssignment.objects.select_related("vehicle")
    )
    assert assignment.verify() == []


def test_more_groups_than_cabs_leaves_some_unassigned(make_student, make_cab):
    make_cab(seats=10)
    make_student(0)
    make_student(1)
    make_student(40)
    make_student(80)

    result = assignment.recompute()

    assert result.cabs_allocated == 1
    assert result.students_unassigned == 2
    reasons = {entry["reason"] for entry in result.unassigned}
    assert reasons == {assignment.NO_VEHICLE_WITH_SUFFICIENT_CAPACITY}


def test_no_cabs_at_all_reports_that_reason(make_student):
    make_student(0)
    make_student(1)

    result = assignment.recompute()

    assert result.cabs_allocated == 0
    assert result.students_assigned == 0
    assert {e["reason"] for e in result.unassigned} == {assignment.NO_ELIGIBLE_VEHICLES}


def test_allocation_is_stable_across_runs(make_student, make_cab):
    make_cab(seats=10)
    make_cab(seats=6)
    for km in (0, 0.5, 1, 1.5):
        make_student(km)
    for km in (40, 40.5):
        make_student(km)

    assignment.recompute()
    first = rosters()
    for _ in range(3):
        assignment.recompute()
        assert rosters() == first


# ------------------------------------------------------------- minimum size


def test_a_lone_student_still_gets_a_cab(make_student, make_cab, settings):
    """MIN_SIZE is 1: living far from everyone must not deny a commute."""
    assert settings.STCL_CLUSTER_MIN_SIZE == 1
    make_cab(seats=10)
    make_student(0)

    result = assignment.recompute()

    assert result.students_assigned == 1
    assert result.students_unassigned == 0


def test_a_lone_student_is_served_only_after_larger_groups(make_student, make_cab):
    """Leftover capacity, never ahead of a full group."""
    make_cab(seats=10)  # exactly one cab
    for km in (0, 0.5, 1):
        make_student(km)
    make_student(60)  # the isolated one

    result = assignment.recompute()

    assert result.students_assigned == 3
    assert [e["reason"] for e in result.unassigned] == [
        assignment.NO_VEHICLE_WITH_SUFFICIENT_CAPACITY
    ]
    assert result.unassigned[0]["context"]["isolated"] is True


def test_raising_the_minimum_excludes_singletons(make_student, make_cab, settings):
    settings.STCL_CLUSTER_MIN_SIZE = 2
    make_cab(seats=10)
    make_cab(seats=10)
    make_student(0)
    make_student(1)
    make_student(60)

    result = assignment.recompute()

    assert result.students_assigned == 2
    assert [e["reason"] for e in result.unassigned] == [assignment.CLUSTER_BELOW_MIN_SIZE]


# ---------------------------------------------------------------- eligibility


@pytest.mark.parametrize(
    "kwargs",
    [
        {"is_cab": False},
        {"vehicle_active": False},
        {"vehicle_verified": False},
        {"driver_verified": False},
    ],
    ids=["not-a-cab", "inactive-vehicle", "unverified-vehicle", "unverified-driver"],
)
def test_ineligible_cabs_are_not_used(make_student, make_cab, kwargs):
    make_cab(seats=10, **kwargs)
    make_student(0)
    make_student(1)

    result = assignment.recompute()

    assert result.cabs_allocated == 0
    assert CabAssignment.objects.count() == 0


def test_an_offline_but_verified_driver_is_still_used(make_student, make_cab):
    """Going offline is about single rides. A commute roster is durable."""
    vehicle = make_cab(seats=10)
    assert vehicle.driver.is_online is False
    make_student(0)
    make_student(1)

    result = assignment.recompute()

    assert result.cabs_allocated == 1


def test_a_student_without_coordinates_is_accounted_for(make_student, make_cab):
    """Never silently dropped — they appear in the totals with a reason."""
    make_cab(seats=10)
    make_student(0)
    make_student(1)
    make_student(None)

    result = assignment.recompute()

    assert result.students_considered == 3
    assert result.students_assigned == 2
    assert result.students_unassigned == 1
    assert result.students_assigned + result.students_unassigned == result.students_considered
    entry = result.unassigned[0]
    assert entry["reason"] == assignment.NO_COORDINATES
    assert entry["context"]["home_address"] == "Stop 3"


@pytest.mark.parametrize(
    "cabs,coords",
    [
        ([], [0, 1]),
        ([], [0, 40]),
        ([10], [0, 1, 40, 80]),
        ([2], [0, 0.2, 0.4]),
        ([10, 4], [0, 1, 2, 40, 41, 90]),
        ([10], [0, 1, None]),
        ([], [None, None]),
    ],
    ids=[
        "no-cabs",
        "no-cabs-spread",
        "too-few-cabs",
        "too-small-cab",
        "mixed",
        "missing-coords",
        "no-cabs-no-coords",
    ],
)
def test_every_student_is_either_assigned_or_explained(make_student, make_cab, cabs, coords):
    """The partition invariant: nobody may fall out of the accounting.

    assigned + unassigned must always equal considered, and every unassigned
    student must carry a reason. This is the check that catches a whole class of
    bug where a student silently disappears — an early return, an empty group
    list, a filter that drops a row without recording it.
    """
    for seats in cabs:
        make_cab(seats=seats)
    for km in coords:
        make_student(km)

    result = assignment.recompute()

    assert result.students_assigned + result.students_unassigned == result.students_considered
    assert result.students_considered == len(coords)
    assert len(result.unassigned) == result.students_unassigned
    assert all(entry["reason"] for entry in result.unassigned)
    assert all(entry["university_id"] for entry in result.unassigned)

    seated = set(
        StudentAssignment.objects.filter(is_active=True).values_list(
            "student__university_id", flat=True
        )
    )
    explained = {entry["university_id"] for entry in result.unassigned}
    assert seated.isdisjoint(explained), "nobody is both seated and unassigned"
    assert len(seated | explained) == result.students_considered


def test_an_inactive_student_is_not_considered(make_student, make_cab):
    make_cab(seats=10)
    make_student(0)
    make_student(1)
    make_student(2, active=False)

    result = assignment.recompute()

    assert result.students_considered == 2
    assert result.students_assigned == 2


# ---------------------------------------------------------------- fingerprint


def test_an_unchanged_rerun_writes_no_rows(make_student, make_cab):
    make_cab(seats=10)
    for km in (0, 1, 2):
        make_student(km)

    first = assignment.recompute()
    ids = set(PickupCluster.objects.values_list("public_id", flat=True))

    second = assignment.recompute()

    assert second.changed is False
    assert second.fingerprint == first.fingerprint
    assert set(PickupCluster.objects.values_list("public_id", flat=True)) == ids
    assert PickupCluster.objects.count() == 1
    assert StudentAssignment.objects.count() == 3


def test_an_unchanged_rerun_still_records_an_audit_row(make_student, make_cab):
    make_cab(seats=10)
    make_student(0)
    make_student(1)

    assignment.recompute()
    assignment.recompute()

    runs = list(ClusteringRun.objects.order_by("computed_at", "pk"))
    assert [run.changed for run in runs] == [True, False]


def test_changing_the_driver_behind_a_vehicle_changes_the_fingerprint(make_student, make_cab):
    """The hole that a vehicle-only fingerprint would have left.

    The roster is unchanged in every visible way except who is driving. If the
    fingerprint ignored driver identity, the rerun would be skipped and the
    stored CabAssignment would keep pointing at the previous driver forever.
    """
    vehicle = make_cab(seats=10)
    make_student(0)
    make_student(1)
    first = assignment.recompute()

    replacement = make_cab(seats=10).driver
    vehicle.driver = replacement
    vehicle.save(update_fields=["driver"])

    second = assignment.recompute()

    assert second.fingerprint != first.fingerprint
    assert second.changed is True
    assert CabAssignment.objects.get(vehicle=vehicle).driver == replacement


def test_moving_a_student_changes_the_fingerprint_even_within_one_group(make_student, make_cab):
    """Membership and order identical, geometry different.

    A fingerprint over membership alone would skip the rewrite and leave the
    stored centre, radius, diameter and leg distances describing where the
    student used to live.
    """
    make_cab(seats=10)
    make_student(0)
    mover = make_student(1)
    first = assignment.recompute()
    before = PickupCluster.objects.get().diameter_km

    mover.home_latitude = north(3)[0]
    mover.save(update_fields=["home_latitude"])

    second = assignment.recompute()

    assert second.fingerprint != first.fingerprint
    assert second.changed is True
    assert PickupCluster.objects.get().diameter_km != before
    assert rosters() == {"RJ14-CB-0001": ["MUJ0000002", "MUJ0000001"]}


def test_changing_configuration_changes_the_fingerprint(make_student, make_cab, settings):
    """Tightening the threshold splits a group, which changes the decision.

    Only *allocated* groups are persisted, and there is one cab here, so the
    split shows up as one stored cluster plus one unassigned student rather than
    two stored clusters.
    """
    make_cab(seats=10)
    make_student(0)
    make_student(5)
    first = assignment.recompute()
    assert first.students_assigned == 2

    settings.STCL_CLUSTER_MAX_PAIRWISE_KM = Decimal("3.0")
    second = assignment.recompute()

    assert second.fingerprint != first.fingerprint
    assert second.students_assigned == 1, "5 km apart is over the new 3 km limit"
    assert second.students_unassigned == 1
    assert PickupCluster.objects.count() == 1
    assert PickupCluster.objects.get().diameter_km == Decimal("0.00")


def test_adding_a_student_changes_the_fingerprint(make_student, make_cab):
    make_cab(seats=10)
    make_student(0)
    make_student(1)
    first = assignment.recompute()

    make_student(2)
    second = assignment.recompute()

    assert second.fingerprint != first.fingerprint
    assert second.students_assigned == 3


def test_the_fingerprint_ignores_edits_that_change_no_decision(make_student, make_cab):
    """Identity is by public_id, so renaming somebody rebuilds nothing."""
    vehicle = make_cab(seats=10)
    student = make_student(0)
    make_student(1)
    first = assignment.recompute()

    student.user.full_name = "Renamed Person"
    student.user.save(update_fields=["full_name"])
    vehicle.colour = "Silver"
    vehicle.save(update_fields=["colour"])

    second = assignment.recompute()

    assert second.fingerprint == first.fingerprint
    assert second.changed is False


# ------------------------------------------------------- canonical json


def test_canonical_json_is_key_order_independent():
    left = assignment.canonical_json({"b": 1, "a": 2})
    right = assignment.canonical_json({"a": 2, "b": 1})
    assert left == right == '{"a":2,"b":1}'


def test_canonical_json_renders_decimals_without_exponents():
    rendered = assignment.canonical_json({"km": Decimal("1E+2"), "gap": Decimal("6.00")})
    assert '"km":"100"' in rendered
    assert '"gap":"6.00"' in rendered


def test_canonical_json_handles_nulls():
    assert assignment.canonical_json({"a": None}) == '{"a":null}'


def test_canonical_json_output_is_valid_json():
    payload = {"a": Decimal("1.50"), "b": [1, None, "x"], "c": {"d": True}}
    assert json.loads(assignment.canonical_json(payload))["a"] == "1.50"


def test_canonical_json_refuses_types_it_cannot_render_stably():
    with pytest.raises(TypeError):
        assignment.canonical_json({"when": object()})


# ------------------------------------------------------------- reruns / state


def test_a_rerun_replaces_pre_existing_assignments(make_student, make_cab):
    """No partial-unique constraint may be tripped by rebuilding."""
    make_cab(seats=10)
    make_cab(seats=10)
    for km in (0, 1, 2):
        make_student(km)
    assignment.recompute()

    moved = StudentProfile.objects.order_by("university_id").first()
    moved.home_latitude = north(50)[0]
    moved.save(update_fields=["home_latitude"])

    assignment.recompute()

    assert StudentAssignment.objects.filter(is_active=True).count() == 3
    assert PickupCluster.objects.count() == 2
    assert assignment.verify() == []


def test_a_rerun_does_not_delete_vehicles_or_drivers(make_student, make_cab):
    """The rebuild path must never reach a PROTECTed row."""
    make_cab(seats=10)
    make_student(0)
    make_student(1)
    assignment.recompute()

    StudentProfile.objects.update(home_latitude=None)
    assignment.recompute()

    assert Vehicle.objects.count() == 1
    assert DriverProfile.objects.count() == 1
    assert PickupCluster.objects.count() == 0


def test_dry_run_writes_absolutely_nothing(make_student, make_cab):
    make_cab(seats=10)
    make_student(0)
    make_student(1)

    result = assignment.recompute(dry_run=True)

    assert result.changed is True, "it would have changed things"
    assert result.clusters_created == 1
    assert PickupCluster.objects.count() == 0
    assert CabAssignment.objects.count() == 0
    assert StudentAssignment.objects.count() == 0
    assert ClusteringRun.objects.count() == 0, "not even an audit row"


# ------------------------------------------------------ constraint preservation


def test_constraints_hold_after_a_run(make_student, make_cab):
    for seats in (10, 8, 6):
        make_cab(seats=seats)
    for km in (0, 0.5, 1, 1.5, 2):
        make_student(km)
    for km in (40, 40.5, 41):
        make_student(km)
    for km in (80, 80.5):
        make_student(km)

    assignment.recompute()

    active = StudentAssignment.objects.filter(is_active=True)
    assert active.count() == len({row.student_id for row in active}), "one seat per student"

    cabs = list(CabAssignment.objects.select_related("vehicle").filter(is_active=True))
    assert len(cabs) == len({cab.vehicle_id for cab in cabs})
    assert len(cabs) == len({cab.driver_id for cab in cabs})
    assert len(cabs) == len({cab.cluster_id for cab in cabs})

    for cab in cabs:
        seats = list(cab.student_assignments.filter(is_active=True).order_by("pickup_sequence"))
        assert len(seats) <= cab.vehicle.seat_capacity
        assert [s.pickup_sequence for s in seats] == list(range(1, len(seats) + 1))

    assert assignment.verify() == []


def test_the_pairwise_invariant_holds_on_stored_data(make_student, make_cab):
    for _ in range(3):
        make_cab(seats=10)
    for km in (0, 1, 2, 3, 4, 5, 6, 7, 8, 30, 31, 60):
        make_student(km)

    assignment.recompute()

    for cab in CabAssignment.objects.all():
        points = [
            (s.student.home_latitude, s.student.home_longitude)
            for s in cab.student_assignments.select_related("student").all()
        ]
        assert geo.max_pairwise_km(points) <= Decimal("6.0")


def test_verify_catches_a_roster_that_outgrew_its_vehicle(make_student, make_cab):
    """`verify` must actually fail when an invariant breaks."""
    vehicle = make_cab(seats=10)
    for km in (0, 0.5, 1):
        make_student(km)
    assignment.recompute()
    assert assignment.verify() == []

    vehicle.seat_capacity = 2
    vehicle.save(update_fields=["seat_capacity"])

    problems = assignment.verify()
    assert problems and "seats" in problems[0]


# ---------------------------------------------------------------- audit record


def test_the_run_records_what_it_decided(make_student, make_cab):
    make_cab(seats=10)
    for km in (0, 1, 2):
        make_student(km)
    make_student(None)

    result = assignment.recompute()
    run = result.run

    assert run.algorithm_version == "v1"
    assert run.students_considered == 4
    assert run.students_assigned == 3
    assert run.students_unassigned == 1
    assert run.clusters_created == 1
    assert run.cabs_allocated == 1
    assert run.result_fingerprint == result.fingerprint
    assert run.config_snapshot["max_pairwise_km"] == "6.0"
    assert run.config_snapshot["min_size"] == 1
    assert run.unassigned[0]["reason"] == assignment.NO_COORDINATES


def test_the_summary_is_readable_and_uses_natural_keys(make_student, make_cab):
    make_cab(seats=10)
    for km in (0, 1, 2):
        make_student(km)

    result = assignment.recompute()
    cab = result.assignment_summary[0]

    assert cab["cab"] == "RJ14-CB-0001"
    assert cab["licence_number"] == "RJ14-D-0001"
    assert cab["seats"] == 10
    assert cab["occupied"] == 3
    assert [stop["sequence"] for stop in cab["stops"]] == [1, 2, 3]
    assert all(stop["university_id"].startswith("MUJ") for stop in cab["stops"])


def test_the_audit_survives_a_later_rebuild(make_student, make_cab):
    make_cab(seats=10)
    make_student(0)
    make_student(1)
    assignment.recompute()

    StudentProfile.objects.update(home_latitude=None)
    assignment.recompute()

    assert PickupCluster.objects.count() == 0
    earlier = ClusteringRun.objects.order_by("computed_at", "pk").first()
    assert earlier.assignment_summary[0]["occupied"] == 2


def test_the_run_can_record_who_triggered_it(make_student, make_cab, admin_user):
    make_cab(seats=10)
    make_student(0)

    result = assignment.recompute(actor=admin_user)

    assert result.run.triggered_by == admin_user


# ---------------------------------------------------------------- the command


def test_the_command_runs_and_reports(make_student, make_cab):
    from io import StringIO

    from django.core.management import call_command

    make_cab(seats=10)
    for km in (0, 1, 2):
        make_student(km)

    out = StringIO()
    call_command("recompute_clusters", stdout=out)
    printed = out.getvalue()

    assert "3/10 seats" in printed
    assert "Invariants verified." in printed
    assert StudentAssignment.objects.count() == 3

    again = StringIO()
    call_command("recompute_clusters", stdout=again)
    assert "Unchanged since the last run" in again.getvalue()


def test_the_command_dry_run_writes_nothing(make_student, make_cab):
    from io import StringIO

    from django.core.management import call_command

    make_cab(seats=10)
    make_student(0)
    make_student(1)

    out = StringIO()
    call_command("recompute_clusters", "--dry-run", stdout=out)
    printed = out.getvalue()

    assert "Dry run" in printed
    assert "Would rewrite rows." in printed
    assert "Rows rewritten." not in printed, "a dry run must not claim it wrote"
    assert PickupCluster.objects.count() == 0
    assert ClusteringRun.objects.count() == 0
