"""Progress toward saving, investment and giving targets (TDD 09, TDD 29)."""

from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal

from accanto.domains.projections import (
    MAX_MONTHS,
    _add_months,
    cents,
    grow,
    inflation_factor,
    required_contribution,
)

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def target_gap(target, progress) -> tuple[Decimal | None, Decimal | None]:
    """Remaining to a target (never below zero) and the percent of it reached."""
    if target is None or Decimal(target) <= 0:
        return None, None
    target, progress = Decimal(target), Decimal(progress)
    remaining = max(target - progress, ZERO).quantize(CENT)
    percent = (progress / target * 100).quantize(CENT, rounding=ROUND_HALF_EVEN)
    return remaining, percent


def months_between(start: date, end: date) -> int:
    """Whole months from start to end: 5 Dec 2026 to 5 Dec 2032 is 72."""
    months = (end.year - start.year) * 12 + end.month - start.month
    return months - (end.day < start.day)


def target_date_allowed(target_date: date | None, today: date) -> None:
    """A target date may be past (it then reads as reached or missed), but no
    more than 100 years out, the projection horizon."""
    if target_date is not None and months_between(today, target_date) > MAX_MONTHS:
        raise ValueError("Choose a target date within 100 years.")


def dated_target_check(
    target: Decimal,
    target_date: date,
    today: date,
    *,
    start: Decimal | None,
    monthly: Decimal | None = None,
    annual_percent: Decimal = ZERO,
    inflation_percent: Decimal = ZERO,
) -> dict:
    """Whether a target amount is reached by its date (TDD 29).

    start is the value today: an investment's latest observation, or a goal's
    remaining saved. None is unknown, never zero. With monthly (an investment's
    expected contribution) the start grows as Projections grow it and the check
    is on_track or behind by the projected value on the date. Without monthly (a
    saving goal) nothing is projected: the check says what it takes, the gap and
    the level monthly amount that reaches the target, and is in_progress.
    Reached and missed apply to both. Amounts are nominal; target_today is the
    target in today's dollars at the inflation rate.
    """
    result = {
        "status": "unknown",
        "target": target,
        "target_date": target_date,
        "months": 0,
        "start": start,
        "monthly_contribution": None if monthly is None else cents(monthly),
        "return_percent": None if monthly is None else annual_percent,
        "projected": None,
        "gap": None,
        "needed_monthly": None,
        "reached_on": None,
        "target_today": None,
    }
    if start is None:
        return result
    months = max(months_between(today, target_date), 0)
    if target_date > today:
        months = max(months, 1)  # due later this month: one more contribution
        result["target_today"] = cents(
            target / inflation_factor(inflation_percent, months)
        )
    result["months"] = months
    if start >= target:
        return result | {"status": "reached", "gap": ZERO, "needed_monthly": ZERO}
    if target_date <= today:
        return result | {"status": "missed", "gap": target - start}
    needed = required_contribution(start, target, annual_percent, months)
    if monthly is None:
        return result | {
            "status": "in_progress",
            "gap": target - start,
            "needed_monthly": needed,
        }
    projected = cents(grow(start, monthly, annual_percent, months=months)["final"])
    reach = grow(start, monthly, annual_percent, target=target)["months_to_target"]
    return result | {
        "status": "on_track" if projected >= target else "behind",
        "projected": projected,
        "gap": target - projected,
        "needed_monthly": needed,
        "reached_on": None if reach is None else _add_months(today, reach),
    }
