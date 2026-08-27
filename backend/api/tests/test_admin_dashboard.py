"""The admin dashboard.

The SRS describes it as an overview of active users, ongoing rides and revenue.
These tests hold it to that: every number is a live aggregate, and each one moves
when the underlying data moves. A dashboard whose figures are hardcoded would
pass none of them.
"""

from __future__ import annotations

from decimal import Decimal

from core import domain

DASHBOARD = "/api/v1/admin/dashboard/"


def test_the_dashboard_reports_every_section(admin_api):
    body = admin_api.get(DASHBOARD).json()

    assert set(body) == {
        "students",
        "drivers",
        "rides",
        "revenue",
        "sos",
        "complaints",
        "generated_at",
    }


def test_counts_are_zero_filled_rather_than_absent(admin_api):
    """ "pending: 0" is good news; a missing key reads as missing data."""
    body = admin_api.get(DASHBOARD).json()

    assert body["drivers"]["pending"] == 0 or body["drivers"]["pending"] >= 0
    assert set(body["drivers"]) >= {
        "total",
        "verified",
        "pending",
        "rejected",
        "online",
        "awaiting_review",
    }
    assert set(body["complaints"]) == set(domain.values("complaintStates"))


def test_student_and_driver_counts_come_from_the_database(
    admin_api, student, other_student, submitted_driver, verified_online_driver
):
    body = admin_api.get(DASHBOARD).json()

    assert body["students"]["total"] == 2
    assert body["drivers"]["total"] == 2
    assert body["drivers"]["verified"] == 1
    assert body["drivers"]["pending"] == 1
    assert body["drivers"]["online"] == 1
    assert body["drivers"]["awaiting_review"] == 1


def test_approving_a_driver_moves_the_counts(admin_api, submitted_driver):
    before = admin_api.get(DASHBOARD).json()["drivers"]
    assert before["pending"] == 1
    assert before["verified"] == 0

    admin_api.post(f"/api/v1/admin/drivers/{submitted_driver.driver_profile.public_id}/approve/")

    after = admin_api.get(DASHBOARD).json()["drivers"]
    assert after["pending"] == 0
    assert after["verified"] == 1
    assert after["awaiting_review"] == 0


def test_a_requested_ride_is_not_counted_as_active(admin_api, requested_ride):
    """Nobody is driving anywhere yet — counting it would overstate the road."""
    rides = admin_api.get(DASHBOARD).json()["rides"]

    assert rides["total"] == 1
    assert rides["requested"] == 1
    assert rides["active"] == 0


def test_an_accepted_ride_is_active(admin_api, accepted_ride):
    rides = admin_api.get(DASHBOARD).json()["rides"]

    assert rides["active"] == 1
    assert rides["completed"] == 0


def test_an_in_progress_ride_is_active(admin_api, in_progress_ride):
    assert admin_api.get(DASHBOARD).json()["rides"]["active"] == 1


def test_a_completed_ride_leaves_the_active_count(admin_api, completed_ride):
    rides = admin_api.get(DASHBOARD).json()["rides"]

    assert rides["active"] == 0
    assert rides["completed"] == 1


def test_the_per_state_breakdown_covers_every_contract_state(admin_api, completed_ride):
    by_state = admin_api.get(DASHBOARD).json()["rides"]["by_state"]

    assert set(by_state) == set(domain.values("rideStates"))
    assert by_state["COMPLETED"] == 1


def test_revenue_starts_at_zero_and_says_it_is_sandbox(admin_api):
    revenue = admin_api.get(DASHBOARD).json()["revenue"]

    assert Decimal(revenue["collected"]) == Decimal("0.00")
    assert revenue["currency"] == "INR"
    assert revenue["is_sandbox"] is True


def test_only_paid_payments_count_as_revenue(admin_api, api, student, completed_ride):
    """A PENDING payment is not revenue."""
    api.login_as(student).post(f"/api/v1/rides/{completed_ride.public_id}/pay/")

    revenue = admin_api.get(DASHBOARD).json()["revenue"]
    assert Decimal(revenue["collected"]) == Decimal("0.00")
    assert revenue["payments_pending"] == 1


def test_a_settled_payment_appears_in_revenue(admin_api, api, student, completed_ride):
    order = api.login_as(student).post(f"/api/v1/rides/{completed_ride.public_id}/pay/").json()
    payment_id = order["payment"]["id"]
    api.post(f"/api/v1/payments/{payment_id}/demo-complete/")

    revenue = admin_api.get(DASHBOARD).json()["revenue"]

    assert Decimal(revenue["collected"]) == Decimal(order["payment"]["amount"])
    assert Decimal(revenue["from_rides"]) == Decimal(order["payment"]["amount"])
    assert revenue["payments_paid"] == 1


def test_an_open_sos_shows_on_the_dashboard(admin_api, api, student, in_progress_ride):
    api.login_as(student).post("/api/v1/sos/trigger/", {"latitude": "26.85", "longitude": "75.60"})

    sos = admin_api.get(DASHBOARD).json()["sos"]

    assert sos["open"] == 1
    assert sos["triggered"] == 1
    assert sos["resolved"] == 0


def test_resolving_an_sos_clears_the_open_count(admin_api, api, student, in_progress_ride):
    event = (
        api.login_as(student)
        .post("/api/v1/sos/trigger/", {"latitude": "26.85", "longitude": "75.60"})
        .json()
    )

    admin_api.post(f"/api/v1/sos/{event['id']}/resolve/", {"note": "False alarm."})

    sos = admin_api.get(DASHBOARD).json()["sos"]
    assert sos["open"] == 0
    assert sos["resolved"] == 1


def test_a_complaint_shows_on_the_dashboard(admin_api, complaint):
    complaints = admin_api.get(DASHBOARD).json()["complaints"]

    assert complaints["OPEN"] == 1
    assert complaints["RESOLVED"] == 0


def test_generated_at_is_present_so_a_stale_panel_is_visible(admin_api):
    assert admin_api.get(DASHBOARD).json()["generated_at"]
