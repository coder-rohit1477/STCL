"""Guardian authorisation.

A guardian's access is granted by the **student**, never claimed by the guardian.
The flow uses only what already exists:

1. the guardian registers themselves with role GUARDIAN (Phase 1 registration)
2. the student authorises them by phone number, choosing what they may see
3. the student can adjust those permissions, or revoke the link entirely

`Guardian.authorised_at` is what makes a link real; an unauthorised row confers
nothing anywhere in the codebase.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from accounts.models import Guardian, StudentProfile, User
from core import domain
from engagement import services as engagement


@transaction.atomic
def authorise_guardian(
    *,
    student: StudentProfile,
    phone: str,
    relationship: str = "",
    can_view_live_location: bool = True,
    receives_ride_notifications: bool = True,
    receives_sos_alerts: bool = True,
) -> Guardian:
    """Link a registered guardian account to `student` and authorise it."""
    try:
        guardian_user = User.objects.get(phone=phone)
    except User.DoesNotExist as exc:
        raise ValidationError(
            {
                "phone": (
                    "No STCL account with that phone number. Ask them to register "
                    "as a guardian first, then add them here."
                )
            }
        ) from exc

    if guardian_user.role != domain.ROLE_GUARDIAN:
        raise ValidationError({"phone": "That account is not registered as a guardian."})

    if guardian_user.pk == student.user_id:
        raise ValidationError({"phone": "You cannot add yourself as your guardian."})

    link, created = Guardian.objects.get_or_create(
        user=guardian_user,
        student=student,
        defaults={
            "relationship": relationship,
            "can_view_live_location": can_view_live_location,
            "receives_ride_notifications": receives_ride_notifications,
            "receives_sos_alerts": receives_sos_alerts,
            "authorised_at": timezone.now(),
        },
    )

    if not created:
        raise ValidationError({"phone": "That guardian is already linked to your account."})

    engagement.notify(
        guardian_user,
        kind=domain.NOTIFICATION_ANNOUNCEMENT,
        title="You can now follow a student",
        body=(f"{student.user.full_name} has authorised you to see their rides on STCL."),
    )
    return link


@transaction.atomic
def update_guardian(*, student: StudentProfile, public_id, **changes) -> Guardian:
    """Change what one of this student's guardians may see."""
    link = _link_for(student, public_id)

    allowed = {
        "relationship",
        "can_view_live_location",
        "receives_ride_notifications",
        "receives_sos_alerts",
    }
    updates = {key: value for key, value in changes.items() if key in allowed}
    if not updates:
        raise ValidationError("Nothing to update.")

    for field, value in updates.items():
        setattr(link, field, value)
    link.save(update_fields=[*updates, "updated_at"])
    return link


@transaction.atomic
def revoke_guardian(*, student: StudentProfile, public_id) -> None:
    """Remove a guardian's access entirely."""
    link = _link_for(student, public_id)
    guardian_user = link.user
    link.delete()

    engagement.notify(
        guardian_user,
        kind=domain.NOTIFICATION_ANNOUNCEMENT,
        title="Access removed",
        body=f"{student.user.full_name} has removed your access to their rides.",
    )


def _link_for(student: StudentProfile, public_id) -> Guardian:
    """One of `student`'s guardian links, or 404.

    Scoped to the calling student, so a student cannot touch anybody else's
    guardian links.
    """
    try:
        return Guardian.objects.select_related("user").get(public_id=public_id, student=student)
    except Guardian.DoesNotExist as exc:
        raise NotFound("No such guardian.") from exc


def guardians_for(student: StudentProfile):
    """This student's guardian links, newest first."""
    return Guardian.objects.filter(student=student).select_related("user")


def students_for(guardian_user: User):
    """Authorised links this guardian holds."""
    return (
        Guardian.objects.filter(user=guardian_user, authorised_at__isnull=False)
        .select_related("student", "student__user")
        .order_by("student__user__full_name")
    )


def link_between(guardian_user: User, student_id: int) -> Guardian | None:
    """The authorised link between a guardian and a student, if there is one."""
    return (
        Guardian.objects.filter(
            user=guardian_user, student_id=student_id, authorised_at__isnull=False
        )
        .select_related("student")
        .first()
    )
