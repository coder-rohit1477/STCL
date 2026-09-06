"""The monthly fee rules — pure, and the source of truth for what is owed.

No Django, no database, no clock. `compute()` is a function of its arguments,
so the same inputs always yield the same fee and the same explanation.

What the fee is
---------------
A **monthly** charge for a seat being available, not a tally of rides taken.
That single sentence is why Rule A exists and why it reduces nothing: a student
who takes a few days off has not stopped holding a seat, so their fee does not
move. Only a genuinely extended absence, or the college itself closing for most
of the month, changes what is owed.

The three rules
---------------
    A  PERSONAL_SHORT_HOLIDAY   1 <= longest run <= 7 commute days    ->  0%
    B  EXTENDED_ABSENCE         longest run > 7 commute days          -> 50%
    C  COLLEGE_HOLIDAY          > 14 calendar days of shutdown        -> 50%

Rule A is a rule, not the absence of one. It is evaluated, recorded and
explained in every breakdown, so "a personal holiday does not reduce the fee" is
something the system states rather than something a reader infers from silence.

Composition
-----------
    applied_rate = MAXIMUM of the rates that fired      -- never a sum

A student with both a fortnight's absence and a three-week shutdown pays half,
not nothing. Because no rule exceeds 0.5 and the maximum is taken, the reduction
can never exceed 50%, and `payable_amount` therefore stays strictly positive for
any positive base fee — which is what keeps the engine incapable of producing a
statement that `FeePayment`'s `amount > 0` constraint would refuse.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from commute import calendar as fee_calendar

# -- rule identity -----------------------------------------------------------

PERSONAL_SHORT_HOLIDAY = "PERSONAL_SHORT_HOLIDAY"
EXTENDED_ABSENCE = "EXTENDED_ABSENCE"
COLLEGE_HOLIDAY = "COLLEGE_HOLIDAY"

#: How the applied rate is chosen from the rates that fired.
COMPOSITION_MAXIMUM = "MAXIMUM"

#: Where a value came from, recorded so a statement explains itself.
SOURCE_STUDENT = "STUDENT"
SOURCE_INSTITUTION_DEFAULT = "INSTITUTION_DEFAULT"

ENGINE_VERSION = "v1"

NO_REDUCTION = Decimal("0.000")
HALF = Decimal("0.500")

_RATE = Decimal("0.001")
_MONEY = Decimal("0.01")

#: Default thresholds. Overridden per call by the caller's configuration.
DEFAULT_EXTENDED_ABSENCE_DAYS = 7
DEFAULT_COLLEGE_HOLIDAY_DAYS = 14


@dataclass(frozen=True)
class FeeInputs:
    """Everything the rules need, already read out of the database."""

    year: int
    month: int
    base_fee: Decimal
    base_fee_source: str
    commute_weekdays: list[str]
    schedule_source: str
    holiday_ranges: list[tuple[date, date]] = field(default_factory=list)
    absence_ranges: list[tuple[date, date]] = field(default_factory=list)
    holiday_labels: list[str] = field(default_factory=list)
    extended_absence_days: int = DEFAULT_EXTENDED_ABSENCE_DAYS
    college_holiday_days: int = DEFAULT_COLLEGE_HOLIDAY_DAYS


@dataclass(frozen=True)
class FeeResult:
    """What is owed, and the complete reasoning behind it."""

    base_fee: Decimal
    reduction_rate: Decimal
    reduction_reason: str
    payable_amount: Decimal
    breakdown: dict


def _rule(code: str, *, fired: bool, rate: Decimal, because: str) -> dict:
    return {
        "code": code,
        "fired": fired,
        "rate": format(rate, "f"),
        "because": because,
    }


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def compute(inputs: FeeInputs) -> FeeResult:
    """Work out one student's fee for one calendar month.

    Deterministic and side-effect free. The returned `breakdown` is the whole
    calculation, so nothing downstream ever needs to recompute any part of it.
    """
    year, month = inputs.year, inputs.month

    # -- the month's shape --------------------------------------------------
    holidays = fee_calendar.college_holiday_days(
        inputs.holiday_ranges, year=year, month=month
    )
    weekdays = fee_calendar.normalise_weekdays(inputs.commute_weekdays)
    scheduled = fee_calendar.scheduled_commute_days(
        year=year, month=month, weekdays=weekdays, holidays=holidays
    )

    first, last = fee_calendar.month_bounds(year, month)
    absence_days = fee_calendar.expand_ranges(
        inputs.absence_ranges, first=first, last=last
    )
    missed = fee_calendar.missed_commute_days(scheduled, absence_days)
    longest_run = fee_calendar.longest_absence_run(scheduled, absence_days)

    holiday_count = len(holidays)
    absence_limit = inputs.extended_absence_days
    holiday_limit = inputs.college_holiday_days

    # -- the rules ----------------------------------------------------------
    short_holiday = 0 < longest_run <= absence_limit
    extended = longest_run > absence_limit
    shutdown = holiday_count > holiday_limit

    if longest_run == 0:
        short_reason = "no absence was recorded this month"
    elif short_holiday:
        short_reason = (
            f"the longest absence was {_plural(longest_run, 'commute day')}, "
            f"within the {absence_limit}-day personal allowance, so the fee is unchanged"
        )
    else:
        short_reason = (
            f"the longest absence was {_plural(longest_run, 'commute day')}, "
            f"beyond the {absence_limit}-day personal allowance"
        )

    rules = [
        _rule(
            PERSONAL_SHORT_HOLIDAY,
            fired=short_holiday,
            rate=NO_REDUCTION,
            because=short_reason,
        ),
        _rule(
            EXTENDED_ABSENCE,
            fired=extended,
            rate=HALF if extended else NO_REDUCTION,
            because=(
                f"{_plural(longest_run, 'consecutive scheduled commute day')} missed, "
                f"more than {absence_limit}"
                if extended
                else (
                    f"the longest absence was {longest_run} commute days, "
                    f"not more than {absence_limit}"
                )
            ),
        ),
        _rule(
            COLLEGE_HOLIDAY,
            fired=shutdown,
            rate=HALF if shutdown else NO_REDUCTION,
            because=(
                f"{_plural(holiday_count, 'college holiday day')} this month, "
                f"more than {holiday_limit}"
                if shutdown
                else (
                    f"{_plural(holiday_count, 'college holiday day')} this month, "
                    f"not more than {holiday_limit}"
                )
            ),
        ),
    ]

    # -- composition: the largest rate that fired, never a sum ---------------
    fired = [rule for rule in rules if rule["fired"]]
    applied_rate = max(
        (Decimal(rule["rate"]) for rule in fired), default=NO_REDUCTION
    ).quantize(_RATE)

    # The reason names the rule that actually set the rate. Rule A never sets it
    # — it fires at zero — so a reduced statement always names B or C, matching
    # MonthlyFeeStatement.REDUCTION_REASON_CHOICES.
    reason = ""
    if applied_rate > NO_REDUCTION:
        reason = next(
            rule["code"] for rule in rules if rule["fired"] and Decimal(rule["rate"]) == applied_rate
        )

    base_fee = Decimal(inputs.base_fee).quantize(_MONEY, rounding=ROUND_HALF_UP)
    payable = (base_fee * (Decimal(1) - applied_rate)).quantize(
        _MONEY, rounding=ROUND_HALF_UP
    )

    breakdown = {
        "engine_version": ENGINE_VERSION,
        "period": {
            "year": year,
            "month": month,
            "days_in_month": fee_calendar.days_in_month(year, month),
            "first_day": first.isoformat(),
            "last_day": last.isoformat(),
        },
        "schedule": {
            "commute_weekdays": weekdays,
            "source": inputs.schedule_source,
            "scheduled_commute_days": len(scheduled),
        },
        "college_holidays": {
            "calendar_days": holiday_count,
            "threshold_days": holiday_limit,
            "ranges": [
                {"start": start.isoformat(), "end": end.isoformat(), "name": label}
                for (start, end), label in zip(
                    inputs.holiday_ranges,
                    inputs.holiday_labels
                    or [""] * len(inputs.holiday_ranges),
                    strict=False,
                )
            ],
        },
        "absences": {
            "missed_commute_days": len(missed),
            "longest_run_commute_days": longest_run,
            "threshold_commute_days": absence_limit,
            "runs": fee_calendar.absence_runs(scheduled, absence_days),
            "ranges": [
                {"start": start.isoformat(), "end": end.isoformat()}
                for start, end in inputs.absence_ranges
            ],
        },
        "rules": rules,
        "composition": {
            "method": COMPOSITION_MAXIMUM,
            "applied_rate": format(applied_rate, "f"),
            "applied_reason": reason,
        },
        "amounts": {
            "base_fee": format(base_fee, "f"),
            "base_fee_source": inputs.base_fee_source,
            "payable_amount": format(payable, "f"),
        },
    }

    return FeeResult(
        base_fee=base_fee,
        reduction_rate=applied_rate,
        reduction_reason=reason,
        payable_amount=payable,
        breakdown=breakdown,
    )
