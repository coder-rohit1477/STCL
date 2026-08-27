"""Driver document verification.

The SRS requires that a driver submit documents and that an **administrator
approve them before the driver can access the platform**. That rule is enforced
in exactly two places, and both are here or one call away:

* `submit_documents` puts a driver into PENDING and takes them offline, so a
  driver cannot keep working while a fresh submission is unreviewed
* `approve` / `reject` are the only functions that write VERIFIED or REJECTED,
  and both go through `DriverProfile.transition_verification_to`, which refuses
  a move the shared contract does not allow

`DriverProfile.can_accept_rides` (verified **and** online) is what the ride
endpoints already check via `IsVerifiedDriver` and
`services.assert_driver_can_accept` — this module does not need to duplicate it.

**Invariant:** nothing here touches `Ride.state`. Approving or rejecting a
driver never moves a ride; `rides.models` is not imported.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from accounts.models import DriverProfile, User
from core import domain
from engagement import services as engagement
from fleet.models import Vehicle


class VerificationUnavailable(ValidationError):
    """The driver cannot be verified in their current state."""

    default_code = "verification_unavailable"


# --------------------------------------------------------------- driver side


@transaction.atomic
def submit_documents(
    *,
    driver: DriverProfile,
    licence_number: str | None = None,
    identity_number: str | None = None,
    licence_document=None,
    identity_document=None,
) -> DriverProfile:
    """Record a driver's documents and hand them to the admin queue.

    Submitting always lands the driver in PENDING:

    * from PENDING it is a re-upload — the state does not change, only the files
    * from REJECTED it is a resubmission, which the contract permits, and it
      clears the stale rejection reason
    * from VERIFIED it is refused. VERIFIED is terminal in this phase, so a
      verified driver cannot quietly swap the licence an admin approved.

    The driver is also taken **offline**, because a submission that has not been
    reviewed must not leave them in the dispatch pool.
    """
    if driver.verification_state == domain.VERIFICATION_VERIFIED:
        raise VerificationUnavailable(
            "Your documents are already verified. Contact an administrator to change them."
        )

    fields: list[str] = []

    if licence_number:
        clash = (
            DriverProfile.objects.filter(licence_number=licence_number)
            .exclude(pk=driver.pk)
            .exists()
        )
        if clash:
            raise ValidationError(
                {"licence_number": "Another driver has already registered that licence number."}
            )
        driver.licence_number = licence_number
        fields.append("licence_number")

    if identity_number is not None:
        driver.identity_number = identity_number
        fields.append("identity_number")

    if licence_document is not None:
        driver.licence_document = licence_document
        fields.append("licence_document")

    if identity_document is not None:
        driver.identity_document = identity_document
        fields.append("identity_document")

    driver.documents_submitted_at = timezone.now()
    fields.append("documents_submitted_at")

    if driver.is_online:
        driver.is_online = False
        fields.append("is_online")

    if driver.verification_state == domain.VERIFICATION_REJECTED:
        # REJECTED -> PENDING is a legal move; let the state machine make it so
        # the rejection reason is cleared in one place rather than two.
        driver.transition_verification_to(domain.VERIFICATION_PENDING, save=False)
        fields.extend(DriverProfile.VERIFICATION_FIELDS)

    driver.save(update_fields=[*dict.fromkeys(fields), "updated_at"])

    engagement.notify_many(
        list(engagement.admins()),
        kind=domain.NOTIFICATION_VERIFICATION,
        title="Driver documents submitted",
        body=(
            f"{driver.user.full_name} submitted documents for review "
            f"(licence {driver.licence_number})."
        ),
    )
    engagement.notify(
        driver.user,
        kind=domain.NOTIFICATION_VERIFICATION,
        title="Documents received",
        body=(
            "Your documents are with an administrator. You can go online once "
            "they have been approved."
        ),
    )
    return driver


@transaction.atomic
def register_vehicle(
    *,
    driver: DriverProfile,
    registration_number: str,
    make: str,
    model: str,
    colour: str = "",
    seat_capacity: int = 4,
    registration_document=None,
) -> Vehicle:
    """Register or update the driver's active vehicle.

    A vehicle is created PENDING and approved alongside the driver's own
    documents — the RC is one of the three things an admin reviews, so it does
    not get its own separate approval step.

    The driver has exactly one active vehicle: registering a different one
    deactivates the previous, so `Ride.vehicle` (set from
    `vehicles.filter(is_active=True).first()`) stays unambiguous.
    """
    clash = (
        Vehicle.objects.filter(registration_number=registration_number)
        .exclude(driver=driver)
        .exists()
    )
    if clash:
        raise ValidationError(
            {"registration_number": "That registration number belongs to another driver."}
        )

    vehicle, created = Vehicle.objects.get_or_create(
        registration_number=registration_number,
        driver=driver,
        defaults={
            "make": make,
            "model": model,
            "colour": colour,
            "seat_capacity": seat_capacity,
            "verification_state": domain.VERIFICATION_PENDING,
            "is_active": True,
        },
    )

    if not created:
        vehicle.make = make
        vehicle.model = model
        vehicle.colour = colour
        vehicle.seat_capacity = seat_capacity
        vehicle.is_active = True
        fields = ["make", "model", "colour", "seat_capacity", "is_active"]
        if registration_document is not None:
            vehicle.registration_document = registration_document
            fields.append("registration_document")
        if vehicle.verification_state == domain.VERIFICATION_REJECTED:
            vehicle.verification_state = domain.VERIFICATION_PENDING
            fields.append("verification_state")
        vehicle.save(update_fields=[*fields, "updated_at"])
    elif registration_document is not None:
        vehicle.registration_document = registration_document
        vehicle.save(update_fields=["registration_document", "updated_at"])

    Vehicle.objects.filter(driver=driver, is_active=True).exclude(pk=vehicle.pk).update(
        is_active=False, updated_at=timezone.now()
    )
    return vehicle


# ---------------------------------------------------------------- admin side


def _locked_driver(public_id) -> DriverProfile:
    """One driver's profile with its row locked, addressed by public id."""
    try:
        return (
            DriverProfile.objects.select_for_update(of=("self",))
            .select_related("user")
            .get(public_id=public_id)
        )
    except DriverProfile.DoesNotExist as exc:
        raise NotFound("No such driver.") from exc


def _assert_admin(actor: User) -> None:
    if not actor.is_admin_role:
        raise PermissionDenied("Only an administrator can review driver documents.")


@transaction.atomic
def approve(*, public_id, actor: User) -> DriverProfile:
    """PENDING -> VERIFIED. The driver may now go online.

    The driver's active vehicle is verified in the same move: the admin reviewed
    the licence, the ID and the RC together, so approving the driver while
    leaving the RC pending would record a review that did not happen.

    Approving does **not** put the driver online — that stays their choice.
    """
    _assert_admin(actor)
    driver = _locked_driver(public_id)

    if driver.verification_state == domain.VERIFICATION_VERIFIED:
        raise VerificationUnavailable("That driver is already verified.")
    if not driver.has_submitted_documents:
        raise VerificationUnavailable(
            "That driver has not submitted any documents yet, so there is nothing to approve."
        )

    driver.transition_verification_to(domain.VERIFICATION_VERIFIED, actor=actor)

    Vehicle.objects.filter(driver=driver, is_active=True).exclude(
        verification_state=domain.VERIFICATION_VERIFIED
    ).update(verification_state=domain.VERIFICATION_VERIFIED, updated_at=timezone.now())

    engagement.notify(
        driver.user,
        kind=domain.NOTIFICATION_VERIFICATION,
        title="You are verified",
        body="Your documents have been approved. You can now go online and accept rides.",
    )
    return driver


@transaction.atomic
def reject(*, public_id, actor: User, reason: str) -> DriverProfile:
    """PENDING -> REJECTED, with a reason the driver can act on.

    Rejecting takes the driver offline. They can fix the problem and resubmit,
    which the contract allows as REJECTED -> PENDING.
    """
    _assert_admin(actor)
    if not reason.strip():
        raise ValidationError({"reason": "Say why, so the driver knows what to fix."})

    driver = _locked_driver(public_id)

    if driver.verification_state == domain.VERIFICATION_VERIFIED:
        raise VerificationUnavailable(
            "That driver is already verified and cannot be rejected in this phase."
        )
    if driver.verification_state == domain.VERIFICATION_REJECTED:
        raise VerificationUnavailable("That driver has already been rejected.")

    driver.transition_verification_to(
        domain.VERIFICATION_REJECTED, actor=actor, reason=reason.strip()
    )

    engagement.notify(
        driver.user,
        kind=domain.NOTIFICATION_VERIFICATION,
        title="Documents need attention",
        body=f"An administrator could not approve your documents: {reason.strip()}",
    )
    return driver


# ---------------------------------------------------------------- querysets


def drivers(*, verification_state: str | None = None, online: bool | None = None):
    """Driver profiles for the admin panel, newest submission first.

    Ordered so the queue answers the admin's actual question — "who is waiting
    on me?" — with the longest wait at the top.
    """
    rows = DriverProfile.objects.select_related("user", "verified_by").prefetch_related("vehicles")
    if verification_state:
        rows = rows.filter(verification_state=verification_state)
    if online is not None:
        rows = rows.filter(is_online=online)
    return rows.order_by("documents_submitted_at", "created_at")


def pending_queue():
    """Drivers waiting on an admin: PENDING **and** documents actually handed in.

    A driver who registered but submitted nothing is not in anyone's queue — the
    ball is in their court, not the admin's.
    """
    return drivers(verification_state=domain.VERIFICATION_PENDING).filter(
        documents_submitted_at__isnull=False
    )
