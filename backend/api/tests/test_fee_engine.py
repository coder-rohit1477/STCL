"""The monthly fee rules.

Pure — no database, no clock. Each rule is exercised alone so a failure names
the rule that broke, and then together so the composition rule is protected in
its own right.

The two things most worth getting wrong, and therefore most tested:

* **a personal holiday must not reduce the fee** — Rule A fires and changes
  nothing, and it must be visibly evaluated rather than silently absent
* **two reductions must not stack** — the applied rate is the maximum of what
  fired, so a student with both an extended absence and a shutdown pays half,
  not nothing
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import pytest

from commute import fees

MON_FRI = ["MON", "TUE", "WED", "THU", "FRI"]
BASE = Decimal("4000.00")
FULL = Decimal("4000.00")
HALF_PAID = Decimal("2000.00")


def span(start_day: int, end_day: int, *, year=2026, month=11):
    return (date(year, month, start_day), date(year, month, end_day))


def inputs(*, absences=(), holidays=(), base_fee=BASE, weekdays=MON_FRI, year=2026, month=11):
    return fees.FeeInputs(
        year=year,
        month=month,
        base_fee=base_fee,
        base_fee_source=fees.SOURCE_INSTITUTION_DEFAULT,
        commute_weekdays=list(weekdays),
        schedule_source=fees.SOURCE_INSTITUTION_DEFAULT,
        holiday_ranges=list(holidays),
        absence_ranges=list(absences),
    )


def rule(result, code):
    return next(item for item in result.breakdown["rules"] if item["code"] == code)


# ---------------------------------------------------------------- normal month


def test_a_normal_month_is_the_full_fee():
    result = fees.compute(inputs())
    assert result.payable_amount == FULL
    assert result.reduction_rate == Decimal("0.000")
    assert result.reduction_reason == ""


def test_a_normal_month_still_evaluates_every_rule():
    result = fees.compute(inputs())
    codes = [item["code"] for item in result.breakdown["rules"]]
    assert codes == [
        fees.PERSONAL_SHORT_HOLIDAY,
        fees.EXTENDED_ABSENCE,
        fees.COLLEGE_HOLIDAY,
    ]
    assert all(item["fired"] is False for item in result.breakdown["rules"])


# ------------------------------------------------------- Rule A: short holiday


def test_a_short_personal_holiday_does_not_reduce_the_fee():
    """Three days off changes nothing. The fee buys availability, not rides."""
    result = fees.compute(inputs(absences=[span(9, 11)]))
    assert result.payable_amount == FULL
    assert result.reduction_rate == Decimal("0.000")


def test_rule_a_is_visibly_evaluated_not_merely_absent():
    result = fees.compute(inputs(absences=[span(9, 11)]))
    entry = rule(result, fees.PERSONAL_SHORT_HOLIDAY)
    assert entry["fired"] is True
    assert entry["rate"] == "0.000"
    assert "within the 7-day personal allowance" in entry["because"]


def test_rule_a_does_not_fire_when_nothing_was_missed():
    result = fees.compute(inputs())
    entry = rule(result, fees.PERSONAL_SHORT_HOLIDAY)
    assert entry["fired"] is False
    assert "no absence" in entry["because"]


def test_separate_short_absences_never_aggregate():
    """Three separate three-day trips are three holidays, not one long absence.

    Nine missed commute days in total, but the longest unbroken run is three, so
    the fee does not move. Counting totals instead of runs would halve it.
    """
    result = fees.compute(inputs(absences=[span(2, 4), span(11, 13), span(23, 25)]))
    assert result.breakdown["absences"]["missed_commute_days"] == 9
    assert result.breakdown["absences"]["longest_run_commute_days"] == 3
    assert result.payable_amount == FULL


# ---------------------------------------------------- Rule B: extended absence


def test_an_extended_absence_halves_the_fee():
    result = fees.compute(inputs(absences=[span(2, 13)]))  # 10 commute days
    assert result.breakdown["absences"]["longest_run_commute_days"] == 10
    assert result.reduction_rate == Decimal("0.500")
    assert result.reduction_reason == fees.EXTENDED_ABSENCE
    assert result.payable_amount == HALF_PAID


@pytest.mark.parametrize(
    "absence_span,run,expected",
    [
        (span(6, 16), 7, FULL),  # exactly 7 -> no reduction
        (span(5, 16), 8, HALF_PAID),  # exactly 8 -> halved
    ],
    ids=["run-of-7-full-fee", "run-of-8-halved"],
)
def test_the_seven_day_boundary(absence_span, run, expected):
    result = fees.compute(inputs(absences=[absence_span]))
    assert result.breakdown["absences"]["longest_run_commute_days"] == run
    assert result.payable_amount == expected


def test_rule_b_and_rule_a_are_mutually_exclusive():
    for absence_span in (span(9, 11), span(2, 13)):
        result = fees.compute(inputs(absences=[absence_span]))
        fired = {item["code"] for item in result.breakdown["rules"] if item["fired"]}
        assert not {fees.PERSONAL_SHORT_HOLIDAY, fees.EXTENDED_ABSENCE}.issubset(fired)


# ----------------------------------------------------- Rule C: college holiday


def test_a_long_college_holiday_halves_the_fee():
    result = fees.compute(inputs(holidays=[span(1, 20)]))
    assert result.breakdown["college_holidays"]["calendar_days"] == 20
    assert result.reduction_rate == Decimal("0.500")
    assert result.reduction_reason == fees.COLLEGE_HOLIDAY
    assert result.payable_amount == HALF_PAID


@pytest.mark.parametrize(
    "holiday_span,count,expected",
    [
        (span(1, 14), 14, FULL),  # exactly 14 -> no reduction
        (span(1, 15), 15, HALF_PAID),  # exactly 15 -> halved
    ],
    ids=["14-days-full-fee", "15-days-halved"],
)
def test_the_fourteen_day_boundary(holiday_span, count, expected):
    result = fees.compute(inputs(holidays=[holiday_span]))
    assert result.breakdown["college_holidays"]["calendar_days"] == count
    assert result.payable_amount == expected


def test_holiday_days_are_counted_as_calendar_days():
    """Not commute days — a shutdown gives every student the same answer."""
    result = fees.compute(inputs(holidays=[span(2, 16)]))
    assert result.breakdown["college_holidays"]["calendar_days"] == 15
    assert result.payable_amount == HALF_PAID


def test_overlapping_holidays_do_not_double_count():
    """Two overlapping shutdowns covering 14 days must not read as 20."""
    result = fees.compute(inputs(holidays=[span(1, 10), span(5, 14)]))
    assert result.breakdown["college_holidays"]["calendar_days"] == 14
    assert result.payable_amount == FULL


def test_a_shutdown_does_not_read_as_a_personal_absence():
    """Holidays leave the schedule, so Rule B cannot fire because of them."""
    result = fees.compute(inputs(holidays=[span(1, 20)]))
    assert result.breakdown["absences"]["longest_run_commute_days"] == 0
    assert rule(result, fees.EXTENDED_ABSENCE)["fired"] is False


# ------------------------------------------------------------- composition


def test_both_reductions_firing_still_gives_exactly_fifty_percent():
    """The composition rule. Summing would give 100% and a free month."""
    result = fees.compute(inputs(absences=[span(2, 13)], holidays=[span(16, 30)]))

    assert rule(result, fees.EXTENDED_ABSENCE)["fired"] is True
    assert rule(result, fees.COLLEGE_HOLIDAY)["fired"] is True
    assert result.reduction_rate == Decimal("0.500")
    assert result.payable_amount == HALF_PAID
    assert result.payable_amount != Decimal("0.00")


def test_when_both_reductions_fire_the_recorded_reason_is_deterministic():
    """Two rules tie at 0.500, so the tie-break must not be left to chance.

    The rules are evaluated in a fixed order and the first at the winning rate
    is recorded, which makes EXTENDED_ABSENCE the reason whenever it fires. The
    rate — the part that decides what is owed — is identical either way; this
    pins the *label* so a statement never flickers between two explanations for
    the same money.
    """
    case = inputs(absences=[span(2, 13)], holidays=[span(16, 30)])
    first = fees.compute(case)
    assert first.reduction_reason == fees.EXTENDED_ABSENCE
    for _ in range(10):
        assert fees.compute(case).reduction_reason == fees.EXTENDED_ABSENCE


def test_a_shutdown_alone_is_recorded_as_the_college_holiday_reason():
    result = fees.compute(inputs(holidays=[span(1, 20)]))
    assert result.reduction_reason == fees.COLLEGE_HOLIDAY


def test_the_composition_method_is_recorded_as_maximum():
    result = fees.compute(inputs(absences=[span(2, 13)]))
    assert result.breakdown["composition"]["method"] == fees.COMPOSITION_MAXIMUM
    assert result.breakdown["composition"]["applied_rate"] == "0.500"
    assert result.breakdown["composition"]["applied_reason"] == fees.EXTENDED_ABSENCE


def test_the_reduction_can_never_exceed_half():
    result = fees.compute(inputs(absences=[span(1, 30)], holidays=[span(1, 30)]))
    assert result.reduction_rate <= Decimal("0.500")
    assert result.payable_amount >= (BASE / 2).quantize(Decimal("0.01"))


def test_the_applied_reason_is_only_ever_a_reducing_rule():
    """Rule A fires at zero, so it must never become the statement's reason."""
    result = fees.compute(inputs(absences=[span(9, 11)]))
    assert rule(result, fees.PERSONAL_SHORT_HOLIDAY)["fired"] is True
    assert result.reduction_reason == ""


def test_the_reason_matches_the_statement_model_choices():
    from commute.models import MonthlyFeeStatement

    allowed = {code for code, _label in MonthlyFeeStatement.REDUCTION_REASON_CHOICES}
    for case in (
        inputs(),
        inputs(absences=[span(9, 11)]),
        inputs(absences=[span(2, 13)]),
        inputs(holidays=[span(1, 20)]),
        inputs(absences=[span(2, 13)], holidays=[span(16, 30)]),
    ):
        assert fees.compute(case).reduction_reason in allowed


# ---------------------------------------------------------------- base fee


def test_a_student_override_wins_over_the_institution_default():
    result = fees.compute(inputs(base_fee=Decimal("3200.00")))
    assert result.base_fee == Decimal("3200.00")
    assert result.payable_amount == Decimal("3200.00")


def test_the_base_fee_source_is_recorded():
    result = fees.compute(inputs())
    assert result.breakdown["amounts"]["base_fee_source"] == fees.SOURCE_INSTITUTION_DEFAULT


def test_an_overridden_base_fee_still_halves_correctly():
    result = fees.compute(inputs(base_fee=Decimal("3000.00"), absences=[span(2, 13)]))
    assert result.payable_amount == Decimal("1500.00")


@pytest.mark.parametrize(
    "base,expected",
    [
        (Decimal("4000.00"), Decimal("2000.00")),
        (Decimal("3333.33"), Decimal("1666.67")),  # .665 rounds half up
        (Decimal("1000.01"), Decimal("500.01")),  # .005 rounds half up
        (Decimal("0.01"), Decimal("0.01")),
    ],
)
def test_rounding_is_half_up_to_two_places(base, expected):
    result = fees.compute(inputs(base_fee=base, absences=[span(2, 13)]))
    assert result.payable_amount == expected


def test_payable_is_always_positive():
    """Which is why the engine can never trip FeePayment's amount > 0 check."""
    result = fees.compute(inputs(base_fee=Decimal("0.01"), absences=[span(1, 30)]))
    assert result.payable_amount > Decimal("0.00")


# ------------------------------------------------------------ determinism


def test_the_same_inputs_always_give_the_same_answer():
    case = inputs(absences=[span(2, 13)], holidays=[span(20, 22)])
    first = fees.compute(case)
    for _ in range(20):
        again = fees.compute(case)
        assert again.payable_amount == first.payable_amount
        assert again.breakdown == first.breakdown


def test_the_breakdown_is_byte_stable():
    from commute.assignment import canonical_json

    case = inputs(absences=[span(2, 13)])
    rendered = canonical_json(fees.compute(case).breakdown)
    for _ in range(10):
        assert canonical_json(fees.compute(case).breakdown) == rendered


def test_the_breakdown_is_json_serialisable():
    """It is stored in a JSONField, so it must contain no Decimal or date."""
    result = fees.compute(inputs(absences=[span(2, 13)], holidays=[span(20, 22)]))
    assert json.loads(json.dumps(result.breakdown)) == result.breakdown


def test_the_breakdown_carries_everything_the_ui_needs():
    result = fees.compute(inputs(absences=[span(2, 13)], holidays=[span(20, 22)]))
    top = result.breakdown

    assert top["period"] == {
        "year": 2026,
        "month": 11,
        "days_in_month": 30,
        "first_day": "2026-11-01",
        "last_day": "2026-11-30",
    }
    assert top["schedule"]["commute_weekdays"] == MON_FRI
    # 21 weekdays, less the one holiday day that falls on a weekday: 20 Nov is a
    # Friday, 21st and 22nd are the weekend and were never commute days.
    assert top["schedule"]["scheduled_commute_days"] == 20
    assert top["college_holidays"]["threshold_days"] == 14
    assert top["absences"]["threshold_commute_days"] == 7
    assert top["amounts"]["base_fee"] == "4000.00"
    assert top["amounts"]["payable_amount"] == "2000.00"
    assert top["engine_version"] == fees.ENGINE_VERSION
    assert all("because" in item for item in top["rules"])


# ------------------------------------------------------------- degenerate


def test_a_student_with_no_schedule_pays_the_full_fee():
    """No commute days means no absence is possible, so nothing reduces it."""
    result = fees.compute(inputs(weekdays=[], absences=[span(1, 30)]))
    assert result.breakdown["schedule"]["scheduled_commute_days"] == 0
    assert result.breakdown["absences"]["longest_run_commute_days"] == 0
    assert result.payable_amount == FULL


def test_a_month_entirely_shut_is_halved_not_zeroed():
    result = fees.compute(inputs(holidays=[span(1, 30)]))
    assert result.breakdown["schedule"]["scheduled_commute_days"] == 0
    assert result.payable_amount == HALF_PAID


def test_an_absence_outside_the_month_is_ignored():
    result = fees.compute(
        inputs(absences=[(date(2026, 9, 1), date(2026, 9, 30))])
    )
    assert result.breakdown["absences"]["missed_commute_days"] == 0
    assert result.payable_amount == FULL


def test_an_absence_straddling_the_month_start_counts_only_its_tail():
    """D-1: runs are evaluated inside the month, never stitched across one."""
    result = fees.compute(inputs(absences=[(date(2026, 10, 20), date(2026, 11, 6))]))
    assert result.breakdown["absences"]["longest_run_commute_days"] == 5
    assert result.payable_amount == FULL


def test_february_in_a_leap_year_is_handled():
    result = fees.compute(inputs(year=2028, month=2))
    assert result.breakdown["period"]["days_in_month"] == 29
    assert result.payable_amount == FULL


# -------------------------------------------- the worked example, end to end


def test_the_november_2026_pair_produces_opposite_fees():
    """Identical calendar length, opposite outcomes — the headline example."""
    long_absence = fees.compute(inputs(absences=[span(3, 13)]))
    short_absence = fees.compute(inputs(absences=[span(6, 16)]))

    assert long_absence.breakdown["absences"]["longest_run_commute_days"] == 9
    assert long_absence.payable_amount == HALF_PAID

    assert short_absence.breakdown["absences"]["longest_run_commute_days"] == 7
    assert short_absence.payable_amount == FULL
