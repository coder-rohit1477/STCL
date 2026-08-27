"""Emergency (SOS) operations.

**Invariant this module must never break:** raising, acknowledging or resolving
an SOS does not touch `Ride.state`. A student in danger during a trip is still on
that trip; the ride keeps advancing through its own six-state machine, and the
alert runs alongside it on a separate three-state machine. Nothing here imports
`Ride.transition_to` or writes `ride.state`, and a test asserts the ride is
byte-for-byte unchanged across an SOS.
"""

from __future__ import annotations

from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from accounts.models import StudentProfile, User
from core import domain
from engagement import services as engagement
from rides.models import Ride
from safety.models import EmergencyContact, SOSAlert, SOSEvent


class SOSUnavailable(ValidationError):
    """The alert cannot be acted on in its current state."""

    default_code = "sos_unavailable"


def _student_profile_of(user: User) -> StudentProfile | None:
    return getattr(user, "student_profile", None)


@transaction.atomic
def raise_sos(
    *,
    raised_by: User,
    latitude,
    longitude,
    ride: Ride | None = None,
    note: str = "",
) -> SOSEvent:
    """Record an SOS and fan out alerts.

    The location and ride context are captured at trigger time, because that is
    the moment that matters — later movement does not rewrite where the alert
    came from.
    """
    student = _student_profile_of(raised_by)

    # A student may only raise an alert against their own ride.
    if ride is not None and (student is None or ride.student_id != student.pk):
        raise NotFound("No such ride.")

    event = SOSEvent.objects.create(
        raised_by=raised_by,
        student=student,
        ride=ride,
        latitude=latitude,
        longitude=longitude,
        state=domain.SOS_TRIGGERED,
        note=note,
    )

    _fan_out(event)
    return event


def _fan_out(event: SOSEvent) -> None:
    """Create the alert and notification rows for one SOS event.

    Three audiences, each recorded as its own `SOSAlert` so delivery is
    auditable rather than assumed:

    * the raiser's **emergency contacts** — phone numbers, no account
    * the student's **guardians** who opted into SOS alerts
    * every **admin**, who work the queue

    No push, SMS or call is actually placed. Each alert is written with
    `delivered=False` and a reason saying why, so the record never overstates
    what happened.
    """
    alerts: list[SOSAlert] = []
    undeliverable = "No delivery channel is integrated in this prototype phase."

    # 1. Emergency contacts, most important first.
    contacts = EmergencyContact.objects.filter(user=event.raised_by).order_by("priority", "pk")
    for contact in contacts:
        alerts.append(
            SOSAlert(
                event=event,
                contact=contact,
                channel=domain.ALERT_CHANNEL_SMS,
                delivered=False,
                failure_reason=undeliverable,
            )
        )

    # 2. Guardians who asked to hear about emergencies.
    guardian_users: list[User] = []
    if event.student is not None:
        guardian_users = [
            link.user for link in engagement.guardians_of(event.student, for_sos=True)
        ]
        for guardian in guardian_users:
            alerts.append(
                SOSAlert(
                    event=event,
                    recipient_user=guardian,
                    channel=domain.ALERT_CHANNEL_PUSH,
                    delivered=False,
                    failure_reason=undeliverable,
                )
            )

    # 3. Admins.
    admin_users = list(engagement.admins())
    for admin in admin_users:
        alerts.append(
            SOSAlert(
                event=event,
                recipient_user=admin,
                channel=domain.ALERT_CHANNEL_PUSH,
                delivered=False,
                failure_reason=undeliverable,
            )
        )

    if alerts:
        SOSAlert.objects.bulk_create(alerts)

    # In-app notifications for everyone with an account.
    who = event.raised_by.full_name
    where = f"{event.latitude}, {event.longitude}"
    body = f"{who} triggered an emergency alert at {where}."
    if event.ride_id:
        body += f" They are on a ride to {event.ride.dropoff_address}."

    engagement.notify_many(
        [*guardian_users, *admin_users],
        kind=domain.NOTIFICATION_SOS,
        title="Emergency alert",
        body=body,
        ride=event.ride,
    )

    # The raiser gets a confirmation, so the app can show the alert went through.
    engagement.notify(
        event.raised_by,
        kind=domain.NOTIFICATION_SOS,
        title="Emergency alert sent",
        body=(
            f"Your alert was recorded and sent to {len(alerts)} "
            f"{'contact' if len(alerts) == 1 else 'contacts'}."
        ),
        ride=event.ride,
    )


def _locked_event(event_id: int) -> SOSEvent:
    return (
        SOSEvent.objects.select_for_update(of=("self",))
        .select_related("raised_by", "student", "student__user", "ride")
        .get(pk=event_id)
    )


@transaction.atomic
def acknowledge(*, event_id: int, actor: User) -> SOSEvent:
    """An admin takes ownership of an alert: TRIGGERED -> ACKNOWLEDGED."""
    if not actor.is_admin_role:
        raise PermissionDenied("Only an administrator can acknowledge an alert.")

    event = _locked_event(event_id)
    if event.state != domain.SOS_TRIGGERED:
        raise SOSUnavailable(
            f"This alert is already {event.state.lower()} and cannot be acknowledged."
        )

    event.transition_to(domain.SOS_ACKNOWLEDGED, actor=actor)

    engagement.notify(
        event.raised_by,
        kind=domain.NOTIFICATION_SOS,
        title="Help is on the way",
        body=f"{actor.full_name} has seen your emergency alert.",
        ride=event.ride,
    )
    return event


@transaction.atomic
def resolve(*, event_id: int, actor: User, note: str = "") -> SOSEvent:
    """Close an alert: TRIGGERED or ACKNOWLEDGED -> RESOLVED.

    An admin may resolve any alert; the person who raised it may stand their own
    down (a false alarm). Nobody else can.
    """
    event = _locked_event(event_id)

    is_raiser = event.raised_by_id == actor.pk
    if not (actor.is_admin_role or is_raiser):
        raise NotFound("No such alert.")

    if not event.is_open:
        raise SOSUnavailable("This alert is already resolved.")

    if note:
        event.note = f"{event.note}\n{note}".strip() if event.note else note
        event.save(update_fields=["note", "updated_at"])

    event.transition_to(domain.SOS_RESOLVED, actor=actor)

    # Tell the other side it is closed.
    if is_raiser:
        engagement.notify_many(
            list(engagement.admins()),
            kind=domain.NOTIFICATION_SOS,
            title="Alert stood down",
            body=f"{actor.full_name} resolved their own emergency alert.",
            ride=event.ride,
        )
    else:
        engagement.notify(
            event.raised_by,
            kind=domain.NOTIFICATION_SOS,
            title="Alert resolved",
            body=f"{actor.full_name} marked your emergency alert resolved.",
            ride=event.ride,
        )
    return event


# ---------------------------------------------------------------- querysets


def events_for(user: User):
    """Alerts this user is entitled to see.

    * a **student** sees their own
    * a **guardian** sees those of students who authorised them for SOS alerts
    * an **admin** sees everything
    """
    base = SOSEvent.objects.select_related("raised_by", "student", "student__user", "ride")

    if user.is_admin_role:
        return base.order_by("-created_at")

    if user.is_student:
        return base.filter(raised_by=user).order_by("-created_at")

    if user.is_guardian:
        from accounts.models import Guardian

        student_ids = Guardian.objects.filter(
            user=user, authorised_at__isnull=False, receives_sos_alerts=True
        ).values_list("student_id", flat=True)
        return base.filter(student_id__in=student_ids).order_by("-created_at")

    return base.none()


def open_events():
    """The admin queue: alerts still needing attention, newest first."""
    return (
        SOSEvent.objects.filter(state__in=domain.OPEN_SOS_STATES)
        .select_related("raised_by", "student", "student__user", "ride")
        .order_by("-created_at")
    )


def active_ride_for(student: StudentProfile) -> Ride | None:
    """The student's in-flight ride, if any — used to attach context to an SOS."""
    return (
        Ride.objects.filter(student=student)
        .exclude(state__in=domain.TERMINAL_RIDE_STATES)
        .order_by("-created_at")
        .first()
    )
