"""Calendar arithmetic behind the monthly fee.

`commute.calendar` imports no Django and reads no clock, so nothing here takes
the `db` fixture. The rule these tests protect is the one most easily got wrong:
an absence *run* is measured in scheduled commute days, not calendar days, and
what breaks a run is a day the student actually travelled — not a weekend.
"""

from __future__ import annotations

from datetime import date

import pytest

from commute import calendar as fee_calendar

MON_FRI = ["MON", "TUE", "WED", "THU", "FRI"]


def days(*specs) -> set[date]:
    """`days((2026, 11, 3), ...)` -> a set of dates."""
    return {date(*spec) for spec in specs}


def span(start: tuple, end: tuple) -> tuple[date, date]:
    return (date(*start), date(*end))


# ------------------------------------------------------------ contract order


def test_weekday_codes_are_monday_first():
    """`weekday_code` indexes the contract by `date.weekday()`.

    If the shared contract ever reorders its weekday list, every schedule in the
    system silently shifts by a day. This is the test that stops that.
    """
    assert fee_calendar.WEEKDAY_CODES == ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def test_weekday_code_matches_the_real_calendar():
    assert fee_calendar.weekday_code(date(2026, 11, 1)) == "SUN"
    assert fee_calendar.weekday_code(date(2026, 11, 2)) == "MON"
    assert fee_calendar.weekday_code(date(2026, 11, 7)) == "SAT"


# ----------------------------------------------------------------- the month


@pytest.mark.parametrize(
    "year,month,length",
    [(2026, 2, 28), (2028, 2, 29), (2026, 4, 30), (2026, 11, 30), (2026, 1, 31), (2026, 12, 31)],
)
def test_month_lengths_including_a_leap_february(year, month, length):
    assert fee_calendar.days_in_month(year, month) == length
    first, last = fee_calendar.month_bounds(year, month)
    assert first == date(year, month, 1)
    assert last == date(year, month, length)
    assert len(fee_calendar.dates_in_month(year, month)) == length


def test_a_leap_day_is_a_real_day():
    assert date(2028, 2, 29) in fee_calendar.dates_in_month(2028, 2)


# -------------------------------------------------------------- the schedule


def test_november_2026_has_twenty_one_weekdays():
    """The month the worked example uses. Verified against the real calendar."""
    scheduled = fee_calendar.scheduled_commute_days(
        year=2026, month=11, weekdays=MON_FRI
    )
    assert len(scheduled) == 21
    assert scheduled[0] == date(2026, 11, 2)  # the 1st is a Sunday


@pytest.mark.parametrize(
    "weekdays,expected",
    [
        (MON_FRI, 21),
        (["MON", "TUE", "WED", "THU", "FRI", "SAT"], 25),
        (["SAT", "SUN"], 9),
        (["WED"], 4),
        ([], 0),
    ],
)
def test_schedule_shapes(weekdays, expected):
    assert (
        len(fee_calendar.scheduled_commute_days(year=2026, month=11, weekdays=weekdays))
        == expected
    )


def test_an_empty_schedule_yields_no_commute_days():
    assert fee_calendar.scheduled_commute_days(year=2026, month=11, weekdays=[]) == []


def test_weekdays_are_normalised_monday_first_and_deduplicated():
    assert fee_calendar.normalise_weekdays(["FRI", "MON", "FRI"]) == ["MON", "FRI"]


def test_unknown_weekday_codes_are_ignored():
    """A bad entry must not make a student unbillable."""
    assert fee_calendar.normalise_weekdays(["MON", "FUNDAY"]) == ["MON"]


def test_none_is_an_empty_schedule():
    assert fee_calendar.normalise_weekdays(None) == []


def test_college_holidays_are_removed_from_the_schedule():
    """A student cannot be absent on a day the college was shut."""
    holidays = days((2026, 11, 2), (2026, 11, 3))
    scheduled = fee_calendar.scheduled_commute_days(
        year=2026, month=11, weekdays=MON_FRI, holidays=holidays
    )
    assert len(scheduled) == 19
    assert date(2026, 11, 2) not in scheduled


# ------------------------------------------------------------------- ranges


def test_ranges_are_clipped_to_the_month_at_both_edges():
    covered = fee_calendar.expand_ranges(
        [span((2026, 10, 28), (2026, 11, 3)), span((2026, 11, 28), (2026, 12, 4))],
        first=date(2026, 11, 1),
        last=date(2026, 11, 30),
    )
    assert min(covered) == date(2026, 11, 1)
    assert max(covered) == date(2026, 11, 30)
    assert date(2026, 10, 31) not in covered
    assert date(2026, 12, 1) not in covered


def test_a_range_entirely_outside_the_month_contributes_nothing():
    assert (
        fee_calendar.expand_ranges(
            [span((2026, 9, 1), (2026, 9, 30))],
            first=date(2026, 11, 1),
            last=date(2026, 11, 30),
        )
        == set()
    )


def test_overlapping_ranges_are_unioned_not_summed():
    """The anti-double-count guarantee, applied here rather than in the schema."""
    covered = fee_calendar.expand_ranges(
        [span((2026, 11, 1), (2026, 11, 10)), span((2026, 11, 5), (2026, 11, 15))],
        first=date(2026, 11, 1),
        last=date(2026, 11, 30),
    )
    assert len(covered) == 15, "not 10 + 11 = 21"


def test_adjacent_ranges_do_not_double_count():
    covered = fee_calendar.expand_ranges(
        [span((2026, 11, 1), (2026, 11, 5)), span((2026, 11, 6), (2026, 11, 10))],
        first=date(2026, 11, 1),
        last=date(2026, 11, 30),
    )
    assert len(covered) == 10


def test_a_single_day_range_is_one_day():
    covered = fee_calendar.expand_ranges(
        [span((2026, 11, 5), (2026, 11, 5))],
        first=date(2026, 11, 1),
        last=date(2026, 11, 30),
    )
    assert covered == days((2026, 11, 5))


def test_college_holiday_days_counts_calendar_days():
    """Calendar days, not commute days — a shutdown is not student-specific."""
    holidays = fee_calendar.college_holiday_days(
        [span((2026, 11, 1), (2026, 11, 15))], year=2026, month=11
    )
    assert len(holidays) == 15, "includes the weekends inside the shutdown"


# ------------------------------------------------------------------- runs


def scheduled_november():
    return fee_calendar.scheduled_commute_days(year=2026, month=11, weekdays=MON_FRI)


def absence(start_day: int, end_day: int) -> set[date]:
    return fee_calendar.expand_ranges(
        [span((2026, 11, start_day), (2026, 11, end_day))],
        first=date(2026, 11, 1),
        last=date(2026, 11, 30),
    )


def test_a_weekend_does_not_break_a_run():
    """Mon-Fri then Mon-Fri is one run of ten, not two of five."""
    scheduled = scheduled_november()
    missed = absence(2, 13)  # Mon 2 Nov through Fri 13 Nov
    assert fee_calendar.absence_runs(scheduled, missed) == [10]


def test_a_college_holiday_does_not_break_a_run():
    """The holiday was never a commute day, so it cannot interrupt one."""
    holidays = days((2026, 11, 5))
    scheduled = fee_calendar.scheduled_commute_days(
        year=2026, month=11, weekdays=MON_FRI, holidays=holidays
    )
    missed = absence(2, 10)
    # 2,3,4 then 6,9,10 — the 5th is not in the schedule at all.
    assert fee_calendar.absence_runs(scheduled, missed) == [6]


def test_an_attended_day_does_break_a_run():
    scheduled = scheduled_november()
    missed = absence(2, 13) - days((2026, 11, 6))  # travelled on the Friday
    assert sorted(fee_calendar.absence_runs(scheduled, missed)) == [4, 5]


def test_the_longest_of_several_runs_is_taken():
    scheduled = scheduled_november()
    missed = absence(2, 4) | absence(9, 17) | absence(24, 25)
    runs = fee_calendar.absence_runs(scheduled, missed)
    assert sorted(runs) == [2, 3, 7]
    assert fee_calendar.longest_absence_run(scheduled, missed) == 7


def test_no_absence_gives_no_run():
    scheduled = scheduled_november()
    assert fee_calendar.absence_runs(scheduled, set()) == []
    assert fee_calendar.longest_absence_run(scheduled, set()) == 0


def test_a_run_at_the_end_of_the_month_is_closed():
    """A run still open when the month ends must still be counted."""
    scheduled = scheduled_november()
    missed = absence(26, 30)
    assert fee_calendar.absence_runs(scheduled, missed) == [3]  # 26, 27, 30


def test_missing_every_scheduled_day_is_one_long_run():
    scheduled = scheduled_november()
    missed = set(scheduled)
    assert fee_calendar.absence_runs(scheduled, missed) == [21]


def test_missed_days_are_reported_in_date_order():
    scheduled = scheduled_november()
    missed = absence(9, 13)
    listed = fee_calendar.missed_commute_days(scheduled, missed)
    assert listed == sorted(listed)
    assert len(listed) == 5


def test_absence_on_a_non_commute_day_counts_for_nothing():
    """Being away on a Sunday is not missing a commute."""
    scheduled = scheduled_november()
    missed = absence(7, 8)  # Saturday and Sunday
    assert fee_calendar.missed_commute_days(scheduled, missed) == []
    assert fee_calendar.longest_absence_run(scheduled, missed) == 0


# ----------------------------------------------- the worked example, verified


def test_the_november_2026_pair():
    """Two absences of identical calendar length, opposite outcomes.

    This is the example in the approved plan, and the clearest statement of why
    the rule is counted in commute days rather than calendar days.
    """
    scheduled = scheduled_november()

    long_absence = absence(3, 13)  # 11 calendar days
    short_absence = absence(6, 16)  # also 11 calendar days

    assert fee_calendar.longest_absence_run(scheduled, long_absence) == 9
    assert fee_calendar.longest_absence_run(scheduled, short_absence) == 7
