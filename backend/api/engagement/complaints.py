"""Complaint handling.

The SRS requires that a user can report an issue and that an administrator can
work it through to a resolution. That is this module: one writer of `Complaint`
rows, one place where the admin's transitions are authorised.

**Invariant:** a complaint never moves a ride. `Ride.transition_to` is not
called here and `ride.state` is never written — a resolved complaint about a
cancelled ride leaves that ride cancelled. A test asserts the ride is unchanged
across a complaint's whole lifecycle.
"""

from __future__ import annotations

from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from accounts.models import User
from core import domain
from engagement import services as engagement
from engagement.models import Complaint
from rides.models import Ride


class ComplaintUnavailable(ValidationError):
    """The complaint cannot be moved as asked."""

    default_code = "complaint_unavailable"


#: Cap on how many complaints a list endpoint returns. Same reasoning as the
#: notification inbox: a prototype does not need cursors, and an unbounded list
#: is a footgun.
LIST_LIMIT = 200


# ------------------------------------------------------------- raising one


@transaction.atomic
def raise_complaint(
    *,
    raised_by: User,
    subject: str,
    description: str,
    ride_public_id=None,
) -> Complaint:
    """File a complaint, optionally about a specific ride.

    The ride is resolved through the caller's own relationship to it, so a
    student cannot attach a complaint to somebody else's trip in order to read
    it back later.
    """
    ride: Ride | None = None
    if ride_public_id:
        ride = _ride_for(raised_by, ride_public_id)

    complaint = Complaint.objects.create(
        raised_by=raised_by,
        ride=ride,
        subject=subject,
        description=description,
        state=domain.COMPLAINT_OPEN,
    )

    engagement.notify_many(
        list(engagement.admins()),
        kind=domain.NOTIFICATION_ANNOUNCEMENT,
        title="New complaint",
        body=f"{raised_by.full_name} reported: {subject}",
        ride=ride,
    )
    engagement.notify(
        raised_by,
        kind=domain.NOTIFICATION_ANNOUNCEMENT,
        title="Complaint received",
        body="An administrator will review it. You can follow it in your complaints list.",
        ride=ride,
    )
    return complaint


def _ride_for(user: User, ride_public_id) -> Ride:
    """A ride the caller is party to, or 404.

    404 rather than 403 on purpose: a caller who is not party to a ride should
    not be able to confirm it exists — the same rule the ride endpoints follow.
    """
    ride = Ride.objects.filter(public_id=ride_public_id).select_related("student").first()
    if ride is None:
        raise NotFound("No such ride.")

    if user.is_student:
        student = getattr(user, "student_profile", None)
        if student is not None and ride.student_id == student.pk:
            return ride
    elif user.is_driver:
        driver = getattr(user, "driver_profile", None)
        if driver is not None and ride.driver_id == driver.pk:
            return ride

    raise NotFound("No such ride.")


# ------------------------------------------------------------- admin actions


@transaction.atomic
def set_state(*, public_id, actor: User, target: str, response: str = "") -> Complaint:
    """Move a complaint through its lifecycle, as an admin.

    `response` is the admin's reply to the person who complained — it is
    required when closing one, because "RESOLVED" with no explanation tells the
    student nothing.
    """
    if not actor.is_admin_role:
        raise PermissionDenied("Only an administrator can work a complaint.")

    complaint = _locked_complaint(public_id)

    if not complaint.is_open:
        raise ComplaintUnavailable(
            f"That complaint is already {complaint.state.replace('_', ' ').lower()}."
        )
    if target not in complaint.allowed_transitions:
        raise ComplaintUnavailable(
            f"A complaint that is {complaint.state} cannot move to {target}. "
            f"Allowed: {', '.join(complaint.allowed_transitions)}."
        )
    if target in domain.TERMINAL_COMPLAINT_STATES and not response.strip():
        raise ValidationError(
            {"response": "Write a response — the person who complained will see it."}
        )

    complaint.transition_to(target, actor=actor, response=response.strip())

    engagement.notify(
        complaint.raised_by,
        kind=domain.NOTIFICATION_ANNOUNCEMENT,
        title=f"Complaint {complaint.state.replace('_', ' ').lower()}",
        body=(
            complaint.resolution_note or f"An administrator is now reviewing '{complaint.subject}'."
        ),
        ride=complaint.ride,
    )
    return complaint


def _locked_complaint(public_id) -> Complaint:
    try:
        return (
            Complaint.objects.select_for_update(of=("self",))
            .select_related("raised_by")
            .get(public_id=public_id)
        )
    except Complaint.DoesNotExist as exc:
        raise NotFound("No such complaint.") from exc


# ---------------------------------------------------------------- querysets


def _base():
    return Complaint.objects.select_related(
        "raised_by", "ride", "ride__student", "ride__student__user", "handled_by"
    )


def for_user(user: User):
    """Complaints this user is entitled to see.

    An **admin** sees every complaint; anybody else sees only their own.
    """
    if user.is_admin_role:
        return _base().order_by("-created_at")
    return _base().filter(raised_by=user).order_by("-created_at")


def visible_one(user: User, public_id) -> Complaint:
    complaint = for_user(user).filter(public_id=public_id).first()
    if complaint is None:
        raise NotFound("No such complaint.")
    return complaint


def counts() -> dict[str, int]:
    """One complaint count per state — for the admin dashboard."""
    from django.db.models import Count

    tally = {
        row["state"]: row["total"]
        for row in Complaint.objects.values("state").annotate(total=Count("pk"))
    }
    return {state: tally.get(state, 0) for state in domain.values("complaintStates")}
