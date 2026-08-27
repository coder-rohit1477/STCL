"""Drive a ride through its whole lifecycle with a simulated location feed.

Every step goes through the same service functions the API uses, so the state
machine, the ownership checks and the location table behave exactly as they do
for a real driver. Nothing is written directly to `state`.

    # Walk the newest open ride from ACCEPTED to COMPLETED
    python manage.py simulate_ride --latest

    # A specific ride, pausing 2s between location pings so a demo can be watched
    python manage.py simulate_ride --ride <public-id> --delay 2

    # Advance only one leg and stop, to inspect state mid-flight
    python manage.py simulate_ride --latest --until IN_PROGRESS

Requires STCL_DEMO_MODE, since it exists purely to stand in for a physical
device.
"""

from __future__ import annotations

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import domain
from rides import services, tracking
from rides.models import Ride

#: Order the command walks through. `arrived` is a milestone, not a state, so it
#: appears here without advancing the machine.
STEPS = ("arriving", "arrived", "start", "complete")

#: States reachable by those steps, offered to `--until`.
REACHABLE_STATES = (
    domain.RIDE_DRIVER_ARRIVING,
    domain.RIDE_IN_PROGRESS,
    domain.RIDE_COMPLETED,
)


class Command(BaseCommand):
    help = "Advance a ride through its lifecycle with simulated driver locations."

    def add_arguments(self, parser) -> None:
        target = parser.add_mutually_exclusive_group(required=True)
        target.add_argument("--ride", help="Ride public_id (UUID).")
        target.add_argument(
            "--latest",
            action="store_true",
            help="Use the most recently created non-terminal ride.",
        )
        parser.add_argument(
            "--delay",
            type=float,
            default=0.0,
            help="Seconds to pause between location pings (default 0).",
        )
        parser.add_argument(
            "--until",
            choices=REACHABLE_STATES,
            help="Stop once the ride reaches this state.",
        )
        parser.add_argument(
            "--pings",
            type=int,
            default=tracking.SIMULATION_STEPS + 1,
            help="Location pings to emit per leg (default: one full leg).",
        )

    def handle(self, *args, **options) -> None:
        if not settings.STCL_DEMO_MODE:
            raise CommandError(
                "Refusing to run: STCL_DEMO_MODE is False. The simulated feed is "
                "for local development only."
            )

        ride = self._resolve_ride(options)
        driver = ride.driver
        if driver is None:
            raise CommandError(
                f"Ride {ride.public_id} has no driver yet — it must be ACCEPTED first."
            )

        self.stdout.write(
            f"Ride {ride.public_id} — starting from {ride.state} (driver: {driver.user.full_name})"
        )

        for action in STEPS:
            ride.refresh_from_db()

            if not self._should_run(ride, action):
                self.stdout.write(f"  skip  {action:9} (ride is {ride.state})")
                continue

            self._run_action(ride, driver, action)
            ride.refresh_from_db()
            self.stdout.write(self.style.SUCCESS(f"  ok    {action:9} -> {ride.state}"))

            # Emit the leg's location trail while the ride is trackable.
            if ride.is_trackable:
                self._emit_pings(ride, driver, options["delay"], options["pings"])

            if options["until"] and ride.state == options["until"]:
                self.stdout.write(f"\nStopping at {ride.state} as requested.")
                return

        ride.refresh_from_db()
        self._report(ride)

    # ------------------------------------------------------------- helpers

    def _resolve_ride(self, options) -> Ride:
        if options["ride"]:
            try:
                return Ride.objects.select_related("driver", "driver__user").get(
                    public_id=options["ride"]
                )
            except (Ride.DoesNotExist, ValueError, TypeError) as exc:
                raise CommandError(f"No ride with public_id {options['ride']!r}.") from exc

        ride = (
            Ride.objects.exclude(state__in=domain.TERMINAL_RIDE_STATES)
            .select_related("driver", "driver__user")
            .order_by("-created_at")
            .first()
        )
        if ride is None:
            raise CommandError("No non-terminal ride found. Book one first, or run `seed_demo`.")
        return ride

    @staticmethod
    def _should_run(ride: Ride, action: str) -> bool:
        if action == "arriving":
            return ride.state == domain.RIDE_ACCEPTED
        if action == "arrived":
            return ride.state == domain.RIDE_DRIVER_ARRIVING and ride.arrived_at is None
        if action == "start":
            return ride.state == domain.RIDE_DRIVER_ARRIVING
        if action == "complete":
            return ride.state == domain.RIDE_IN_PROGRESS
        return False

    @staticmethod
    def _run_action(ride: Ride, driver, action: str) -> None:
        service = {
            "arriving": services.mark_arriving,
            "arrived": services.mark_arrived,
            "start": services.start_trip,
            "complete": services.complete_trip,
        }[action]
        service(ride_id=ride.pk, driver=driver)

    def _emit_pings(self, ride: Ride, driver, delay: float, count: int) -> None:
        for index in range(count):
            ride.refresh_from_db()
            if not ride.is_trackable:
                return
            ping = services.simulate_next_location(ride_id=ride.pk, driver=driver)
            self.stdout.write(f"        ping {index + 1}/{count}  {ping.latitude},{ping.longitude}")
            if delay:
                time.sleep(delay)

    def _report(self, ride: Ride) -> None:
        pings = ride.pings.count()
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS(f"Final state: {ride.state}"))
        self.stdout.write(f"  accepted_at   {ride.accepted_at}")
        self.stdout.write(f"  arriving_at   {ride.arriving_at}")
        self.stdout.write(f"  arrived_at    {ride.arrived_at}")
        self.stdout.write(f"  started_at    {ride.started_at}")
        self.stdout.write(f"  completed_at  {ride.completed_at}")
        self.stdout.write(f"  location pings persisted: {pings}")
