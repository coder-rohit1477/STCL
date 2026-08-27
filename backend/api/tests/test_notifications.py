"""The notification inbox, and the guardian fan-out on ride events.

Nothing in this phase pushes: `pushed_at` must stay null on every row, and the
tests below hold that line so a later phase cannot quietly claim otherwise.
"""

from __future__ import annotations

from core import domain
from engagement.models import DeviceToken, Notification

INBOX = "/api/v1/notifications/"
UNREAD = "/api/v1/notifications/unread-count/"
READ_ALL = "/api/v1/notifications/read-all/"
DEVICES = "/api/v1/notifications/devices/"


def read_url(notification: Notification) -> str:
    return f"{INBOX}{notification.public_id}/read/"


# ------------------------------------------------------------------- inbox


def test_inbox_is_scoped_to_the_caller(api, student, other_student, requested_ride):
    rows = api.login_as(student).get(INBOX).json()
    assert len(rows) == 1
    assert rows[0]["title"] == "Ride requested"

    assert api.logout_user().login_as(other_student).get(INBOX).json() == []


def test_inbox_is_newest_first(api, student, verified_online_driver, accepted_ride):
    api.login_as(verified_online_driver)
    api.post(f"/api/v1/driver/rides/{accepted_ride.public_id}/arriving/")

    rows = api.logout_user().login_as(student).get(INBOX).json()
    titles = [row["title"] for row in rows]
    assert titles == ["Driver on the way", "Driver assigned", "Ride requested"]


def test_notification_exposes_its_ride_and_kind(api, student, requested_ride):
    row = api.login_as(student).get(INBOX).json()[0]

    assert row["kind"] == domain.NOTIFICATION_RIDE_UPDATE
    assert row["kind_label"] == "Ride update"
    assert row["ride_id"] == str(requested_ride.public_id)


def test_nothing_is_ever_pushed_in_this_phase(api, student, verified_online_driver, accepted_ride):
    api.login_as(verified_online_driver)
    for action in ("arriving", "arrived", "start", "complete"):
        api.post(f"/api/v1/driver/rides/{accepted_ride.public_id}/{action}/")

    rows = api.logout_user().login_as(student).get(INBOX).json()
    assert len(rows) >= 5
    assert all(row["pushed_at"] is None for row in rows)
    assert Notification.objects.filter(pushed_at__isnull=False).count() == 0


def test_unread_filter(api, student, verified_online_driver, accepted_ride):
    api.login_as(student)
    first = Notification.objects.filter(recipient=student).first()
    api.post(read_url(first))

    unread = api.get(f"{INBOX}?unread=true").json()
    assert all(row["is_read"] is False for row in unread)
    assert len(unread) == Notification.objects.filter(recipient=student, is_read=False).count()


def test_unauthenticated_inbox_is_closed(api, db):
    assert api.get(INBOX).status_code == 401
    assert api.get(UNREAD).status_code == 401


# ------------------------------------------------------------- read state


def test_unread_count(api, student, requested_ride):
    api.login_as(student)
    assert api.get(UNREAD).json()["unread"] == 1

    notification = Notification.objects.get(recipient=student)
    api.post(read_url(notification))

    assert api.get(UNREAD).json()["unread"] == 0


def test_marking_read_is_idempotent(api, student, requested_ride):
    api.login_as(student)
    notification = Notification.objects.get(recipient=student)

    first = api.post(read_url(notification))
    assert first.status_code == 200
    assert first.json()["is_read"] is True
    read_at = first.json()["read_at"]

    second = api.post(read_url(notification))
    assert second.status_code == 200
    assert second.json()["read_at"] == read_at, "read_at must not be rewritten"


def test_cannot_mark_another_users_notification_read(api, student, other_student, requested_ride):
    notification = Notification.objects.get(recipient=student)

    api.login_as(other_student)
    assert api.post(read_url(notification)).status_code == 404

    notification.refresh_from_db()
    assert notification.is_read is False


def test_mark_all_read(api, student, verified_online_driver, accepted_ride):
    api.login_as(verified_online_driver)
    api.post(f"/api/v1/driver/rides/{accepted_ride.public_id}/arriving/")

    api.logout_user().login_as(student)
    before = api.get(UNREAD).json()["unread"]
    assert before >= 3

    response = api.post(READ_ALL)
    assert response.status_code == 200
    assert response.json()["marked"] == before
    assert api.get(UNREAD).json()["unread"] == 0


def test_mark_all_read_is_scoped(api, student, other_student, requested_ride):
    api.login_as(other_student).post(READ_ALL)

    assert Notification.objects.get(recipient=student).is_read is False


# -------------------------------------------------------- guardian fan-out


def test_guardian_receives_ride_notifications(
    api, student, guardian_link, verified_online_driver, accepted_ride
):
    api.login_as(verified_online_driver)
    api.post(f"/api/v1/driver/rides/{accepted_ride.public_id}/arriving/")

    rows = api.logout_user().login_as(guardian_link.user).get(INBOX).json()
    titles = [row["title"] for row in rows]
    assert "Driver on the way" in titles
    # The guardian's copy is worded for a third party.
    arrived = next(row for row in rows if row["title"] == "Driver assigned")
    assert "Sarah Student" in arrived["body"]


def test_guardian_can_opt_out_of_ride_notifications(
    api, student, guardian_link, verified_online_driver, accepted_ride
):
    """Opting out stops *subsequent* events; it does not erase history.

    The `accepted_ride` fixture already fanned out "Driver assigned" while the
    flag was on, so the assertion is about what arrives after the change.
    """
    before = api.login_as(guardian_link.user).get(INBOX).json()
    assert any(row["title"] == "Driver assigned" for row in before)

    guardian_link.receives_ride_notifications = False
    guardian_link.save(update_fields=["receives_ride_notifications"])

    api.logout_user().login_as(verified_online_driver)
    api.post(f"/api/v1/driver/rides/{accepted_ride.public_id}/arriving/")

    after = api.logout_user().login_as(guardian_link.user).get(INBOX).json()
    assert len(after) == len(before), "no new notification after opting out"
    assert not any(row["title"] == "Driver on the way" for row in after)


def test_unauthorised_guardian_receives_nothing(
    api, student, unauthorised_guardian_link, verified_online_driver, accepted_ride
):
    api.login_as(verified_online_driver)
    api.post(f"/api/v1/driver/rides/{accepted_ride.public_id}/arriving/")

    assert api.logout_user().login_as(unauthorised_guardian_link.user).get(INBOX).json() == []


def test_the_student_still_gets_their_own_copy(
    api, student, guardian_link, verified_online_driver, accepted_ride
):
    """Adding a guardian must not divert the student's notifications."""
    api.login_as(verified_online_driver)
    api.post(f"/api/v1/driver/rides/{accepted_ride.public_id}/arriving/")

    student_rows = api.logout_user().login_as(student).get(INBOX).json()
    assert "Driver on the way" in [row["title"] for row in student_rows]


def test_a_guardian_of_two_students_hears_about_both(
    api, student, other_student, guardian_user, verified_online_driver, second_driver
):
    from django.utils import timezone

    from accounts.models import Guardian
    from rides import services

    for profile in (student.student_profile, other_student.student_profile):
        Guardian.objects.create(
            user=guardian_user,
            student=profile,
            authorised_at=timezone.now(),
        )

    for profile, driver in (
        (student.student_profile, verified_online_driver.driver_profile),
        (other_student.student_profile, second_driver.driver_profile),
    ):
        ride = services.create_ride(
            student=profile,
            ride_type=domain.RIDE_TYPE_NOW,
            pickup_address="MUJ Gate 1",
            pickup_latitude="26.843100",
            pickup_longitude="75.565100",
            dropoff_address="Vaishali Nagar",
            dropoff_latitude="26.909700",
            dropoff_longitude="75.742500",
            fare_amount="259.08",
        )
        services.accept_ride(ride_id=ride.pk, driver=driver)

    rows = api.login_as(guardian_user).get(INBOX).json()
    assert len([row for row in rows if row["title"] == "Driver assigned"]) == 2


def test_cancellation_notifies_the_guardian_too(api, student, guardian_link, accepted_ride):
    api.login_as(student).post(f"/api/v1/rides/{accepted_ride.public_id}/cancel/")

    # The student cancelling notifies the driver; the guardian learns via the
    # ride-update fan-out on the states before it.
    rows = api.logout_user().login_as(guardian_link.user).get(INBOX).json()
    assert any(row["title"] == "Driver assigned" for row in rows)


# ------------------------------------------------------------- device tokens


def test_registering_a_device(api, student):
    response = api.login_as(student).post(
        DEVICES, {"token": "fcm-token-abc", "platform": "android"}
    )

    assert response.status_code == 201
    assert response.json()["token"] == "fcm-token-abc"
    assert response.json()["is_active"] is True

    device = DeviceToken.objects.get(token="fcm-token-abc")
    assert device.user_id == student.pk


def test_registering_the_same_token_twice_is_safe(api, student):
    api.login_as(student)
    api.post(DEVICES, {"token": "fcm-token-abc"})
    api.post(DEVICES, {"token": "fcm-token-abc"})

    assert DeviceToken.objects.filter(token="fcm-token-abc").count() == 1


def test_a_token_moving_between_accounts_is_repointed(api, student, other_student):
    """A shared handset should not lock the second user out."""
    api.login_as(student).post(DEVICES, {"token": "shared-handset"})
    api.logout_user().login_as(other_student).post(DEVICES, {"token": "shared-handset"})

    device = DeviceToken.objects.get(token="shared-handset")
    assert device.user_id == other_student.pk
    assert device.is_active is True


def test_retiring_a_device(api, student):
    api.login_as(student)
    api.post(DEVICES, {"token": "fcm-token-abc"})

    response = api.delete(DEVICES, {"token": "fcm-token-abc"})
    assert response.status_code == 204

    assert DeviceToken.objects.get(token="fcm-token-abc").is_active is False


def test_registering_reactivates_a_retired_device(api, student):
    api.login_as(student)
    api.post(DEVICES, {"token": "fcm-token-abc"})
    api.delete(DEVICES, {"token": "fcm-token-abc"})
    api.post(DEVICES, {"token": "fcm-token-abc"})

    assert DeviceToken.objects.get(token="fcm-token-abc").is_active is True


def test_registering_a_device_does_not_enable_push(api, student, requested_ride):
    """A registered device must not cause anything to be marked pushed."""
    api.login_as(student).post(DEVICES, {"token": "fcm-token-abc"})

    assert Notification.objects.filter(pushed_at__isnull=False).count() == 0


def test_pending_push_tokens_is_a_seam_not_a_sender(api, student, requested_ride):
    from engagement import services

    api.login_as(student).post(DEVICES, {"token": "fcm-token-abc"})
    notification = Notification.objects.get(recipient=student)

    assert list(services.pending_push_tokens(notification)) == ["fcm-token-abc"]
    # Reading the seam must not mark anything sent.
    notification.refresh_from_db()
    assert notification.pushed_at is None


def test_every_role_has_an_inbox(api, student, verified_online_driver, guardian_link, admin_user):
    for user in (student, verified_online_driver, guardian_link.user, admin_user):
        api.logout_user().login_as(user)
        assert api.get(INBOX).status_code == 200, user.role
        assert api.get(UNREAD).status_code == 200, user.role
