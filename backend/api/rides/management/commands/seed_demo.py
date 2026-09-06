"""Create the STCL demonstration dataset.

Idempotent — safe to run repeatedly. Refuses to run unless the project is in
demo mode, so it can never provision weak accounts against a real deployment.

    python manage.py seed_demo                 # accounts + a full demo dataset
    python manage.py seed_demo --accounts-only # accounts, vehicles, geofence only
    python manage.py seed_demo --reset         # wipe demo activity first, then rebuild
    python manage.py seed_demo --reset-rides   # clear the demo student's rides only

**Every row is built through the real service functions** — `rides.services`,
`payments.services`, `safety.services`, `engagement.complaints` — never by
writing a state directly. A seeded ride has therefore passed the same state
machine a real one does, and the dataset cannot contain a state the API would
refuse to produce.

What a full seed leaves behind, so no admin screen is empty:

* 46 students, one with a guardian and an emergency contact
* a VERIFIED + ONLINE driver, a PENDING driver awaiting review, a REJECTED one
* six verified cab drivers running the shared commute fleet
* rides in REQUESTED, IN_PROGRESS (with location pings), COMPLETED and CANCELLED
* PAID and PENDING payments, and one ACTIVE monthly plan
* one **open** SOS alert on the in-progress ride
* complaints in OPEN, IN_REVIEW and RESOLVED
* pickup groups, cab rosters and three months of fee statements
* post-ride ratings on four drivers, and two left deliberately unrated
* the notifications all of the above generate

The commute half lives in `commute.demo`, which holds the fixture; this command
orchestrates it. Neither writes a roster or a statement directly — see that
module for why that matters.

Passwords come from the environment (see backend/api/.env.example) and fall back
to an obvious development value. No credential is hardcoded as a secret.
"""

from __future__ import annotations

import os
from datetime import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import DriverProfile, StudentProfile, User
from commute import demo as commute_demo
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
#: A third driver, rejected with a reason, so the Drivers register shows all
#: three verification states rather than only the two happy ones.
DEMO_REJECTED_DRIVER_PHONE = "+919000000707"
#: Two more students, so the student register is a list rather than one row.
DEMO_STUDENT_2_PHONE = "+919000000808"
DEMO_STUDENT_3_PHONE = "+919000000909"

#: The demo route. Real Jaipur coordinates, matching the mobile app's places list.
CAMPUS = ("MUJ - Main Gate", "26.843100", "75.565100")
VAISHALI = ("Vaishali Nagar", "26.909700", "75.742500")
STATION = ("Jaipur Railway Station", "26.919600", "75.788700")


def _trip(pickup, dropoff) -> dict:
    """A ride's location payload, in the shape `rides.services.create_ride` wants."""
    return {
        "pickup_address": pickup[0],
        "pickup_latitude": pickup[1],
        "pickup_longitude": pickup[2],
        "dropoff_address": dropoff[0],
        "dropoff_latitude": dropoff[1],
        "dropoff_longitude": dropoff[2],
    }


class Command(BaseCommand):
    help = "Seed the STCL demonstration accounts and dataset."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--reset-rides",
            action="store_true",
            help="Delete existing rides belonging to the demo student.",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help=(
                "Return the database to a clean demo state: wipe all activity "
                "(rides, payments, plans, alerts, complaints, notifications) and "
                "remove any account that is not one of the documented demo "
                "accounts, then rebuild. Demo mode only."
            ),
        )
        parser.add_argument(
            "--accounts-only",
            action="store_true",
            help="Seed accounts, vehicles and the geofence, but no activity.",
        )
        parser.add_argument(
            "--fees-month",
            metavar="YYYY-MM",
            default=None,
            help=(
                "The month the fee statements treat as 'this month'. Defaults to "
                "the current month, so the student portal's current-fee screen is "
                "never empty. Pin it to make a run byte-reproducible."
            ),
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        if not settings.STCL_DEMO_MODE:
            raise CommandError(
                "Refusing to seed: STCL_DEMO_MODE is False. This command is for "
                "local development only."
            )

        password = os.environ.get(DEMO_PASSWORD_ENV, DEFAULT_DEMO_PASSWORD)

        if options["reset"]:
            self._wipe_activity()
            self._clear_pending_driver_review()

        student_user, student_profile = self._student(password)
        driver_user, driver_profile = self._driver(password, verified_by=None)
        pending_driver_user, pending_driver_profile = self._pending_driver(password)
        admin_user = self._admin(password)
        guardian_user, guardian_link = self._guardian(password, student_profile)
        self._emergency_contact(student_user)
        extra_students = self._extra_students(password)
        rejected_driver = self._rejected_driver(password, admin_user)

        # Backfill the auditor now that the admin exists.
        if driver_profile.verified_by_id is None:
            driver_profile.verified_by = admin_user
            driver_profile.save(update_fields=["verified_by", "updated_at"])

        vehicle = self._vehicle(driver_profile)
        self._pending_vehicle(pending_driver_profile)
        geofence = self._geofence()

        if options["reset_rides"]:
            deleted, _ = Ride.objects.filter(student=student_profile).delete()
            self.stdout.write(self.style.WARNING(f"Deleted {deleted} demo ride rows."))

        activity: dict[str, object] = {}
        commute: dict[str, object] = {}
        if not options["accounts_only"]:
            activity = self._activity(
                student_user=student_user,
                student=student_profile,
                driver=driver_profile,
                admin_user=admin_user,
                extra_students=extra_students,
            )
            commute = self._commute(
                password=password,
                admin_user=admin_user,
                david=driver_profile,
                fees_month=options["fees_month"],
            )
            # Re-tally: the commute step books its own completed rides, and a
            # summary taken before it would understate them.
            activity = self._activity_summary()

        # Last, and on every path: a driver's standing must agree with the
        # ratings behind it. See `_reconcile_driver_performance`.
        self._reconcile_driver_performance()

        self._report(
            password=password,
            student_user=student_user,
            driver_user=driver_user,
            driver_profile=driver_profile,
            pending_driver_user=pending_driver_user,
            pending_driver_profile=pending_driver_profile,
            rejected_driver=rejected_driver,
            admin_user=admin_user,
            guardian_user=guardian_user,
            guardian_link=guardian_link,
            vehicle=vehicle,
            geofence=geofence,
            extra_students=extra_students,
            activity=activity,
            commute=commute,
            accounts_only=options["accounts_only"],
        )

    # ----------------------------------------------------------------- commute

    def _resolve_fees_month(self, raw: str | None) -> tuple[int, int]:
        """Which month the statements treat as "this month".

        The clock is read **here**, once, and never again — `commute.fees` and
        `commute.calendar` are pure by design and must stay that way. This is
        the same posture `StudentCurrentFeeView` already takes: the edge may
        read a clock so that "current" means something, the engine may not.

        `--fees-month` pins it, which is what lets a test assert that two runs
        produce byte-identical statements.
        """
        if raw is None:
            from django.utils import timezone

            today = timezone.localdate()
            return today.year, today.month
        try:
            year, month = raw.split("-")
            year, month = int(year), int(month)
        except ValueError as error:
            raise CommandError(f"--fees-month must look like 2026-09, not {raw!r}.") from error
        if not 1 <= month <= 12:
            raise CommandError(f"--fees-month has no month {month}.")
        return year, month

    def _commute(self, *, password, admin_user, david, fees_month) -> dict[str, object]:
        """The commute roster, the rosters' ratings, and three months of fees.

        Every step delegates: `assignment.recompute` decides the rosters,
        `ratings.submit_rating` writes the ratings and their aggregates, and
        `billing.recompute_month` computes and stores the statements. This
        method only decides *when* they run and reports what they produced.
        """
        from commute.models import CabAssignment, MonthlyFeeStatement, StudentAssignment

        year, month = self._resolve_fees_month(fees_month)

        commute_demo.seed_students(password=password, upsert_user=self._upsert_user)
        cab_drivers = commute_demo.seed_fleet(
            password=password, upsert_user=self._upsert_user, admin_user=admin_user
        )
        commute_demo.seed_calendar(year=year, month=month)

        roster = commute_demo.build_roster(actor=admin_user)
        ratings_written = commute_demo.seed_ratings(cab_drivers=cab_drivers, david=david)
        commute_demo.seed_fees(year=year, month=month)

        reduced = MonthlyFeeStatement.objects.exclude(reduction_reason="").count()
        return {
            "students_considered": roster.students_considered,
            "students_assigned": roster.students_assigned,
            "clusters": roster.clusters_created,
            "cabs": CabAssignment.objects.filter(is_active=True).count(),
            "seats": StudentAssignment.objects.filter(is_active=True).count(),
            "unassigned": roster.unassigned,
            "widest_km": max(
                (row["diameter_km"] for row in roster.assignment_summary), default="0.00"
            ),
            "ratings": ratings_written,
            "statements": MonthlyFeeStatement.objects.count(),
            "statements_reduced": reduced,
            "fees_month": f"{year:04d}-{month:02d}",
        }

    def _reconcile_driver_performance(self) -> int:
        """Make every driver's standing agree with the ratings behind it.

        `_wipe_activity` deletes rides, which cascades their ratings away, but a
        driver's `average_rating`, `ratings_count`, category averages and
        `performance_points` are columns on the profile and survived that. A
        reset therefore used to leave a driver claiming a rating that no longer
        existed — `ratings_count: 1` beside a score distribution of all zeros, on
        the one screen the driver demonstration opens.

        The fix is to ask the production service, not to write the columns here.
        `recompute_driver_performance` rebuilds each figure from the `Rating`
        rows that actually exist, and with none it produces exactly the unrated
        representation the API contract requires: `average_rating` null, every
        category null, `ratings_count` and `performance_points` zero. Unrated is
        not badly rated, and this is the one place that could quietly make it
        look like it was.

        It runs on **every** path, not just `--reset`, and it runs **last** —
        after rides and ratings are seeded — so `completed_rides_count` is right
        too. Recomputing from scratch is idempotent by design, so a plain
        re-run costs a handful of queries and changes nothing.
        """
        from engagement import ratings

        drivers = list(DriverProfile.objects.select_related("user"))
        for driver in drivers:
            ratings.recompute_driver_performance(driver)
        return len(drivers)

    # ------------------------------------------------------------------- reset

    #: The accounts a documented demo needs. `--reset` removes every other user,
    #: because the verification scripts register throwaway drivers on each run and
    #: six mystery names in the review queue make the demo harder to read.
    #:
    #: The commute roster is part of that list, not an exception to it: an
    #: account missing from here is deleted by the next `--reset`, so the forty
    #: students and six cab drivers `commute.demo` introduces would be wiped the
    #: moment they were seeded.
    DEMO_PHONES = (
        DEMO_STUDENT_PHONE,
        DEMO_STUDENT_2_PHONE,
        DEMO_STUDENT_3_PHONE,
        DEMO_DRIVER_PHONE,
        DEMO_PENDING_DRIVER_PHONE,
        DEMO_REJECTED_DRIVER_PHONE,
        DEMO_ADMIN_PHONE,
        DEMO_GUARDIAN_PHONE,
        *commute_demo.demo_phones(),
    )

    def _clear_pending_driver_review(self) -> None:
        """Return the pending driver to "documents submitted, never reviewed".

        `--reset` promises a clean demo state, but the Admin -> Driver
        Verification walkthrough consumes one: approving Rahul Verma is a
        one-way move, because VERIFIED is terminal in the shared contract. So
        once that step had been rehearsed the dataset held no driver awaiting
        review, the demo step could not be repeated, and `verify_phase6` failed
        on "a driver awaits verification".

        This is fixture teardown — the same kind of operation as deleting the
        activity rows in `_wipe_activity` — and it runs **only** on the explicit
        `--reset` path. The verification rules are untouched: clearing
        `documents_submitted_at` is what lets `_pending_driver` re-submit
        through `verification.submit_documents`, and that service is what puts
        the driver back in PENDING and takes them offline. An ordinary
        `seed_demo` re-run still never undoes a real approval.

        The other two drivers already survive a reset: `_driver` restores David
        to VERIFIED + ONLINE, and `_rejected_driver` re-rejects Imran from
        PENDING. Only the approval of the pending driver was irreversible.
        """
        from django.utils import timezone

        DriverProfile.objects.filter(user__phone=DEMO_PENDING_DRIVER_PHONE).update(
            verification_state=domain.VERIFICATION_PENDING,
            documents_submitted_at=None,
            verified_at=None,
            verified_by=None,
            rejection_reason="",
            is_online=False,
            updated_at=timezone.now(),
        )

    def _wipe_activity(self) -> None:
        """Return the database to a clean demo state.

        Deletes every activity row, then every account that is not one of
        `DEMO_PHONES`. Ordered so no protected foreign key blocks a delete: alerts
        and payments reference rides, and `Ride.student` is PROTECTed — so rides
        must go before the students who booked them.

        The commute rows follow the same rule and are deleted for the same
        reason. `FeePayment.statement` and `MonthlyFeeStatement.student` are
        PROTECTed because they are financial records, and
        `CabAssignment.vehicle`/`.driver` are PROTECTed so a roster cannot
        vanish with the account behind it — which means all of them must go
        before the accounts do. Deleting a user otherwise cascades
        User -> DriverProfile -> Vehicle straight into a ProtectedError.

        What this deliberately does **not** clear is a driver's standing. The
        rating rows go with the rides that carry them, but `average_rating`,
        `ratings_count`, the category averages and `performance_points` are
        columns on the profile, and deleting a row cannot reach them. They are
        reconciled at the end of the run instead, by the production service —
        see `_reconcile_driver_performance`.

        Only reachable in demo mode: `handle` refuses to run otherwise.
        """
        from commute.models import (
            CabAssignment,
            ClusteringRun,
            CollegeHoliday,
            FeePayment,
            MonthlyFeeStatement,
            PickupCluster,
            StudentAbsence,
            StudentAssignment,
        )
        from engagement.models import Complaint, Notification
        from payments.models import Payment, Subscription
        from rides.models import RideLocationPing
        from safety.models import SOSEvent

        counts = {
            "notifications": Notification.objects.all().delete()[0],
            "complaints": Complaint.objects.all().delete()[0],
            "sos alerts": SOSEvent.objects.all().delete()[0],
            "payments": Payment.objects.all().delete()[0],
            "plans": Subscription.objects.all().delete()[0],
            "location pings": RideLocationPing.objects.all().delete()[0],
            "rides": Ride.objects.all().delete()[0],
            # Commute: payments before statements, rosters before the vehicles
            # and drivers they PROTECT.
            "fee payments": FeePayment.objects.all().delete()[0],
            "fee statements": MonthlyFeeStatement.objects.all().delete()[0],
            "student assignments": StudentAssignment.objects.all().delete()[0],
            "cab assignments": CabAssignment.objects.all().delete()[0],
            "pickup clusters": PickupCluster.objects.all().delete()[0],
            "absences": StudentAbsence.objects.all().delete()[0],
            "college holidays": CollegeHoliday.objects.all().delete()[0],
            "clustering runs": ClusteringRun.objects.all().delete()[0],
        }
        # Accounts last: rides referenced their students, and those are gone now.
        strays = User.objects.exclude(phone__in=self.DEMO_PHONES)
        stray_names = list(strays.values_list("full_name", flat=True)[:6])
        counts["non-demo accounts"] = strays.delete()[0]

        summary = ", ".join(f"{value} {key}" for key, value in counts.items() if value)
        self.stdout.write(
            self.style.WARNING(f"Reset: deleted {summary or 'nothing — already clean'}.")
        )
        if stray_names:
            self.stdout.write(
                f"        removed accounts: {', '.join(stray_names)}"
                + (" …" if counts["non-demo accounts"] > len(stray_names) else "")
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

    #: The complaint the seeder resolves, so the Resolved tab has a row without
    #: emptying the Open tab. Matched by subject, so `--reset` is repeatable.
    RESOLVED_COMPLAINT_SUBJECT = "Charged twice for one ride"

    def _complaints(self, student_user: User, student: StudentProfile) -> int:
        """Three complaints, one per tab the admin panel shows.

        OPEN, IN_REVIEW, and one that `_worked_complaint` resolves — so every tab
        has a row and the *Open* tab, which the screen opens on, is never empty.
        Attached to a real ride where the student has one; a complaint does not
        need a ride, so this never invents one.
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
            (
                self.RESOLVED_COMPLAINT_SUBJECT,
                "My statement shows two charges for the same trip on Tuesday.",
                "OPEN",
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

    def _extra_students(self, password: str) -> list[StudentProfile]:
        """Two more students, so the admin register is a list rather than one row."""
        seeds = [
            (DEMO_STUDENT_2_PHONE, "Priya Nair", "MUJ2427010808", "Malviya Nagar, Jaipur"),
            (DEMO_STUDENT_3_PHONE, "Arjun Mehta", "MUJ2427010909", "Mansarovar, Jaipur"),
        ]
        profiles = []
        for phone, name, university_id, home in seeds:
            user, _ = self._upsert_user(
                phone, full_name=name, role=domain.ROLE_STUDENT, password=password
            )
            profile, _ = StudentProfile.objects.get_or_create(
                user=user,
                defaults={
                    "university_id": university_id,
                    "college_name": "Manipal University Jaipur",
                    "home_address": home,
                    "verification_state": domain.VERIFICATION_VERIFIED,
                },
            )
            profiles.append(profile)
        return profiles

    def _rejected_driver(self, password: str, admin_user: User) -> DriverProfile:
        """A driver rejected with a reason, so all three states are on screen.

        Goes through `verification.submit_documents` then `verification.reject`,
        so the row is one the API could actually have produced.
        """
        from accounts import verification

        user, _ = self._upsert_user(
            DEMO_REJECTED_DRIVER_PHONE,
            full_name="Imran Sheikh",
            role=domain.ROLE_DRIVER,
            password=password,
        )
        profile, created = DriverProfile.objects.get_or_create(
            user=user, defaults={"licence_number": "RJ14-2026-0707"}
        )
        if created or not profile.has_submitted_documents:
            verification.submit_documents(
                driver=profile,
                licence_number="RJ14-2026-0707",
                identity_number="AADHAAR-XXXX-0707",
            )
            profile.refresh_from_db()
        if profile.verification_state == domain.VERIFICATION_PENDING:
            verification.reject(
                public_id=profile.public_id,
                actor=admin_user,
                reason="The licence photograph is unreadable — please upload a clearer scan.",
            )
            profile.refresh_from_db()
        return profile

    # ---------------------------------------------------------------- activity

    def _activity(
        self,
        *,
        student_user: User,
        student: StudentProfile,
        driver: DriverProfile,
        admin_user: User,
        extra_students: list[StudentProfile],
    ) -> dict[str, object]:
        """Rides, payments, a plan, an open alert and complaints.

        Skipped entirely when rides already exist, so re-running the command does
        not pile up a second demo dataset. Use `--reset` to rebuild.
        """
        if Ride.objects.exists():
            self.stdout.write("Activity already present — left as is. Use --reset to rebuild it.")
            return self._activity_summary()

        self._rides(student=student, driver=driver, extra_students=extra_students)
        self._payments(student=student)
        self._subscription(student=student)
        self._open_sos(student_user=student_user, student=student)
        self._complaints(student_user, student)
        self._worked_complaint(admin_user)
        return self._activity_summary()

    def _rides(
        self,
        *,
        student: StudentProfile,
        driver: DriverProfile,
        extra_students: list[StudentProfile],
    ) -> None:
        """One ride in each state a demo needs to show.

        Every transition goes through `rides.services`, so the lifecycle is the
        real one — a seeded IN_PROGRESS ride genuinely passed through ACCEPTED
        and DRIVER_ARRIVING first.
        """
        from rides import fares, services

        def book(owner: StudentProfile, pickup, dropoff) -> Ride:
            trip = _trip(pickup, dropoff)
            _, fare = fares.quote_for_trip(
                trip["pickup_latitude"],
                trip["pickup_longitude"],
                trip["dropoff_latitude"],
                trip["dropoff_longitude"],
            )
            return services.create_ride(
                student=owner, ride_type=domain.RIDE_TYPE_NOW, fare_amount=fare, **trip
            )

        # 1. Three completed rides — history, and something for payments to settle.
        for _ in range(3):
            ride = book(student, CAMPUS, VAISHALI)
            services.accept_ride(ride_id=ride.pk, driver=driver)
            services.mark_arriving(ride_id=ride.pk, driver=driver)
            services.mark_arrived(ride_id=ride.pk, driver=driver)
            services.start_trip(ride_id=ride.pk, driver=driver)
            services.complete_trip(ride_id=ride.pk, driver=driver)

        # 2. One cancelled ride, cancelled by the student.
        cancelled = book(student, CAMPUS, STATION)
        services.cancel_ride(ride_id=cancelled.pk, actor=student.user, reason="Changed my plans.")

        # 3. One ride under way, with a location trail — this is what the admin
        #    Rides screen and the student's tracking map show during the demo.
        active = book(student, CAMPUS, VAISHALI)
        services.accept_ride(ride_id=active.pk, driver=driver)
        services.mark_arriving(ride_id=active.pk, driver=driver)
        services.mark_arrived(ride_id=active.pk, driver=driver)
        services.start_trip(ride_id=active.pk, driver=driver)
        for _ in range(4):
            services.simulate_next_location(ride_id=active.pk, driver=driver)

        # 4. One open request from another student, so the driver's queue is not
        #    empty and the admin's Requested tab has a row.
        if extra_students:
            book(extra_students[0], VAISHALI, CAMPUS)

    def _payments(self, *, student: StudentProfile) -> None:
        """Two settled payments and one still awaiting the gateway.

        Settled through the ordinary `verify_payment` path with a sandbox
        signature — not by writing PAID — so the demo ledger contains rows a real
        checkout would have produced.
        """
        from payments import services as payments

        completed = list(
            Ride.objects.filter(student=student, state=domain.RIDE_COMPLETED).order_by("pk")
        )
        for index, ride in enumerate(completed[:3]):
            payment = payments.start_ride_payment(student=student, ride=ride)
            if index == 2:
                # Leave the last one PENDING: the dashboard should be able to show
                # that money awaiting settlement is not counted as revenue.
                continue
            gateway_id = payments.new_gateway_payment_id()
            signature = payments.demo_signature(payment, gateway_id)
            if signature is None:
                # A real gateway is configured; there is no signature to forge and
                # nothing here may fake one.
                self.stdout.write(
                    self.style.WARNING(
                        "  A real payment gateway is configured — leaving demo "
                        "payments PENDING rather than fabricating a signature."
                    )
                )
                return
            payments.verify_payment(
                student=student,
                payment_id=payment.pk,
                gateway_payment_id=gateway_id,
                signature=signature,
                method=domain.PAYMENT_METHOD_UPI,
            )

    def _subscription(self, *, student: StudentProfile) -> None:
        """One ACTIVE monthly plan, activated the only way the server allows."""
        from payments import services as payments
        from payments.models import Subscription

        if Subscription.objects.filter(student=student).exists():
            return

        plan, payment = payments.create_subscription(
            student=student,
            pickup_address=CAMPUS[0],
            pickup_latitude=CAMPUS[1],
            pickup_longitude=CAMPUS[2],
            dropoff_address=VAISHALI[0],
            dropoff_latitude=VAISHALI[1],
            dropoff_longitude=VAISHALI[2],
            weekdays=["MON", "TUE", "WED", "THU", "FRI"],
            pickup_time=time(8, 30),
        )
        gateway_id = payments.new_gateway_payment_id()
        signature = payments.demo_signature(payment, gateway_id)
        if signature is None:
            self.stdout.write(
                self.style.WARNING(
                    "  A real gateway is configured — the monthly plan stays PENDING."
                )
            )
            return
        # Activation happens inside verify_payment, server-side. The plan is never
        # flipped to ACTIVE here.
        payments.verify_payment(
            student=student,
            payment_id=payment.pk,
            gateway_payment_id=gateway_id,
            signature=signature,
        )

    def _open_sos(self, *, student_user: User, student: StudentProfile) -> None:
        """One alert still needing attention, attached to the in-progress ride.

        Left TRIGGERED on purpose: the admin panel's SOS screen and the
        dashboard's "Active SOS" tile should both have something real to show
        before anyone presses the button live.
        """
        from safety import services as safety

        if safety.open_events().exists():
            return

        active = (
            Ride.objects.filter(student=student, state=domain.RIDE_IN_PROGRESS)
            .order_by("-created_at")
            .first()
        )
        safety.raise_sos(
            raised_by=student_user,
            latitude="26.870000",
            longitude="75.650000",
            ride=active,
            note="Seeded demo alert — nobody is actually in danger.",
        )

    def _worked_complaint(self, admin_user: User) -> None:
        """Resolve one complaint, so the Resolved tab is not empty either."""
        from engagement import complaints as complaint_service
        from engagement.models import Complaint

        resolved = Complaint.objects.filter(state__in=domain.TERMINAL_COMPLAINT_STATES).exists()
        if resolved:
            return

        # A named complaint, not "the first OPEN one" — resolving whichever came
        # first would empty the Open tab the Complaints screen opens on.
        target = Complaint.objects.filter(
            subject=self.RESOLVED_COMPLAINT_SUBJECT, state=domain.COMPLAINT_OPEN
        ).first()
        if target is None:
            return
        complaint_service.set_state(
            public_id=target.public_id,
            actor=admin_user,
            target=domain.COMPLAINT_RESOLVED,
            response=(
                "We checked the ledger: only one payment settled and the second "
                "entry was a pending authorisation that has since cleared. No "
                "double charge was made."
            ),
        )

    def _activity_summary(self) -> dict[str, object]:
        """Counts for the report, read back out of the database."""
        from django.db.models import Count, Sum

        from engagement.models import Complaint, Notification
        from payments.models import Payment, Subscription
        from safety.models import SOSEvent

        by_state = {
            row["state"]: row["total"]
            for row in Ride.objects.values("state").annotate(total=Count("pk"))
        }
        paid = Payment.objects.filter(state=domain.PAYMENT_PAID)
        return {
            "rides": by_state,
            "payments_paid": paid.count(),
            "revenue": paid.aggregate(total=Sum("amount"))["total"] or 0,
            "payments_pending": Payment.objects.filter(state=domain.PAYMENT_PENDING).count(),
            "active_plans": Subscription.objects.filter(state=domain.SUBSCRIPTION_ACTIVE).count(),
            "open_sos": SOSEvent.objects.filter(state__in=domain.OPEN_SOS_STATES).count(),
            "complaints": Complaint.objects.count(),
            "notifications": Notification.objects.count(),
        }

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
        """David Kumar's own car — a single-ride vehicle, **not** a commute cab.

        `is_cab` and `seat_capacity` are converged rather than left to
        `defaults`, which only apply on creation. A four-seat Dzire that had
        been flagged into the shared fleet by an experiment would otherwise stay
        there through every reset, quietly adding a seventh cab to a six-cab
        roster and seating the student the demonstration means to leave
        unassigned.
        """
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
        if vehicle.is_cab or vehicle.seat_capacity != 4:
            vehicle.is_cab = False
            vehicle.seat_capacity = 4
            vehicle.save(update_fields=["is_cab", "seat_capacity", "updated_at"])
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

        out.write("  ACCOUNTS")
        out.write("  Student   " + ctx["student_user"].phone + "  Sarah Sharma")
        for profile in ctx["extra_students"]:
            out.write(f"  Student   {profile.user.phone}  {profile.user.full_name}")
        out.write(
            "  Driver    "
            + ctx["driver_user"].phone
            + f"  David Kumar — {ctx['driver_profile'].verification_state}, "
            + ("ONLINE" if ctx["driver_profile"].is_online else "OFFLINE")
        )
        pending_profile = ctx["pending_driver_profile"]
        out.write(
            "  Driver    "
            + ctx["pending_driver_user"].phone
            + f"  Rahul Verma — {pending_profile.verification_state}"
            # Only PENDING is actually awaiting review. Printing the caption
            # unconditionally once produced "VERIFIED, awaiting admin review".
            + (
                ", awaiting admin review"
                if pending_profile.verification_state == domain.VERIFICATION_PENDING
                else ""
            )
        )
        out.write(
            "  Driver    "
            + ctx["rejected_driver"].user.phone
            + f"  Imran Sheikh — {ctx['rejected_driver'].verification_state}"
        )
        out.write("  Admin     " + ctx["admin_user"].phone + "  Asha Menon  (web panel)")
        out.write(
            "  Guardian  "
            + ctx["guardian_user"].phone
            + f"  Meera Sharma — {ctx['guardian_link'].relationship}, authorised"
        )
        commute = ctx["commute"]
        if commute:
            # The forty-odd commute students are counted, not listed: a wall of
            # names would bury the six accounts a presenter actually signs in as.
            out.write(
                f"  + {commute['students_considered'] - 3} more students and "
                f"{len(commute_demo.CAB_DRIVERS)} cab drivers "
                "(see docs/MENTOR_DEMO.md)"
            )

        out.write(f"\n  Password for every account: {ctx['password']}")
        out.write(f"  Vehicle:  {ctx['vehicle'].registration_number}")
        out.write(f"  Geofence: {ctx['geofence'].name}")

        activity = ctx["activity"]
        if ctx["accounts_only"]:
            out.write(
                style.WARNING(
                    "\n  --accounts-only: no rides, payments, alerts or complaints seeded."
                )
            )
        elif activity:
            rides = activity["rides"]
            out.write("\n  DEMO DATASET")
            out.write(
                "  Rides:         "
                + ", ".join(f"{count} {state}" for state, count in sorted(rides.items()))
            )
            out.write(
                f"  Payments:      {activity['payments_paid']} PAID "
                f"(INR {activity['revenue']}), {activity['payments_pending']} PENDING"
            )
            out.write(f"  Monthly plans: {activity['active_plans']} ACTIVE")
            out.write(f"  Open SOS:      {activity['open_sos']}")
            out.write(f"  Complaints:    {activity['complaints']}")
            out.write(f"  Notifications: {activity['notifications']}")

        if commute:
            reasons = sorted({row["reason"] for row in commute["unassigned"]})
            out.write("\n  COMMUTE")
            # `clusters` counts the groups that were *given a cab*. A group with
            # nobody to drive it is not stored, so it is reported on the
            # unassigned line rather than counted here as if it were running.
            out.write(
                f"  Roster:        {commute['clusters']} pickup groups on the road, "
                f"{commute['cabs']} cabs, {commute['seats']} seats filled"
            )
            out.write(
                f"  Widest group:  {commute['widest_km']} km across "
                f"(limit {settings.STCL_CLUSTER_MAX_PAIRWISE_KM} km)"
            )
            out.write(
                f"  Unassigned:    {len(commute['unassigned'])} "
                f"({', '.join(reasons) or 'none'})"
            )
            out.write(f"  Ratings:       {commute['ratings']} on completed rides")
            out.write(
                f"  Fee statements:{commute['statements']:>4}, "
                f"{commute['statements_reduced']} reduced "
                f"(current month {commute['fees_month']})"
            )

        out.write("\n  NEXT")
        out.write("  make backend    # http://127.0.0.1:8000")
        out.write(
            "  make admin      # http://localhost:5175 — sign in as " + ctx["admin_user"].phone
        )
        out.write("  See docs/MENTOR_DEMO.md for the demonstration script.")
        out.write(
            style.WARNING(
                "\n  Development credentials only — never use these outside a local demo."
            )
        )
        out.write(
            style.WARNING(
                "  Payments are SANDBOX. No real money moves, and nothing is pushed to a device.\n"
            )
        )
