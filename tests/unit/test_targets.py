"""Dated targets (TDD 29): expected values from the closed-form future value
S·(1+g)^n + C·((1+g)^n − 1)/g with g = 1.03^(1/12) − 1, computed separately."""

from datetime import date
from decimal import Decimal

import pytest

from accanto.domains.targets import (
    dated_target_check,
    months_between,
    target_date_allowed,
)

TODAY = date(2026, 12, 5)
DUE = date(2032, 12, 5)  # 72 months


def check(start, **kw):
    kw.setdefault("monthly", Decimal("300"))
    kw.setdefault("annual_percent", Decimal("3"))
    return dated_target_check(Decimal("550000"), DUE, TODAY, start=start, **kw)


def test_behind_matts_example():
    result = check(Decimal("400000"), inflation_percent=Decimal("3"))
    assert result["status"] == "behind"
    assert result["months"] == 72
    assert result["projected"] == Decimal("501225.67")
    assert result["gap"] == Decimal("48774.33")
    # 919.8878… rounds up, so following it reaches the target.
    assert result["needed_monthly"] == Decimal("919.89")
    assert result["reached_on"] == date(2035, 7, 5)
    assert result["target_today"] == Decimal("460616.34")


def test_on_track_gap_is_negative_when_ahead():
    result = check(Decimal("450000"))
    assert result["status"] == "on_track"
    assert result["projected"] == Decimal("560928.29")
    assert result["gap"] == Decimal("-10928.29")
    assert result["reached_on"] == date(2032, 6, 5)


def test_unknown_start_is_not_zero():
    result = check(None)
    assert result["status"] == "unknown"
    assert result["projected"] is None and result["needed_monthly"] is None


def test_saving_goal_shows_what_it_takes_not_a_projection():
    # $900 of $1,500 by 5 Jun 2027 (6 months): $600 to go, $100 a month, no growth.
    result = dated_target_check(
        Decimal("1500"), date(2027, 6, 5), TODAY, start=Decimal("900.00")
    )
    assert result["status"] == "in_progress"
    assert result["gap"] == Decimal("600.00")
    assert result["needed_monthly"] == Decimal("100.00")
    assert result["projected"] is None and result["monthly_contribution"] is None


def test_uneven_need_rounds_up_for_goals():
    result = dated_target_check(
        Decimal("1000"), date(2027, 3, 5), TODAY, start=Decimal("0")
    )
    assert result["needed_monthly"] == Decimal("333.34")


def test_reached_and_missed():
    assert check(Decimal("550000"))["status"] == "reached"
    past = dated_target_check(
        Decimal("1500"), date(2026, 11, 30), TODAY, start=Decimal("1200")
    )
    assert past["status"] == "missed" and past["gap"] == Decimal("300")


def test_due_later_this_month_counts_one_month():
    result = dated_target_check(
        Decimal("1000"), date(2026, 12, 20), TODAY, start=Decimal("400")
    )
    assert result["months"] == 1 and result["needed_monthly"] == Decimal("600.00")


@pytest.mark.parametrize(
    ("start", "end", "months"),
    [
        (date(2026, 12, 5), date(2032, 12, 5), 72),
        (date(2026, 12, 5), date(2032, 12, 4), 71),
        (date(2026, 1, 31), date(2026, 2, 28), 0),
    ],
)
def test_months_between(start, end, months):
    assert months_between(start, end) == months


def test_target_date_within_100_years():
    target_date_allowed(date(2126, 12, 5), TODAY)
    with pytest.raises(ValueError):
        target_date_allowed(date(2127, 1, 5), TODAY)
