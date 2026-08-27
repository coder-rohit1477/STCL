"""Notification delivery.

One place that writes `Notification` rows, so every feature notifies the same
way and the "who should hear about this" rules live in exactly one file.

**Nothing here sends a push.** `Notification.pushed_at` stays null until Firebase
Cloud Messaging is integrated in a later phase; `pending_push_tokens` exists so
that phase has a clean seam to plug into. Clients see changes by polling.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from accounts.models import Guardian, StudentProfile, User
from core import domain
from engagement.models import DeviceToken, Notification


def notify(
    recipient: User,
    *,
    kind: str,
    title: str,
    body: str,
    ride=None,
) -> Notification:
    """Persist one in-app notification for one user."""
    return Notification.objects.create(
        recipient=recipient,
        kind=kind,
        title=title,
        body=body,
        ride=ride,
    )


def notify_many(
    recipients,
    *,
    kind: str,
    title: str,
    body: str,
    ride=None,
) -> list[Notification]:
    """Persist the same notification for several users, skipping duplicates.

    De-duplicates by user id: a guardian who is also an emergency contact should
    not get the same row twice.
    """
    seen: set[int] = set()
    rows: list[Notification] = []
    for recipient in recipients:
        if recipient is None or recipient.pk in seen:
            continue
        seen.add(recipient.pk)
        rows.append(
            Notification(
                recipient=recipient,
                kind=kind,
                title=title,
                body=body,
                ride=ride,
            )
        )
    if not rows:
        return []
    return Notification.objects.bulk_create(rows)


# ----------------------------------------------------------------- audiences


def guardians_of(
    student: StudentProfile,
    *,
    for_ride_updates: bool = False,
    for_sos: bool = False,
):
    """Authorised guardians of `student`, filtered by what they opted into.

    Only authorised links count — a pending link confers nothing. Pass one of
    the flags to respect that guardian's notification preferences.
    """
    links = Guardian.objects.filter(student=student, authorised_at__isnull=False).select_related(
        "user"
    )
    if for_ride_updates:
        links = links.filter(receives_ride_notifications=True)
    if for_sos:
        links = links.filter(receives_sos_alerts=True)
    return links


def admins():
    """Active admin accounts — the recipients of the SOS queue."""
    return User.objects.filter(role=domain.ROLE_ADMIN, is_active=True)


def notify_guardians_of_ride(
    student: StudentProfile,
    *,
    title: str,
    body: str,
    ride=None,
) -> list[Notification]:
    """Tell a student's guardians about a ride event.

    Called alongside the student's own notification in the ride lifecycle, so a
    guardian's inbox tracks the ride without the ride code needing to know what a
    guardian is.
    """
    links = guardians_of(student, for_ride_updates=True)
    return notify_many(
        [link.user for link in links],
        kind=domain.NOTIFICATION_RIDE_UPDATE,
        title=title,
        body=body,
        ride=ride,
    )


# -------------------------------------------------------------- inbox actions


def unread_count(user: User) -> int:
    return Notification.objects.filter(recipient=user, is_read=False).count()


@transaction.atomic
def mark_read(notification: Notification) -> Notification:
    """Idempotent: marking an already-read notification changes nothing."""
    if notification.is_read:
        return notification
    notification.is_read = True
    notification.read_at = timezone.now()
    notification.save(update_fields=["is_read", "read_at", "updated_at"])
    return notification


@transaction.atomic
def mark_all_read(user: User) -> int:
    """Mark every unread notification read. Returns how many changed."""
    return Notification.objects.filter(recipient=user, is_read=False).update(
        is_read=True, read_at=timezone.now(), updated_at=timezone.now()
    )


# ------------------------------------------------------------- device tokens


@transaction.atomic
def register_device(user: User, *, token: str, platform: str = "android") -> DeviceToken:
    """Record a device's push token, reactivating it if it was retired.

    Tokens are globally unique, so a device that moves between accounts is
    re-pointed at the new owner rather than rejected.
    """
    device, created = DeviceToken.objects.get_or_create(
        token=token,
        defaults={"user": user, "platform": platform, "is_active": True},
    )
    if not created:
        device.user = user
        device.platform = platform
        device.is_active = True
        device.save(update_fields=["user", "platform", "is_active", "updated_at"])
    return device


@transaction.atomic
def retire_device(user: User, *, token: str) -> bool:
    """Deactivate one of this user's device tokens. True if one changed."""
    updated = DeviceToken.objects.filter(user=user, token=token, is_active=True).update(
        is_active=False, updated_at=timezone.now()
    )
    return bool(updated)


def pending_push_tokens(notification: Notification):
    """Active tokens a notification would be pushed to.

    The seam for Firebase Cloud Messaging. Nothing calls this to send yet — it
    exists so that phase has an obvious place to start, and so the admin can see
    which devices *would* be reached.
    """
    return DeviceToken.objects.filter(user=notification.recipient, is_active=True).values_list(
        "token", flat=True
    )
