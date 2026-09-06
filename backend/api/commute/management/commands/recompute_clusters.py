"""Regroup students into cabs and report what changed.

Safe to run repeatedly: the grouping is recomputed every time, but rows are
rewritten only when the decision actually differs from the last run.

    python manage.py recompute_clusters --dry-run   # decide, write nothing
    python manage.py recompute_clusters             # decide and persist
"""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from commute import assignment


class Command(BaseCommand):
    help = "Recompute pickup clusters and cab assignments."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Compute and report the result without writing anything at all.",
        )

    def handle(self, *args, **options) -> None:
        dry_run = options["dry_run"]
        result = assignment.recompute(dry_run=dry_run)

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run — nothing was written.\n"))

        for cab in result.assignment_summary:
            self.stdout.write(
                self.style.SUCCESS(
                    f"{cab['cab']}  {cab['cluster']}  "
                    f"{cab['occupied']}/{cab['seats']} seats  "
                    f"{cab['diameter_km']} km across  route {cab['route_km']} km"
                )
            )
            self.stdout.write(f"        driver: {cab['driver']}")
            for stop in cab["stops"]:
                self.stdout.write(
                    f"        {stop['sequence']}. {stop['university_id']:>16}  "
                    f"{stop['distance_from_centre_km']:>6} km from centre  "
                    f"leg {stop['leg_distance_km']} km"
                )
            self.stdout.write("")

        if result.unassigned:
            self.stdout.write(self.style.WARNING("Unassigned:"))
            for entry in result.unassigned:
                self.stdout.write(
                    f"  {entry['university_id']:>16}  {entry['full_name']}  — {entry['reason']}"
                )
            self.stdout.write("")

        self.stdout.write(
            f"{result.students_considered} students considered, "
            f"{result.students_assigned} assigned, "
            f"{result.students_unassigned} unassigned, "
            f"{result.cabs_allocated} cabs allocated."
        )
        self.stdout.write(f"fingerprint {result.fingerprint[:16]}…")
        if result.changed:
            self.stdout.write(
                "Would rewrite rows."
                if dry_run
                else self.style.SUCCESS("Rows rewritten.")
            )
        else:
            self.stdout.write("Unchanged since the last run — no rows were touched.")

        if not dry_run:
            problems = assignment.verify()
            if problems:
                for problem in problems:
                    self.stderr.write(self.style.ERROR(f"  {problem}"))
                raise CommandError(f"{len(problems)} invariant(s) violated after writing.")
            self.stdout.write(self.style.SUCCESS("Invariants verified."))
