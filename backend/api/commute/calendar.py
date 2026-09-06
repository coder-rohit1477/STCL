"""Calendar arithmetic for the monthly fee — dates only, never a clock.

This module imports no Django and reads no current time. Every function is a
pure function of the arguments it is given, so the same month and the same
stored rows always produce the same answer regardless of when, where or in what
timezone the code runs.

That constraint is deliberate rather than stylistic. The one date bug this
project has carried (TD-01) came from comparing a UTC-derived date against a
locally-derived one, and a fee engine is nothing *but* date comparisons. A
module that cannot read a clock cannot repeat that mistake.

The one subtle definition
-------------------------
A student's absence is measured in **scheduled commute days**, and a *run* is a
block of missed days that are adjacent **in the ordered list of scheduled
commute days** — not adjacent on the calendar.

    Mon Tue Wed Thu Fri (Sat Sun) Mon Tue
     x   x   x   x   x    - -      x   x     -> one run of 7, not two of 5 and 2

A weekend does not break a run, because those were never commute days. Neither
does a college holiday, for the same reason. What *does* break a run is a
scheduled commute day the student actually travelled on.
"""

from __future__ import annotations

import calendar as _stdlib_calendar
from collections.abc import Iterable, Sequence
from datetime import date, timedelta

from core import domain

#: Weekday codes in `date.weekday()` order — Monday first. Taken from the shared
#: contract rather than written out here, so the three codebases cannot disagree
#: about what "MON" means. `test_fee_calendar` asserts the contract still lists
#: them in this order, because indexing by `date.weekday()` depends on it.
WEEKDAY_CODES: list[str] = domain.WEEKDAY_VALUES

DateRange = tuple[date, date]


def days_in_month(year: int, month: int) -> int:
    return _stdlib_calendar.monthrange(year, month)[1]


def month_bounds(year: int, month: int) -> DateRange:
    """The first and last calendar day of a month, inclusive."""
    return date(year, month, 1), date(year, month, days_in_month(year, month))


def dates_in_month(year: int, month: int) -> list[date]:
    first, last = month_bounds(year, month)
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


def weekday_code(day: date) -> str:
    """"MON" ... "SUN" for a date."""
    return WEEKDAY_CODES[day.weekday()]


def normalise_weekdays(weekdays: Iterable[str] | None) -> list[str]:
    """Deduplicate and order a weekday selection Monday-first.

    Unknown codes are dropped rather than raising: a schedule is descriptive
    data, and one bad entry should not make a student unbillable. Validation of
    what may be *written* belongs at the edge that accepts it.
    """
    chosen = set(weekdays or ())
    return [code for code in WEEKDAY_CODES if code in chosen]


def expand_ranges(
    ranges: Iterable[DateRange],
    *,
    first: date,
    last: date,
) -> set[date]:
    """Every date covered by `ranges`, clipped to [first, last], as a set.

    A **set** is the anti-double-count guarantee the fee rules depend on: two
    overlapping holidays, or two absences that share a week, contribute each
    shared day exactly once. This is why the database deliberately has no
    overlap constraint on either range model — the rule that matters is applied
    here, where it can be tested.
    """
    covered: set[date] = set()
    for start, end in ranges:
        window_start = max(start, first)
        window_end = min(end, last)
        if window_start > window_end:
            continue  # entirely outside the month
        covered.update(
            window_start + timedelta(days=offset)
            for offset in range((window_end - window_start).days + 1)
        )
    return covered


def college_holiday_days(
    ranges: Iterable[DateRange], *, year: int, month: int
) -> set[date]:
    """Calendar days the college is shut during the month.

    Counted in **calendar** days, not commute days: a shutdown is a property of
    the institution's calendar and must give every student the same answer,
    whatever days they personally travel.
    """
    first, last = month_bounds(year, month)
    return expand_ranges(ranges, first=first, last=last)


def scheduled_commute_days(
    *,
    year: int,
    month: int,
    weekdays: Sequence[str],
    holidays: set[date] | None = None,
) -> list[date]:
    """The days this student was due to travel, in date order.

    College holidays are removed because a student cannot be absent on a day the
    college was shut. Without that subtraction a shutdown would read as an
    extended personal absence and the two reductions would compound — which the
    rules explicitly forbid.
    """
    chosen = set(normalise_weekdays(weekdays))
    shut = holidays or set()
    return [
        day
        for day in dates_in_month(year, month)
        if weekday_code(day) in chosen and day not in shut
    ]


def missed_commute_days(
    scheduled: Sequence[date], absence_days: set[date]
) -> list[date]:
    """Scheduled days the student did not travel, in date order."""
    return [day for day in scheduled if day in absence_days]


def absence_runs(scheduled: Sequence[date], absence_days: set[date]) -> list[int]:
    """Lengths of each unbroken block of missed scheduled commute days.

    Adjacency is measured in the scheduled list, so a weekend or a holiday
    between two missed days does not split the run. A scheduled day the student
    actually travelled on does.
    """
    runs: list[int] = []
    current = 0
    for day in scheduled:
        if day in absence_days:
            current += 1
        elif current:
            runs.append(current)
            current = 0
    if current:
        runs.append(current)
    return runs


def longest_absence_run(scheduled: Sequence[date], absence_days: set[date]) -> int:
    """The longest unbroken absence, in scheduled commute days. 0 if none."""
    return max(absence_runs(scheduled, absence_days), default=0)
