"""Create development/demo accounts for the STCL prototype.

Idempotent — safe to run repeatedly. Refuses to run unless the project is in
demo mode, so it can never provision weak accounts against a real deployment.

    python manage.py seed_demo
    python manage.py seed_demo --reset-rides   # also clear existing demo rides

Passwords come from the environment (see backend/api/.env.example) and fall back
to an obvious development value. No credential is hardcoded as a secret.
"""

from __future__ import annotations

import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import DriverProfile, StudentProfile, User
from core import domain
from fleet.models import Vehicle
from rides.models import Geofence, Ride

DEMO_PASSWORD_ENV = "STCL_DEMO_PASSWORD"
DEFAULT_DEMO_PASSWORD = "demo-pass-1234"  # noqa: S105 - development-only default

DEMO_STUDENT_PHONE = "+919000000101"
DEMO_DRIVER_PHONE = "+919000000202"
DEMO_ADMIN_PHONE = "+919000000303"
DEMO_GUARDIAN_PHONE = "+919000000404"
#: A second driver, left PENDING with documents submitted, so the admin panel's
#: verification queue has something real to approve during a demo.
DEMO_PENDING_DRIVER_PHONE = "+919000000606"


class Command(BaseCommand):
    help = "Seed demo student, verified online driver and admin accounts."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--reset-rides",
            action="store_true",
            help="Delete existing rides belonging to the demo student.",
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        if not settings.STCL_DEMO_MODE:
            raise CommandError(
                "Refusing to seed: STCL_DEMO_MODE is False. This command is for "
                "local development only."
            )

        password = os.environ.get(DEMO_PASSWORD_ENV, DEFAULT_DEMO_PASSWORD)

        student_user, student_profile = self._student(password)
        driver_user, driver_profile = self._driver(password, verified_by=None)
        pending_driver_user, pending_driver_profile = self._pending_driver(password)
        admin_user = self._admin(password)
        guardian_user, guardian_link = self._guardian(password, student_profile)
        self._emergency_contact(student_user)

        # Backfill the auditor now that the admin exists.
        if driver_profile.verified_by_id is None:
            driver_profile.verified_by = admin_user
            driver_profile.save(update_fields=["verified_by", "updated_at"])

        vehicle = self._vehicle(driver_profile)
        self._pending_vehicle(pending_driver_profile)
        geofence = self._geofence()
        complaints = self._complaints(student_user, student_profile)

        if options["reset_rides"]:
            deleted, _ = Ride.objects.filter(student=student_profile).delete()
            self.stdout.write(self.style.WARNING(f"Deleted {deleted} demo ride rows."))

        self._report(
            password=password,
            student_user=student_user,
            driver_user=driver_user,
            driver_profile=driver_profile,
            pending_driver_user=pending_driver_user,
            pending_driver_profile=pending_driver_profile,
            admin_user=admin_user,
            guardian_user=guardian_user,
            guardian_link=guardian_link,
            vehicle=vehicle,
            geofence=geofence,
            complaints=complaints,
        )

    # ---------------------------------------------------------------- helpers

    def _upsert_user(self, phone: str, *, full_name: str, role: str, password: str):
        user, created = User.objects.get_or_create(
            phone=phone,
            defaults={
                "full_name": full_name,
                "role": role,
                "is_phone_verified": True,
            },
        )
        if not created:
            user.full_name = full_name
            user.role = role
            user.is_phone_verified = True
        # Always reset the demo password so the documented credentials work.
        user.set_password(password)
        user.save()
        return user, created

    def _student(self, password: str):
        user, _ = self._upsert_user(
            DEMO_STUDENT_PHONE,
            full_name="Sarah Sharma",
            role=domain.ROLE_STUDENT,
            password=password,
        )
        profile, _ = StudentProfile.objects.get_or_create(
            user=user,
            defaults={
                "university_id": "MUJ2427010101",
                "college_name": "Manipal University Jaipur",
                "home_address": "Vaishali Nagar, Jaipur",
            },
        )
        if profile.verification_state != "VERIFIED":
            profile.verification_state = "VERIFIED"
            profile.save(update_fields=["verification_state", "updated_at"])
        return user, profile

    def _driver(self, password: str, *, verified_by):
        from django.utils import timezone

        user, _ = self._upsert_user(
            DEMO_DRIVER_PHONE,
            full_name="David Kumar",
            role=domain.ROLE_DRIVER,
            password=password,
        )
        profile, _ = DriverProfile.objects.get_or_create(
            user=user,
            defaults={"licence_number": "RJ14-2026-0101"},
        )
        # A demo driver must be verified AND online to accept rides.
        changed = []
        if profile.verification_state != "VERIFIED":
            profile.verification_state = "VERIFIED"
            profile.verified_at = timezone.now()
            changed += ["verification_state", "verified_at"]
        if not profile.is_online:
            profile.is_online = True
            changed.append("is_online")
        if changed:
            profile.save(update_fields=[*changed, "updated_at"])
        return user, profile

    def _pending_driver(self, password: str):
        """A driver waiting on the admin: PENDING, with documents handed in.

        This is what makes the driver-verification demo work without having to
        register a driver by hand first — the queue is never empty on a fresh
        database.
        """
        from accounts import verification

        user, _ = self._upsert_user(
            DEMO_PENDING_DRIVER_PHONE,
            full_name="Rahul Verma",
            role=domain.ROLE_DRIVER,
            password=password,
        )
        profile, created = DriverProfile.objects.get_or_create(
            user=user,
            defaults={"licence_number": "RJ14-2026-0606"},
        )
        # Only (re)submit while the driver is still reviewable, so re-running the
        # seeder never undoes an approval a demo just performed.
        if profile.verification_state != "VERIFIED" and (
            created or not profile.has_submitted_documents
        ):
            verification.submit_documents(
                driver=profile,
                licence_number="RJ14-2026-0606",
                identity_number="AADHAAR-XXXX-0606",
            )
            profile.refresh_from_db()
        return user, profile

    def _pending_vehicle(self, driver: DriverProfile) -> Vehicle:
        """The pending driver's RC — the third document the admin reviews."""
        vehicle, _ = Vehicle.objects.get_or_create(
            registration_number="RJ14-CB-0606",
            defaults={
                "driver": driver,
                "make": "Tata",
                "model": "Tigor",
                "colour": "Blue",
                "seat_capacity": 4,
                "verification_state": "PENDING",
                "is_active": True,
            },
        )
        return vehicle

    def _complaints(self, student_user: User, student: StudentProfile) -> int:
        """Two complaints so the admin queue is not empty on a fresh database.

        One OPEN and one already IN_REVIEW, so the demo can show both a complaint
        arriving and one being worked. Attached to a real ride when the student
        has one; a complaint does not need a ride, so this never invents one.
        """
        from engagement.models import Complaint

        recent_ride = Ride.objects.filter(student=student).order_by("-created_at").first()

        seeds = [
            (
                "Driver took a longer route",
                "The trip went via Ajmer Road and took about ten minutes longer than usual.",
                "OPEN",
                recent_ride,
            ),
            (
                "App showed the wrong pickup point",
                "The map put my pickup one street over from where I was standing.",
                "IN_REVIEW",
                None,
            ),
        ]

        created = 0
        for subject, description, state, ride in seeds:
            _, made = Complaint.objects.get_or_create(
                raised_by=student_user,
                subject=subject,
                defaults={
                    "description": description,
                    "state": state,
                    "ride": ride,
                },
            )
            created += int(made)
        return Complaint.objects.filter(raised_by=student_user).count()

    def _admin(self, password: str):
        user, _ = self._upsert_user(
            DEMO_ADMIN_PHONE,
            full_name="Asha Menon",
            role=domain.ROLE_ADMIN,
            password=password,
        )
        if not (user.is_staff and user.is_superuser):
            user.is_staff = True
            user.is_superuser = True
            user.save(update_fields=["is_staff", "is_superuser", "updated_at"])
        return user

    def _guardian(self, password: str, student: StudentProfile):
        """A guardian already authorised to follow the demo student."""
        from django.utils import timezone

        from accounts.models import Guardian

        user, _ = self._upsert_user(
            DEMO_GUARDIAN_PHONE,
            full_name="Meera Sharma",
            role=domain.ROLE_GUARDIAN,
            password=password,
        )
        link, _ = Guardian.objects.get_or_create(
            user=user,
            student=student,
            defaults={
                "relationship": "Mother",
                "can_view_live_location": True,
                "receives_ride_notifications": True,
                "receives_sos_alerts": True,
                "authorised_at": timezone.now(),
            },
        )
        if link.authorised_at is None:
            link.authorised_at = timezone.now()
            link.save(update_fields=["authorised_at", "updated_at"])
        return user, link

    def _emergency_contact(self, student_user: User) -> None:
        """One SOS contact for the demo student, so the fan-out has a target."""
        from safety.models import EmergencyContact

        EmergencyContact.objects.get_or_create(
            user=student_user,
            phone="+919000000505",
            defaults={
                "name": "Meera Sharma",
                "relationship": "Mother",
                "priority": 1,
            },
        )

    def _vehicle(self, driver: DriverProfile) -> Vehicle:
        vehicle, _ = Vehicle.objects.get_or_create(
            registration_number="RJ14-CA-2026",
            defaults={
                "driver": driver,
                "make": "Maruti Suzuki",
                "model": "Dzire",
                "colour": "White",
                "seat_capacity": 4,
                "verification_state": "VERIFIED",
                "is_active": True,
            },
        )
        return vehicle

    def _geofence(self) -> Geofence:
        geofence, _ = Geofence.objects.get_or_create(
            name="Manipal University Jaipur campus",
            defaults={
                "centre_latitude": "26.843100",
                "centre_longitude": "75.565100",
                "radius_metres": 15000,
                "is_active": True,
            },
        )
        return geofence

    def _report(self, **ctx) -> None:
        out, style = self.stdout, self.style
        out.write(style.SUCCESS("\nDemo data ready.\n"))
        out.write("  Student  " + ctx["student_user"].phone + "  (Sarah Sharma)")
        out.write(
            "  Driver   "
            + ctx["driver_user"].phone
            + f"  (David Kumar — {ctx['driver_profile'].verification_state}, "
            + ("ONLINE" if ctx["driver_profile"].is_online else "OFFLINE")
            + ")"
        )
        out.write(
            "  Driver   "
            + ctx["pending_driver_user"].phone
            + f"  (Rahul Verma — {ctx['pending_driver_profile'].verification_state}, "
            + "awaiting admin verification)"
        )
        out.write("  Admin    " + ctx["admin_user"].phone + "  (Asha Menon)")
        out.write(
            "  Guardian "
            + ctx["guardian_user"].phone
            + f"  (Meera Sharma — {ctx['guardian_link'].relationship}, authorised)"
        )
        out.write(f"\n  Password for all accounts: {ctx['password']}")
        out.write(f"  Vehicle:    {ctx['vehicle'].registration_number}")
        out.write(f"  Geofence:   {ctx['geofence'].name}")
        out.write(f"  Complaints: {ctx['complaints']} in the admin queue")
        out.write(
            "\n  Admin panel: http://localhost:5173 — sign in with " + ctx["admin_user"].phone
        )
        out.write(
            style.WARNING(
                "\n  Development credentials only — never use these outside a local demo.\n"
            )
        )
