"""Driver document verification, end to end.

The SRS rule this file guards: **an administrator must approve a driver's
documents before that driver can access the platform.** The acceptance flow is

    register -> submit documents -> PENDING -> admin approves -> VERIFIED -> ONLINE

and every step of it is asserted here, including the steps that must *fail*.
"""

from __future__ import annotations

import pytest

from accounts import verification
from accounts.models import DriverProfile
from core import domain
from rides.models import Ride

DOCUMENTS = "/api/v1/driver/documents/"
PROFILE = "/api/v1/driver/profile/"
VEHICLE = "/api/v1/driver/vehicle/"
QUEUE = "/api/v1/admin/drivers/?awaiting_review=true"
AVAILABILITY = "/api/v1/driver/availability/"


def _approve_url(driver_profile: DriverProfile) -> str:
    return f"/api/v1/admin/drivers/{driver_profile.public_id}/approve/"


def _reject_url(driver_profile: DriverProfile) -> str:
    return f"/api/v1/admin/drivers/{driver_profile.public_id}/reject/"


# ------------------------------------------------------------ the happy path


def test_the_full_acceptance_flow(api, unverified_driver, admin_user):
    """Register -> submit -> PENDING -> approve -> VERIFIED -> ONLINE."""
    profile = unverified_driver.driver_profile
    assert profile.verification_state == domain.VERIFICATION_PENDING
    assert not profile.has_submitted_documents

    # 1. The driver submits documents.
    api.login_as(unverified_driver)
    submitted = api.post(
        DOCUMENTS,
        {"licence_number": "RJ14-2026-0008", "identity_number": "AADHAAR-1234"},
    )
    assert submitted.status_code == 200
    assert submitted.json()["verification_state"] == "PENDING"
    assert submitted.json()["has_submitted_documents"] is True
    assert submitted.json()["can_accept_rides"] is False

    # 2. An unverified driver cannot go online.
    refused = api.post(AVAILABILITY, {"availability": "ONLINE"})
    assert refused.status_code == 403

    # 3. The admin sees them in the queue.
    api.logout_user().login_as(admin_user)
    queue = api.get(QUEUE)
    assert queue.status_code == 200
    assert str(profile.public_id) in [row["id"] for row in queue.json()]

    # 4. The admin approves.
    approved = api.post(_approve_url(profile))
    assert approved.status_code == 200
    assert approved.json()["verification_state"] == "VERIFIED"
    assert approved.json()["verified_by_name"] == admin_user.full_name

    # 5. The driver refreshes, sees VERIFIED, and can now go online.
    api.logout_user().login_as(unverified_driver)
    assert api.get(PROFILE).json()["verification_state"] == "VERIFIED"

    online = api.post(AVAILABILITY, {"availability": "ONLINE"})
    assert online.status_code == 200
    assert online.json()["can_accept_rides"] is True


def test_approving_does_not_put_the_driver_online(api, submitted_driver, admin_user):
    """Verification is permission to work, not a decision to start working."""
    profile = submitted_driver.driver_profile
    api.login_as(admin_user).post(_approve_url(profile))

    profile.refresh_from_db()
    assert profile.is_verified
    assert profile.is_online is False


def test_a_verified_driver_leaves_the_pending_queue(api, submitted_driver, admin_user):
    api.login_as(admin_user)
    api.post(_approve_url(submitted_driver.driver_profile))

    assert str(submitted_driver.driver_profile.public_id) not in [
        row["id"] for row in api.get(QUEUE).json()
    ]


# -------------------------------------------------------------- the queue


def test_a_driver_who_submitted_nothing_is_not_in_the_admin_queue(
    api, unverified_driver, admin_user
):
    """The queue answers "who is waiting on me?", not "who exists?"."""
    api.login_as(admin_user)

    ids = [row["id"] for row in api.get(QUEUE).json()]
    assert str(unverified_driver.driver_profile.public_id) not in ids


def test_the_driver_register_can_be_filtered_by_verification_state(
    api, submitted_driver, verified_online_driver, admin_user
):
    api.login_as(admin_user)

    pending = api.get("/api/v1/admin/drivers/?verification=PENDING").json()
    verified = api.get("/api/v1/admin/drivers/?verification=VERIFIED").json()

    assert {row["verification_state"] for row in pending} == {"PENDING"}
    assert {row["verification_state"] for row in verified} == {"VERIFIED"}
    assert str(verified_online_driver.driver_profile.public_id) in [row["id"] for row in verified]


def test_an_unknown_filter_value_is_ignored_rather_than_erroring(api, submitted_driver, admin_user):
    api.login_as(admin_user)

    response = api.get("/api/v1/admin/drivers/?verification=BANANA")

    assert response.status_code == 200
    assert len(response.json()) >= 1


def test_the_admin_sees_the_three_reviewable_documents(api, submitted_driver, admin_user):
    api.login_as(admin_user)

    detail = api.get(f"/api/v1/admin/drivers/{submitted_driver.driver_profile.public_id}/")

    assert detail.status_code == 200
    documents = detail.json()["documents"]
    assert [document["kind"] for document in documents] == [
        "LICENCE",
        "IDENTITY",
        "VEHICLE_RC",
    ]
    licence = documents[0]
    assert licence["reference"] == "RJ14-2026-0008"
    # No scan was attached, and the payload says so rather than implying one.
    assert licence["has_file"] is False
    assert licence["file_url"] is None


# --------------------------------------------------------------- rejection


def test_rejection_records_a_reason_the_driver_can_read(api, submitted_driver, admin_user):
    api.login_as(admin_user)

    rejected = api.post(
        _reject_url(submitted_driver.driver_profile),
        {"reason": "The licence photograph is unreadable."},
    )

    assert rejected.status_code == 200
    assert rejected.json()["verification_state"] == "REJECTED"

    api.logout_user().login_as(submitted_driver)
    mine = api.get(PROFILE).json()
    assert mine["verification_state"] == "REJECTED"
    assert mine["rejection_reason"] == "The licence photograph is unreadable."


def test_rejection_requires_a_reason(api, submitted_driver, admin_user):
    api.login_as(admin_user)

    assert api.post(_reject_url(submitted_driver.driver_profile), {"reason": ""}).status_code == 400
    assert api.post(_reject_url(submitted_driver.driver_profile), {}).status_code == 400

    submitted_driver.driver_profile.refresh_from_db()
    assert submitted_driver.driver_profile.verification_state == "PENDING"


def test_rejection_takes_a_driver_offline(api, verified_online_driver, admin_user):
    """A driver whose approval is withdrawn must leave the dispatch pool.

    Reached through the model's own transition rather than the endpoint, because
    VERIFIED -> REJECTED is refused at the service layer in this phase.
    """
    profile = verified_online_driver.driver_profile
    assert profile.is_online

    profile.verification_state = domain.VERIFICATION_PENDING
    profile.save(update_fields=["verification_state"])
    profile.transition_verification_to(
        domain.VERIFICATION_REJECTED, actor=admin_user, reason="Licence expired."
    )

    profile.refresh_from_db()
    assert profile.is_online is False
    assert profile.can_accept_rides is False


def test_a_rejected_driver_can_resubmit_and_returns_to_pending(api, submitted_driver, admin_user):
    api.login_as(admin_user).post(
        _reject_url(submitted_driver.driver_profile), {"reason": "Unreadable."}
    )

    api.logout_user().login_as(submitted_driver)
    resubmitted = api.post(DOCUMENTS, {"identity_number": "AADHAAR-9999"})

    assert resubmitted.status_code == 200
    assert resubmitted.json()["verification_state"] == "PENDING"
    # The stale reason is cleared — it no longer applies to what was handed in.
    assert resubmitted.json()["rejection_reason"] == ""


def test_a_resubmitted_driver_reappears_in_the_admin_queue(api, submitted_driver, admin_user):
    api.login_as(admin_user).post(
        _reject_url(submitted_driver.driver_profile), {"reason": "Unreadable."}
    )
    api.logout_user().login_as(submitted_driver).post(DOCUMENTS, {"identity_number": "AAD-1"})

    api.logout_user().login_as(admin_user)
    assert str(submitted_driver.driver_profile.public_id) in [
        row["id"] for row in api.get(QUEUE).json()
    ]


# ------------------------------------------------ what must not be possible


def test_a_driver_cannot_verify_themselves(api, submitted_driver):
    """There is no field in the submission that could set a verification state."""
    api.login_as(submitted_driver)

    response = api.post(
        DOCUMENTS,
        {
            "licence_number": "RJ14-2026-0008",
            "verification_state": "VERIFIED",
            "is_online": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["verification_state"] == "PENDING"
    assert response.json()["is_online"] is False


def test_a_driver_cannot_approve_another_driver(api, submitted_driver, verified_online_driver):
    api.login_as(verified_online_driver)

    assert api.post(_approve_url(submitted_driver.driver_profile)).status_code == 403


def test_a_student_cannot_approve_a_driver(api, submitted_driver, student):
    api.login_as(student)

    assert api.post(_approve_url(submitted_driver.driver_profile)).status_code == 403


def test_approving_a_driver_who_submitted_nothing_is_refused(api, unverified_driver, admin_user):
    api.login_as(admin_user)

    response = api.post(_approve_url(unverified_driver.driver_profile))

    assert response.status_code == 400
    unverified_driver.driver_profile.refresh_from_db()
    assert unverified_driver.driver_profile.verification_state == "PENDING"


def test_approving_twice_is_refused_rather_than_re_stamping_the_auditor(
    api, submitted_driver, admin_user
):
    api.login_as(admin_user)
    first = api.post(_approve_url(submitted_driver.driver_profile))
    second = api.post(_approve_url(submitted_driver.driver_profile))

    assert first.status_code == 200
    assert second.status_code == 400


def test_a_verified_driver_cannot_swap_the_licence_an_admin_approved(
    api, submitted_driver, admin_user
):
    api.login_as(admin_user).post(_approve_url(submitted_driver.driver_profile))

    api.logout_user().login_as(submitted_driver)
    response = api.post(DOCUMENTS, {"licence_number": "RJ14-2026-9999"})

    assert response.status_code == 400
    submitted_driver.driver_profile.refresh_from_db()
    assert submitted_driver.driver_profile.licence_number == "RJ14-2026-0008"


def test_submitting_someone_elses_licence_number_is_refused(
    api, unverified_driver, verified_online_driver
):
    api.login_as(unverified_driver)

    response = api.post(
        DOCUMENTS,
        {"licence_number": verified_online_driver.driver_profile.licence_number},
    )

    assert response.status_code == 400
    assert "licence_number" in response.json()


def test_an_empty_submission_is_refused(api, unverified_driver):
    api.login_as(unverified_driver)

    assert api.post(DOCUMENTS, {}).status_code == 400


def test_a_student_has_no_driver_profile_endpoint(api, student):
    assert api.login_as(student).get(PROFILE).status_code == 403


def test_verifying_a_driver_never_moves_a_ride(api, requested_ride, submitted_driver, admin_user):
    """The verification machine is independent of the ride machine."""
    before = Ride.objects.get(pk=requested_ride.pk)

    api.login_as(admin_user).post(_approve_url(submitted_driver.driver_profile))

    after = Ride.objects.get(pk=requested_ride.pk)
    assert after.state == before.state
    assert after.updated_at == before.updated_at


# ------------------------------------------------------------------ vehicle


def test_a_driver_registers_a_vehicle_pending_and_it_verifies_with_them(
    api, submitted_driver, admin_user
):
    api.login_as(submitted_driver)
    registered = api.post(
        VEHICLE,
        {
            "registration_number": "RJ14-CA-5555",
            "make": "Hyundai",
            "model": "Aura",
            "colour": "Silver",
        },
    )
    assert registered.status_code == 201
    assert registered.json()["verification_state"] == "PENDING"

    api.logout_user().login_as(admin_user)
    api.post(_approve_url(submitted_driver.driver_profile))

    api.logout_user().login_as(submitted_driver)
    assert api.get(VEHICLE).json()[0]["verification_state"] == "VERIFIED"


def test_a_driver_cannot_verify_their_own_vehicle(api, submitted_driver):
    api.login_as(submitted_driver)

    response = api.post(
        VEHICLE,
        {
            "registration_number": "RJ14-CA-5556",
            "make": "Hyundai",
            "model": "Aura",
            "verification_state": "VERIFIED",
        },
    )

    assert response.status_code == 201
    assert response.json()["verification_state"] == "PENDING"


def test_registering_a_second_vehicle_deactivates_the_first(api, submitted_driver):
    api.login_as(submitted_driver)
    api.post(VEHICLE, {"registration_number": "RJ14-CA-1111", "make": "A", "model": "B"})
    api.post(VEHICLE, {"registration_number": "RJ14-CA-2222", "make": "C", "model": "D"})

    rows = api.get(VEHICLE).json()
    active = [row for row in rows if row["is_active"]]
    assert len(active) == 1
    assert active[0]["registration_number"] == "RJ14-CA-2222"


def test_a_driver_cannot_claim_another_drivers_registration_number(api, unverified_driver, vehicle):
    api.login_as(unverified_driver)

    response = api.post(
        VEHICLE,
        {
            "registration_number": vehicle.registration_number,
            "make": "Impostor",
            "model": "Clone",
        },
    )

    assert response.status_code == 400
    assert "registration_number" in response.json()


# ------------------------------------------------- the state machine itself


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("PENDING", "VERIFIED"),
        ("PENDING", "REJECTED"),
        ("REJECTED", "PENDING"),
    ],
)
def test_legal_verification_transitions(source, target):
    assert domain.can_transition_verification(source, target)


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("VERIFIED", "REJECTED"),
        ("VERIFIED", "PENDING"),
        ("REJECTED", "VERIFIED"),
    ],
)
def test_illegal_verification_transitions_rejected(source, target):
    assert not domain.can_transition_verification(source, target)


def test_an_illegal_transition_raises_rather_than_persisting(db, verified_online_driver):
    from core.exceptions import InvalidStateTransition

    profile = verified_online_driver.driver_profile

    with pytest.raises(InvalidStateTransition):
        profile.transition_verification_to(domain.VERIFICATION_PENDING)

    profile.refresh_from_db()
    assert profile.verification_state == "VERIFIED"


def test_submitting_documents_notifies_every_admin(api, unverified_driver, admin_user):
    from engagement.models import Notification

    api.login_as(unverified_driver).post(DOCUMENTS, {"licence_number": "RJ14-2026-0008"})

    assert Notification.objects.filter(
        recipient=admin_user, kind=domain.NOTIFICATION_VERIFICATION
    ).exists()


def test_approval_notifies_the_driver(api, submitted_driver, admin_user):
    from engagement.models import Notification

    api.login_as(admin_user).post(_approve_url(submitted_driver.driver_profile))

    assert Notification.objects.filter(
        recipient=submitted_driver,
        kind=domain.NOTIFICATION_VERIFICATION,
        title="You are verified",
    ).exists()


def test_verification_service_is_the_only_writer(db, submitted_driver, admin_user):
    """A direct service call and the endpoint produce the same result."""
    driver = verification.approve(
        public_id=submitted_driver.driver_profile.public_id, actor=admin_user
    )

    assert driver.verification_state == "VERIFIED"
    assert driver.verified_by_id == admin_user.pk
    assert driver.verified_at is not None
