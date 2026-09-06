"""Produce monthly fee statements for a calendar month.

Safe to run repeatedly: a rerun over unchanged data writes nothing.

    python manage.py recompute_fees --year 2026 --month 11 --dry-run
    python manage.py recompute_fees --year 2026 --month 11
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from commute import billing


class Command(BaseCommand):
    help = "Recompute monthly fee statements for one month."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--year", type=int, required=True)
        parser.add_argument("--month", type=int, required=True, help="1-12.")
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would change without writing anything.",
        )

    def handle(self, *args, **options) -> None:
        dry_run = options["dry_run"]
        result = billing.recompute_month(
            year=options["year"], month=options["month"], dry_run=dry_run
        )

        if dry_run:
            self.stdout.write(self.style.WARNING("Dry run — nothing was written.\n"))

        for outcome in result.outcomes:
            amount = "" if outcome.payable_amount is None else f"INR {outcome.payable_amount}"
            line = f"  {outcome.university_id:>16}  {outcome.status:<18} {amount}"
            if outcome.detail:
                line += f"  — {outcome.detail}"
            style = (
                self.style.ERROR
                if outcome.status == billing.LOCKED_DISCREPANCY
                else self.style.SUCCESS
                if outcome.status in (billing.CREATED, billing.UPDATED)
                else str
            )
            self.stdout.write(style(line))

        if result.skipped_students:
            self.stdout.write(self.style.WARNING("\nNot billed:"))
            for outcome in result.skipped_students:
                self.stdout.write(
                    f"  {outcome.university_id:>16}  {outcome.status}  — {outcome.detail}"
                )

        self.stdout.write(
            f"\n{result.year}-{result.month:02d}: "
            f"{result.created} created, {result.updated} updated, "
            f"{result.unchanged} unchanged, {result.locked} locked, "
            f"{result.skipped} not billed."
        )
        if result.discrepancies:
            self.stdout.write(
                self.style.ERROR(
                    f"{result.discrepancies} paid statement(s) no longer match their "
                    f"calculation. They were NOT modified — review them."
                )
            )
