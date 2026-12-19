"""The student-facing API.

Four endpoints, all read-only, all views of the caller. What is under test is
mostly what must *not* happen: another student's data must never appear, a
driver's licence must never appear, a gateway signature must never appear, and a
key added to the fee breakdown in some later phase must not reach a student
because nobody remembered to exclude it.

Two students are built for most of these — one to make the request and one whose
data must stay invisible — because an isolation test with a single subject
proves nothing.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from accounts.models import DriverProfile, StudentProfile
from commute.models import (
    CabAssignment,
    FeePayment,
    MonthlyFeeStatement,
    PickupCluster,
    StudentAssignment,
)
from core import domain
from fleet.models import Vehicle

User = get_user_model()

PROFILE = "/api/v1/student/profile/"
COMMUTE = "/api/v1/student/commute/"
FEES = "/api/v1/student/fees/"
CURRENT = "/api/v1/student/fees/current/"
ALL_ENDPOINTS = [PROFILE, COMMUTE, FEES, CURRENT]

PASSWORD = "demo-pass-1234"


# ------------------------------------------------------------------ fixtures


@pytest.fixture
def portal(db):
    """Two seated students on two different cabs, each with a paid statement.

    Deliberately symmetrical: whatever `alice` can see of herself, `bob` has an
    equivalent of, so a leak shows up as *his* value appearing in *her*
    response rather than as a missing field.
    """

    def build(index: int, name: str, plate: str, licence: str, cluster_name: str):
        driver_user = User.objects.create_user(
            phone=f"+9197200{index:05d}",
            password=PASSWORD,
            full_name=f"{name} Driver",
            role=domain.ROLE_DRIVER,
        )
        driver = DriverProfile.objects.create(
            user=driver_user,
            licence_number=licence,
            verification_state="VERIFIED",
            average_rating=Decimal("4.60"),
        )
        vehicle = Vehicle.objects.create(
            driver=driver,
            registration_number=plate,
            make="Tata",
            model="Winger",
            colour="White",
            seat_capacity=10,
            is_cab=True,
            verification_state="VERIFIED",
        )
        cluster = PickupCluster.objects.create(
            name=cluster_name,
            centre_latitude=Decimal("26.900000"),
            centre_longitude=Decimal("75.750000"),
            diameter_km=Decimal("4.20"),
        )
        cab = CabAssignment.objects.create(
            cluster=cluster, vehicle=vehicle, driver=driver, label=f"Cab {index:02d}"
        )
        student_user = User.objects.create_user(
            phone=f"+9198200{index:05d}",
            password=PASSWORD,
            full_name=f"{name} Student",
            role=domain.ROLE_STUDENT,
            email=f"{name.lower()}@example.edu",
        )
        student = StudentProfile.objects.create(
            user=student_user,
            university_id=f"MUJPORTAL{index:04d}",
            college_name="Manipal University Jaipur",
            home_address=f"{name} Road, Jaipur",
            home_latitude=Decimal("26.909700"),
            home_longitude=Decimal("75.742500"),
            verification_state="VERIFIED",
        )
        StudentAssignment.objects.create(
            student=student,
            cab_assignment=cab,
            pickup_sequence=1,
            distance_from_centre_km=Decimal("2.10"),
            leg_distance_km=Decimal("0.90"),
        )
        return {
            "user": student_user,
            "student": student,
            "driver": driver,
            "vehicle": vehicle,
            "cab": cab,
            "cluster": cluster,
        }

    return {
        "alice": build(1, "Alice", "RJ14-PA-0001", "RJ14-LIC-0001", "Alice Cluster"),
        "bob": build(2, "Bob", "RJ14-PB-0002", "RJ14-LIC-0002", "Bob Cluster"),
    }


@pytest.fixture
def alice(portal):
    return portal["alice"]


@pytest.fixture
def bob(portal):
    return portal["bob"]


def make_statement(student, *, year=2026, month=11, payable="2000.00", breakdown=None):
    return MonthlyFeeStatement.objects.create(
        student=student,
        period_year=year,
        period_month=month,
        base_fee=Decimal("4000.00"),
        reduction_rate=Decimal("0.500"),
        reduction_reason="EXTENDED_ABSENCE",
        payable_amount=Decimal(payable),
        breakdown=breakdown if breakdown is not None else SAMPLE_BREAKDOWN,
    )


SAMPLE_BREAKDOWN = {
    "engine_version": "v1",
    "period": {
        "year": 2026,
        "month": 11,
        "days_in_month": 30,
        "first_day": "2026-11-01",
        "last_day": "2026-11-30",
    },
    "schedule": {
        "commute_weekdays": ["MON", "TUE", "WED", "THU", "FRI"],
        "source": "INSTITUTION_DEFAULT",
        "scheduled_commute_days": 21,
    },
    "college_holidays": {
        "calendar_days": 3,
        "threshold_days": 14,
        "ranges": [{"name": "Diwali", "start": "2026-11-20", "end": "2026-11-22"}],
    },
    "absences": {
        "missed_commute_days": 9,
        "longest_run_commute_days": 9,
        "threshold_commute_days": 7,
        "runs": [9],
        "ranges": [{"start": "2026-11-03", "end": "2026-11-13"}],
    },
    "rules": [
        {
            "code": "PERSONAL_SHORT_HOLIDAY",
            "fired": False,
            "rate": "0.000",
            "because": "the longest absence was 9 commute days",
        },
        {
            "code": "EXTENDED_ABSENCE",
            "fired": True,
            "rate": "0.500",
            "because": "9 consecutive scheduled commute days missed, more than 7",
        },
        {
            "code": "COLLEGE_HOLIDAY",
            "fired": False,
            "rate": "0.000",
            "because": "3 college holiday days, not more than 14",
        },
    ],
    "composition": {
        "method": "MAXIMUM",
        "applied_rate": "0.500",
        "applied_reason": "EXTENDED_ABSENCE",
    },
    "amounts": {
        "base_fee": "4000.00",
        "base_fee_source": "INSTITUTION_DEFAULT",
        "payable_amount": "2000.00",
    },
}


def as_text(response) -> str:
    """The whole response as one string, for substring leak scans."""
    return json.dumps(response.json())


# ------------------------------------------------------------ authentication


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_an_unauthenticated_request_is_refused(api, url):
    assert api.get(url).status_code == 401


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_signed_in_student_is_accepted(api, alice, url):
    assert api.login_as(alice["user"]).get(url).status_code == 200


def test_a_garbage_token_is_refused(api):
    api.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
    assert api.get(PROFILE).status_code == 401


# ------------------------------------------------------------- authorization


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_driver_cannot_reach_the_student_endpoints(api, alice, url):
    assert api.login_as(alice["driver"].user).get(url).status_code == 403


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_an_admin_cannot_reach_the_student_endpoints(api, admin_user, alice, url):
    assert api.login_as(admin_user).get(url).status_code == 403


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_guardian_cannot_reach_the_student_endpoints(api, guardian_user, alice, url):
    assert api.login_as(guardian_user).get(url).status_code == 403


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_student_account_with_no_profile_is_refused_not_crashed(api, db, url):
    """A broken account is a 403, never a 500."""
    orphan = User.objects.create_user(
        phone="+919899000001",
        password=PASSWORD,
        full_name="Profileless",
        role=domain.ROLE_STUDENT,
    )
    assert api.login_as(orphan).get(url).status_code == 403


@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_writes_are_not_allowed(api, alice, url):
    client = api.login_as(alice["user"])
    assert client.post(url, {}).status_code == 405
    assert client.delete(url).status_code == 405


# ---------------------------------------------------- cross-student isolation


def test_alice_never_sees_bobs_identity(api, alice, bob):
    body = as_text(api.login_as(alice["user"]).get(PROFILE))
    assert alice["student"].university_id in body
    assert bob["student"].university_id not in body
    assert bob["user"].full_name not in body
    assert bob["user"].email not in body


def test_alice_never_sees_bobs_cab_or_driver(api, alice, bob):
    body = as_text(api.login_as(alice["user"]).get(COMMUTE))
    assert alice["vehicle"].registration_number in body
    assert bob["vehicle"].registration_number not in body
    assert bob["driver"].user.full_name not in body
    assert bob["driver"].user.phone not in body
    assert bob["cluster"].name not in body


def test_alice_never_sees_bobs_statements(api, alice, bob):
    make_statement(alice["student"], payable="2000.00")
    make_statement(bob["student"], payable="1234.56")

    body = as_text(api.login_as(alice["user"]).get(FEES))

    assert "2000.00" in body
    assert "1234.56" not in body
    assert len(api.get(FEES).json()) == 1


def test_alice_never_sees_bobs_payments(api, alice, bob):
    mine = make_statement(alice["student"])
    theirs = make_statement(bob["student"])
    FeePayment.objects.create(statement=mine, amount=Decimal("2000.00"))
    hidden = FeePayment.objects.create(statement=theirs, amount=Decimal("2000.00"))

    body = as_text(api.login_as(alice["user"]).get(FEES))

    assert str(hidden.public_id) not in body


def test_each_student_sees_only_their_own_everything(api, alice, bob):
    make_statement(alice["student"], payable="2000.00")
    make_statement(bob["student"], payable="1234.56")

    for own, other in ((alice, bob), (bob, alice)):
        client = api.login_as(own["user"])
        for url in ALL_ENDPOINTS:
            body = as_text(client.get(url))
            assert other["student"].university_id not in body
            assert other["vehicle"].registration_number not in body


# ------------------------------------------------- query-parameter abuse (R6)


ABUSE_PARAMS = [
    "student_id",
    "user_id",
    "profile_id",
    "university_id",
    "student",
    "id",
    "pk",
    "public_id",
]


@pytest.mark.parametrize("param", ABUSE_PARAMS)
@pytest.mark.parametrize("url", ALL_ENDPOINTS)
def test_a_supplied_identifier_cannot_widen_scope(api, alice, bob, param, url):
    """Passing another student's identifier must change nothing.

    The contract accepts no query parameters at all, so an unknown one is inert
    rather than honoured. This asserts the stronger property: the response is
    byte-identical to the unparameterised call.
    """
    client = api.login_as(alice["user"])
    clean = client.get(url)
    tampered = client.get(f"{url}?{param}={bob['student'].public_id}")

    assert tampered.status_code == 200
    assert tampered.json() == clean.json()
    assert bob["student"].university_id not in as_text(tampered)


def test_a_university_id_parameter_cannot_widen_scope(api, alice, bob):
    make_statement(bob["student"], payable="1234.56")
    client = api.login_as(alice["user"])

    response = client.get(f"{FEES}?university_id={bob['student'].university_id}")

    assert response.json() == []
    assert "1234.56" not in as_text(response)


def test_several_abuse_parameters_at_once_change_nothing(api, alice, bob):
    client = api.login_as(alice["user"])
    clean = client.get(COMMUTE)
    tampered = client.get(
        f"{COMMUTE}?student_id={bob['student'].public_id}"
        f"&user_id={bob['user'].public_id}&university_id={bob['student'].university_id}"
    )
    assert tampered.json() == clean.json()


# ------------------------------------------------------------------- profile


def test_the_profile_exposes_exactly_the_approved_fields(api, alice):
    body = api.login_as(alice["user"]).get(PROFILE).json()
    assert set(body) == {
        "id",
        "university_id",
        "full_name",
        "phone",
        "email",
        "college_name",
        "home_address",
        "verification_state",
        "verification_state_label",
        "commute_weekdays",
        "commute_weekdays_source",
        "created_at",
    }


def test_the_profile_carries_the_students_own_university_id(api, alice):
    body = api.login_as(alice["user"]).get(PROFILE).json()
    assert body["university_id"] == "MUJPORTAL0001"
    assert body["college_name"] == "Manipal University Jaipur"


def test_home_coordinates_are_absent_from_the_profile(api, alice):
    """F-7: coordinates are a clustering input, not student-facing data."""
    response = api.login_as(alice["user"]).get(PROFILE)
    assert "home_latitude" not in response.json()
    assert "home_longitude" not in response.json()
    assert "26.909700" not in as_text(response)
    assert "75.742500" not in as_text(response)


def test_account_internals_are_absent_from_the_profile(api, alice):
    body = api.login_as(alice["user"]).get(PROFILE).json()
    for field in (
        "password",
        "is_staff",
        "is_superuser",
        "is_active",
        "base_monthly_fee",
        "pk",
        "user",
    ):
        assert field not in body


def test_the_commute_schedule_is_resolved_not_raw(api, alice):
    """An empty list on the profile means the institution default."""
    body = api.login_as(alice["user"]).get(PROFILE).json()
    assert body["commute_weekdays"] == ["MON", "TUE", "WED", "THU", "FRI"]
    assert body["commute_weekdays_source"] == "INSTITUTION_DEFAULT"


def test_a_personal_schedule_is_reported_as_the_students_own(api, alice):
    alice["student"].commute_weekdays = ["MON", "WED"]
    alice["student"].save(update_fields=["commute_weekdays"])
    body = api.login_as(alice["user"]).get(PROFILE).json()
    assert body["commute_weekdays"] == ["MON", "WED"]
    assert body["commute_weekdays_source"] == "STUDENT"


# ------------------------------------------------------------------- commute


def test_the_commute_shows_the_students_seat(api, alice):
    body = api.login_as(alice["user"]).get(COMMUTE).json()["assignment"]
    assert body["pickup_sequence"] == 1
    assert body["distance_from_centre_km"] == "2.10"
    assert body["leg_distance_km"] == "0.90"


def test_the_commute_exposes_exactly_the_approved_blocks(api, alice):
    body = api.login_as(alice["user"]).get(COMMUTE).json()["assignment"]
    assert set(body) == {
        "pickup_sequence",
        "distance_from_centre_km",
        "leg_distance_km",
        "cluster",
        "cab",
        "driver",
        "vehicle",
    }
    assert set(body["cluster"]) == {"name", "diameter_km"}
    assert set(body["cab"]) == {"label", "occupied_seats", "seat_capacity"}
    assert set(body["driver"]) == {"full_name", "phone", "average_rating"}
    assert set(body["vehicle"]) == {"registration_number", "make", "model", "colour"}


def test_the_vehicle_is_identifiable(api, alice):
    """F-8: a plate is how a passenger recognises the cab pulling up."""
    vehicle = api.login_as(alice["user"]).get(COMMUTE).json()["assignment"]["vehicle"]
    assert vehicle["registration_number"] == "RJ14-PA-0001"
    assert vehicle["make"] == "Tata"
    assert vehicle["colour"] == "White"


def test_cluster_centre_coordinates_are_absent(api, alice):
    body = api.login_as(alice["user"]).get(COMMUTE).json()["assignment"]
    assert "centre_latitude" not in body["cluster"]
    assert "centre_longitude" not in body["cluster"]


def test_occupancy_is_a_count_never_a_roster(api, alice, bob):
    """A student learns their cab is 2/10 full, never who the others are."""
    second = StudentProfile.objects.create(
        user=User.objects.create_user(
            phone="+919899000077",
            password=PASSWORD,
            full_name="Hidden Passenger",
            role=domain.ROLE_STUDENT,
        ),
        university_id="MUJHIDDEN001",
    )
    StudentAssignment.objects.create(student=second, cab_assignment=alice["cab"], pickup_sequence=2)

    response = api.login_as(alice["user"]).get(COMMUTE)
    body = response.json()["assignment"]

    assert body["cab"]["occupied_seats"] == 2
    assert body["cab"]["seat_capacity"] == 10
    assert "Hidden Passenger" not in as_text(response)
    assert "MUJHIDDEN001" not in as_text(response)
    assert "students" not in body["cab"]


def test_a_student_with_no_seat_gets_null_and_two_hundred(api, db):
    """F-5: having no cab is a state, not an error."""
    lonely = StudentProfile.objects.create(
        user=User.objects.create_user(
            phone="+919899000002",
            password=PASSWORD,
            full_name="Unseated",
            role=domain.ROLE_STUDENT,
        ),
        university_id="MUJUNSEAT001",
    )
    response = api.login_as(lonely.user).get(COMMUTE)
    assert response.status_code == 200
    assert response.json() == {"assignment": None}


def test_a_deactivated_seat_reads_as_no_seat(api, alice):
    StudentAssignment.objects.filter(student=alice["student"]).update(is_active=False)
    response = api.login_as(alice["user"]).get(COMMUTE)
    assert response.status_code == 200
    assert response.json()["assignment"] is None


# --------------------------------------------------------------- driver info


def test_the_driver_licence_number_is_absent_from_the_commute(api, alice):
    response = api.login_as(alice["user"]).get(COMMUTE)
    assert "RJ14-LIC-0001" not in as_text(response)
    assert "licence_number" not in as_text(response)


@pytest.mark.parametrize(
    "field",
    [
        "licence_number",
        "identity_number",
        "verification_state",
        "rejection_reason",
        "performance_points",
        "ratings_count",
        "is_online",
        "documents_submitted_at",
    ],
)
def test_driver_internals_are_absent_from_the_commute(api, alice, field):
    assert field not in as_text(api.login_as(alice["user"]).get(COMMUTE))


def test_the_driver_contact_a_student_needs_is_present(api, alice):
    driver = api.login_as(alice["user"]).get(COMMUTE).json()["assignment"]["driver"]
    assert driver["full_name"] == "Alice Driver"
    assert driver["phone"] == alice["driver"].user.phone
    assert driver["average_rating"] == "4.60"


# ------------------------------------------------- F-2: the ride payload fix


def test_the_ride_payload_no_longer_carries_the_licence_number(api, student, completed_ride):
    """F-2, asserted on the real endpoint rather than the serializer."""
    response = api.login_as(student).get(f"/api/v1/rides/{completed_ride.public_id}/")
    assert response.status_code == 200
    assert "licence_number" not in as_text(response)


def test_the_ride_payload_still_carries_what_a_passenger_needs(api, student, completed_ride):
    driver = (
        api.login_as(student).get(f"/api/v1/rides/{completed_ride.public_id}/").json()["driver"]
    )
    assert set(driver) == {"full_name", "phone", "average_rating"}


# ------------------------------------------------------------------- the fee


def test_the_current_statement_is_returned(api, alice):
    make_statement(alice["student"], year=2026, month=11)
    body = api.login_as(alice["user"]).get(FEES).json()
    assert len(body) == 1
    assert body[0]["payable_amount"] == "2000.00"
    assert body[0]["reduction_reason"] == "EXTENDED_ABSENCE"
    assert body[0]["reduction_reason_label"] == "Extended student absence"


def test_the_statement_exposes_exactly_the_approved_fields(api, alice):
    make_statement(alice["student"])
    body = api.login_as(alice["user"]).get(FEES).json()[0]
    assert set(body) == {
        "id",
        "period_year",
        "period_month",
        "period_label",
        "base_fee",
        "reduction_rate",
        "reduction_reason",
        "reduction_reason_label",
        "payable_amount",
        "is_reduced",
        "is_paid",
        "computed_at",
        "breakdown",
        "payments",
    }


def test_the_persisted_payable_amount_is_authoritative(api, alice):
    """F-6: the API reads the ledger, it does not re-derive it.

    The stored amount is deliberately set to a figure the rules would never
    produce. If anything recalculated, this would come back as 2000.00.
    """
    make_statement(alice["student"], payable="1234.56")
    body = api.login_as(alice["user"]).get(FEES).json()[0]
    assert body["payable_amount"] == "1234.56"


def test_statements_come_back_newest_first(api, alice):
    make_statement(alice["student"], year=2026, month=9, payable="4000.00")
    make_statement(alice["student"], year=2026, month=11, payable="2000.00")
    make_statement(alice["student"], year=2025, month=12, payable="3000.00")

    body = api.login_as(alice["user"]).get(FEES).json()

    assert [(s["period_year"], s["period_month"]) for s in body] == [
        (2026, 11),
        (2026, 9),
        (2025, 12),
    ]


def test_a_student_with_no_statements_gets_an_empty_list(api, alice):
    assert api.login_as(alice["user"]).get(FEES).json() == []


def test_the_current_endpoint_names_the_month_even_with_no_statement(api, alice):
    from django.utils import timezone

    body = api.login_as(alice["user"]).get(CURRENT).json()
    today = timezone.localdate()
    assert body["period"] == {"year": today.year, "month": today.month}
    assert body["statement"] is None


def test_the_current_endpoint_returns_this_months_statement(api, alice):
    from django.utils import timezone

    today = timezone.localdate()
    make_statement(alice["student"], year=today.year, month=today.month, payable="2500.00")

    body = api.login_as(alice["user"]).get(CURRENT).json()

    assert body["statement"]["payable_amount"] == "2500.00"


def test_a_paid_statement_stays_authoritative(api, alice):
    statement = make_statement(alice["student"])
    FeePayment.objects.create(
        statement=statement, amount=Decimal("2000.00"), state=domain.PAYMENT_PAID
    )
    body = api.login_as(alice["user"]).get(FEES).json()[0]
    assert body["is_paid"] is True
    assert body["payable_amount"] == "2000.00"


# ------------------------------------------ F-10: the breakdown allow-list


def test_the_breakdown_exposes_exactly_the_approved_blocks(api, alice):
    make_statement(alice["student"])
    breakdown = api.login_as(alice["user"]).get(FEES).json()[0]["breakdown"]
    assert set(breakdown) == {
        "period",
        "schedule",
        "college_holidays",
        "absences",
        "rules",
        "composition",
        "amounts",
    }


def test_the_breakdown_values_come_from_the_persisted_statement(api, alice):
    make_statement(alice["student"])
    breakdown = api.login_as(alice["user"]).get(FEES).json()[0]["breakdown"]

    assert breakdown["period"]["days_in_month"] == 30
    assert breakdown["schedule"]["scheduled_commute_days"] == 21
    assert breakdown["absences"]["longest_run_commute_days"] == 9
    assert breakdown["absences"]["threshold_commute_days"] == 7
    assert breakdown["college_holidays"]["calendar_days"] == 3
    assert breakdown["college_holidays"]["threshold_days"] == 14
    assert breakdown["composition"]["method"] == "MAXIMUM"
    assert breakdown["composition"]["applied_rate"] == "0.500"
    assert breakdown["amounts"]["base_fee"] == "4000.00"
    assert breakdown["amounts"]["payable_amount"] == "2000.00"


def test_every_rule_is_shown_with_its_reason(api, alice):
    make_statement(alice["student"])
    rules = api.login_as(alice["user"]).get(FEES).json()[0]["breakdown"]["rules"]

    assert [r["code"] for r in rules] == [
        "PERSONAL_SHORT_HOLIDAY",
        "EXTENDED_ABSENCE",
        "COLLEGE_HOLIDAY",
    ]
    assert all(set(r) == {"code", "fired", "rate", "because"} for r in rules)
    assert next(r for r in rules if r["code"] == "EXTENDED_ABSENCE")["fired"] is True


def test_the_engine_version_is_not_shown_to_a_student(api, alice):
    make_statement(alice["student"])
    response = api.login_as(alice["user"]).get(FEES)
    assert "engine_version" not in as_text(response)


def test_an_unknown_breakdown_key_cannot_reach_a_student(api, alice):
    """The allow-list's whole purpose, asserted directly.

    A future phase adding a debug trace, an internal id or an intermediate to
    the engine's output must not leak it by default. A blacklist would fail this
    test; an allow-list passes it without being told about the new key.
    """
    poisoned = dict(SAMPLE_BREAKDOWN)
    poisoned["__internal_debug"] = {"sql": "SELECT ...", "admin_note": "escalate"}
    poisoned["internal_student_ids"] = [1, 2, 3]
    poisoned["period"] = dict(SAMPLE_BREAKDOWN["period"], secret_flag="do-not-show")
    make_statement(alice["student"], breakdown=poisoned)

    response = api.login_as(alice["user"]).get(FEES)
    body = as_text(response)

    assert "__internal_debug" not in body
    assert "internal_student_ids" not in body
    assert "secret_flag" not in body
    assert "do-not-show" not in body
    assert "escalate" not in body
    # ...and the legitimate content still renders.
    assert response.json()[0]["breakdown"]["period"]["days_in_month"] == 30


def test_a_statement_with_a_missing_block_still_renders(api, alice):
    """An older statement must stay readable, with absent values as null."""
    make_statement(alice["student"], breakdown={"amounts": {"base_fee": "4000.00"}})

    body = api.login_as(alice["user"]).get(FEES).json()[0]

    assert body["breakdown"]["period"]["year"] is None
    assert body["breakdown"]["rules"] == []
    assert body["breakdown"]["amounts"]["base_fee"] == "4000.00"
    assert body["breakdown"]["amounts"]["payable_amount"] is None


def test_a_breakdown_that_is_not_a_mapping_is_handled(api, alice):
    statement = make_statement(alice["student"])
    MonthlyFeeStatement.objects.filter(pk=statement.pk).update(breakdown=[])
    response = api.login_as(alice["user"]).get(FEES)
    assert response.status_code == 200
    assert response.json()[0]["breakdown"]["period"]["year"] is None


# ------------------------------------------- F-9: the payment allow-list


def test_a_payment_exposes_exactly_the_approved_fields(api, alice):
    statement = make_statement(alice["student"])
    FeePayment.objects.create(statement=statement, amount=Decimal("2000.00"))

    payment = api.login_as(alice["user"]).get(FEES).json()[0]["payments"][0]

    assert set(payment) == {
        "id",
        "amount",
        "currency",
        "method",
        "method_label",
        "state",
        "state_label",
        "reference",
        "is_sandbox",
        "failure_reason",
        "created_at",
        "paid_at",
        "refunded_at",
    }


@pytest.mark.parametrize(
    "field",
    [
        "razorpay_order_id",
        "razorpay_payment_id",
        "razorpay_signature",
        "provider",
        "verified_at",
        "updated_at",
        "statement",
        "amount_minor",
    ],
)
def test_payment_internals_are_absent(api, alice, field):
    statement = make_statement(alice["student"])
    FeePayment.objects.create(
        statement=statement,
        amount=Decimal("2000.00"),
        razorpay_order_id="order_sbx_LEAKME",
        razorpay_payment_id="pay_LEAKME",
        razorpay_signature="deadbeefsignature",
        provider="SANDBOX",
    )
    assert field not in as_text(api.login_as(alice["user"]).get(FEES))


def test_no_gateway_material_appears_anywhere_in_the_response(api, alice):
    """A substring scan, in case a field is nested somewhere unexpected."""
    statement = make_statement(alice["student"])
    FeePayment.objects.create(
        statement=statement,
        amount=Decimal("2000.00"),
        razorpay_order_id="order_sbx_LEAKME",
        razorpay_payment_id="pay_LEAKME",
        razorpay_signature="deadbeefsignature",
    )
    body = as_text(api.login_as(alice["user"]).get(FEES))
    for secret in ("order_sbx_LEAKME", "pay_LEAKME", "deadbeefsignature", "rzp_"):
        assert secret not in body


def test_a_payment_shows_the_student_what_they_need(api, alice):
    statement = make_statement(alice["student"])
    FeePayment.objects.create(
        statement=statement, amount=Decimal("2000.00"), state=domain.PAYMENT_PAID
    )
    payment = api.login_as(alice["user"]).get(FEES).json()[0]["payments"][0]
    assert payment["amount"] == "2000.00"
    assert payment["currency"] == "INR"
    assert payment["state"] == "PAID"
    assert payment["state_label"] == "Paid"
    assert payment["method_label"] == "UPI"
    assert payment["is_sandbox"] is True
    assert len(payment["reference"]) == 8


def test_payments_are_listed_oldest_first(api, alice):
    statement = make_statement(alice["student"])
    first = FeePayment.objects.create(
        statement=statement, amount=Decimal("2000.00"), state=domain.PAYMENT_FAILED
    )
    second = FeePayment.objects.create(statement=statement, amount=Decimal("2000.00"))

    ids = [p["id"] for p in api.login_as(alice["user"]).get(FEES).json()[0]["payments"]]

    assert ids == [str(first.public_id), str(second.public_id)]


# ------------------------------------------------------------ ride lifecycle


def test_another_students_ride_still_returns_404(api, alice, student, requested_ride):
    """F-5: existing endpoint behaviour is unchanged by Phase F."""
    response = api.login_as(alice["user"]).get(f"/api/v1/rides/{requested_ride.public_id}/")
    assert response.status_code == 404


def test_a_student_sees_only_their_own_rides(api, student, requested_ride, alice):
    body = api.login_as(alice["user"]).get("/api/v1/rides/").json()
    assert body == []
    assert api.login_as(student).get("/api/v1/rides/").json() != []


def test_ride_states_come_from_the_contract(api, student, completed_ride):
    body = api.login_as(student).get("/api/v1/rides/").json()
    assert all(ride["state"] in domain.values("rideStates") for ride in body)


def test_no_arrived_state_is_ever_returned(api, student, arriving_ride):
    """The contract has six states and ARRIVED is not one of them."""
    response = api.login_as(student).get("/api/v1/rides/")
    assert "ARRIVED" not in [ride["state"] for ride in response.json()]
    assert response.json()[0]["state"] == domain.RIDE_DRIVER_ARRIVING


def test_arrival_remains_a_timestamp_inside_driver_arriving(
    api, student, arriving_ride, verified_online_driver
):
    from rides import services

    services.mark_arrived(ride_id=arriving_ride.pk, driver=verified_online_driver.driver_profile)
    body = api.login_as(student).get(f"/api/v1/rides/{arriving_ride.public_id}/").json()

    assert body["state"] == domain.RIDE_DRIVER_ARRIVING
    assert body["has_arrived"] is True
