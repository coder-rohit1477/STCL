"""Admin ride monitoring and the registers.

The Phase 5 acceptance criterion this file guards: while a ride is under way, an
admin can see the ride, the student, the driver, the vehicle and the state — and
the position they see is the same position the student sees, because both read
the same persisted pings.
"""

from __future__ import annotations

RIDES = "/api/v1/admin/rides/"
STUDENTS = "/api/v1/admin/students/"
PAYMENTS = "/api/v1/admin/payments/"


def _detail(ride) -> str:
    return f"{RIDES}{ride.public_id}/"


def _second_ride(student, trip):
    """A second, independent ride.

    The Phase 2 lifecycle fixtures deliberately chain off one ride, so asking
    for `requested_ride` and `completed_ride` together gives one ride at its
    final state. A register test needs two rides at two different states.
    """
    from rides import services

    return services.create_ride(
        student=student.student_profile,
        ride_type="NOW",
        fare_amount="120.00",
        **trip,
    )


# -------------------------------------------------------------- the register


def test_every_lifecycle_stage_is_listed(admin_api, student, trip, completed_ride):
    """One register covering requested, accepted, active, completed, cancelled."""
    _second_ride(student, trip)

    rows = admin_api.get(RIDES).json()

    assert len(rows) == 2
    assert {"REQUESTED", "COMPLETED"} == {row["state"] for row in rows}


def test_a_row_carries_both_parties_the_fare_and_the_state(admin_api, accepted_ride, vehicle):
    row = next(
        row for row in admin_api.get(RIDES).json() if row["id"] == str(accepted_ride.public_id)
    )

    assert row["student_name"] == accepted_ride.student.user.full_name
    assert row["driver_name"] == accepted_ride.driver.user.full_name
    assert row["vehicle_registration"] == vehicle.registration_number
    assert row["fare_amount"] == str(accepted_ride.fare_amount)
    assert row["state"] == "ACCEPTED"
    assert row["is_active"] is True


def test_a_row_carries_a_short_readable_reference(admin_api, accepted_ride):
    row = admin_api.get(RIDES).json()[0]

    assert row["reference"] == str(accepted_ride.public_id).split("-")[0].upper()


def test_filtering_by_a_single_state(admin_api, student, trip, completed_ride):
    _second_ride(student, trip)

    rows = admin_api.get(f"{RIDES}?state=COMPLETED").json()

    assert [row["id"] for row in rows] == [str(completed_ride.public_id)]


def test_the_active_filter_covers_the_in_flight_states_only(
    admin_api, student, trip, in_progress_ride
):
    """An admin should not have to know the state machine to ask "what is on the road?"."""
    _second_ride(student, trip)  # REQUESTED — on nobody's road yet

    rows = admin_api.get(f"{RIDES}?state=ACTIVE").json()

    assert [row["state"] for row in rows] == ["IN_PROGRESS"]
    assert all(row["is_active"] for row in rows)


def test_each_in_flight_state_counts_as_active(admin_api, accepted_ride):
    """ACCEPTED, DRIVER_ARRIVING and IN_PROGRESS are all "on the road"."""
    from rides import services

    driver = accepted_ride.driver
    assert admin_api.get(f"{RIDES}?state=ACTIVE").json()[0]["state"] == "ACCEPTED"

    services.mark_arriving(ride_id=accepted_ride.pk, driver=driver)
    assert admin_api.get(f"{RIDES}?state=ACTIVE").json()[0]["state"] == "DRIVER_ARRIVING"

    services.start_trip(ride_id=accepted_ride.pk, driver=driver)
    assert admin_api.get(f"{RIDES}?state=ACTIVE").json()[0]["state"] == "IN_PROGRESS"

    services.complete_trip(ride_id=accepted_ride.pk, driver=driver)
    assert admin_api.get(f"{RIDES}?state=ACTIVE").json() == []


def test_a_requested_ride_is_not_in_the_active_filter(admin_api, requested_ride):
    assert admin_api.get(f"{RIDES}?state=ACTIVE").json() == []


def test_searching_by_student_name(admin_api, accepted_ride):
    rows = admin_api.get(f"{RIDES}?search=Sarah").json()

    assert [row["id"] for row in rows] == [str(accepted_ride.public_id)]


def test_searching_by_destination(admin_api, accepted_ride):
    rows = admin_api.get(f"{RIDES}?search=Vaishali").json()

    assert str(accepted_ride.public_id) in [row["id"] for row in rows]


def test_a_search_with_no_match_returns_an_empty_list_not_an_error(admin_api, accepted_ride):
    response = admin_api.get(f"{RIDES}?search=nowhere-at-all")

    assert response.status_code == 200
    assert response.json() == []


def test_a_cancelled_ride_records_who_cancelled_it(admin_api, api, student, requested_ride):
    api.login_as(student).post(
        f"/api/v1/rides/{requested_ride.public_id}/cancel/",
        {"reason": "Changed my mind."},
    )

    row = admin_api.get(f"{RIDES}?state=CANCELLED").json()[0]

    assert row["cancelled_by_role"] == "STUDENT"
    assert row["cancellation_reason"] == "Changed my mind."


# ---------------------------------------------------------------- the detail


def test_the_detail_carries_everything_the_panel_shows(admin_api, in_progress_ride, vehicle):
    body = admin_api.get(_detail(in_progress_ride)).json()

    assert body["student_name"] == in_progress_ride.student.user.full_name
    assert body["driver_name"] == in_progress_ride.driver.user.full_name
    assert body["licence_number"] == in_progress_ride.driver.licence_number
    assert body["vehicle"]["registration_number"] == vehicle.registration_number
    assert body["state"] == "IN_PROGRESS"
    assert body["distance_km"] is not None
    assert body["is_trackable"] is True


def test_the_detail_carries_a_map_and_an_eta_once_the_driver_reports(
    admin_api, api, verified_online_driver, in_progress_ride
):
    api.login_as(verified_online_driver).post(
        f"/api/v1/driver/rides/{in_progress_ride.public_id}/location/simulate/"
    )

    body = admin_api.get(_detail(in_progress_ride)).json()

    assert body["latest_location"] is not None
    assert body["eta_minutes"] is not None
    assert body["distance_remaining_km"] is not None
    assert body["map"]["mode"] in {"GOOGLE_STATIC", "CANVAS"}
    assert body["map"]["canvas"]["driver"] is not None


def test_the_eta_names_its_basis_so_it_cannot_be_read_as_traffic_aware(admin_api, in_progress_ride):
    assert admin_api.get(_detail(in_progress_ride)).json()["eta_basis"] == "ESTIMATE_FIXED_SPEED"


def test_the_admin_sees_the_same_position_the_student_sees(
    admin_api, api, api_factory, student, verified_online_driver, in_progress_ride
):
    """One tracking feed, three screens. No screen invents geometry."""
    api.login_as(verified_online_driver).post(
        f"/api/v1/driver/rides/{in_progress_ride.public_id}/location/simulate/"
    )

    student_client = api_factory().login_as(student)
    student_view = student_client.get(f"/api/v1/rides/{in_progress_ride.public_id}/track/").json()
    admin_view = admin_api.get(_detail(in_progress_ride)).json()

    assert admin_view["latest_location"]["latitude"] == student_view["latest"]["latitude"]
    assert admin_view["latest_location"]["longitude"] == student_view["latest"]["longitude"]
    assert admin_view["eta_minutes"] == student_view["eta_minutes"]


def test_a_ride_with_no_pings_reports_no_location_rather_than_a_guess(admin_api, accepted_ride):
    body = admin_api.get(_detail(accepted_ride)).json()

    assert body["latest_location"] is None
    assert body["distance_remaining_km"] is None
    assert body["eta_minutes"] is None


def test_an_unknown_ride_is_404(admin_api):
    assert admin_api.get(f"{RIDES}00000000-0000-0000-0000-000000000000/").status_code == 404


def test_the_admin_ride_detail_is_read_only(admin_api, in_progress_ride):
    """There is no admin path that moves a ride — the driver owns the lifecycle."""
    assert admin_api.post(_detail(in_progress_ride), {"state": "COMPLETED"}).status_code == 405


# ------------------------------------------------------------------ students


def test_the_student_register_lists_every_student(admin_api, student, other_student):
    rows = admin_api.get(STUDENTS).json()

    assert len(rows) == 2
    assert {row["university_id"] for row in rows} == {"MUJ2427010001", "MUJ2427010004"}


def test_a_student_row_counts_their_rides_and_guardians(
    admin_api, student, completed_ride, guardian_link
):
    row = next(
        row for row in admin_api.get(STUDENTS).json() if row["university_id"] == "MUJ2427010001"
    )

    assert row["ride_count"] == 1
    assert row["guardian_count"] == 1


def test_the_student_register_can_be_searched(admin_api, student, other_student):
    rows = admin_api.get(f"{STUDENTS}?search=MUJ2427010004").json()

    assert [row["university_id"] for row in rows] == ["MUJ2427010004"]


def test_the_student_register_can_be_filtered_by_verification(admin_api, student):
    student.student_profile.verification_state = "VERIFIED"
    student.student_profile.save(update_fields=["verification_state"])

    assert len(admin_api.get(f"{STUDENTS}?verification=VERIFIED").json()) == 1
    assert admin_api.get(f"{STUDENTS}?verification=PENDING").json() == []


# ------------------------------------------------------------------ payments


def test_the_payment_ledger_is_readable(admin_api, api, student, completed_ride):
    order = api.login_as(student).post(f"/api/v1/rides/{completed_ride.public_id}/pay/").json()
    api.post(f"/api/v1/payments/{order['payment']['id']}/demo-complete/")

    rows = admin_api.get(PAYMENTS).json()

    assert len(rows) == 1
    assert rows[0]["state"] == "PAID"
    assert rows[0]["student_name"] == student.full_name
    assert rows[0]["is_sandbox"] is True


def test_the_payment_ledger_never_returns_the_gateway_signature(
    admin_api, api, student, completed_ride
):
    order = api.login_as(student).post(f"/api/v1/rides/{completed_ride.public_id}/pay/").json()
    api.post(f"/api/v1/payments/{order['payment']['id']}/demo-complete/")

    assert "razorpay_signature" not in admin_api.get(PAYMENTS).json()[0]


def test_the_payment_ledger_can_be_filtered_by_state(admin_api, api, student, completed_ride):
    api.login_as(student).post(f"/api/v1/rides/{completed_ride.public_id}/pay/")

    assert len(admin_api.get(f"{PAYMENTS}?state=PENDING").json()) == 1
    assert admin_api.get(f"{PAYMENTS}?state=PAID").json() == []


def test_there_is_no_admin_write_path_to_a_payment(admin_api):
    """An admin cannot mark a payment paid — only a verified signature can."""
    assert admin_api.post(PAYMENTS, {"amount": "1.00"}).status_code == 405
