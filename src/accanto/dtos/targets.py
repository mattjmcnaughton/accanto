"""The on-track check for a dated target (TDD 29), shared by the API and agents."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TargetCheck(BaseModel):
    """Computed on read from the target and today's figures; never stored."""

    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "reached", "on_track", "behind", "in_progress", "missed", "unknown"
    ] = Field(
        description="reached (the value already meets the target); on_track or "
        "behind (investments: the projected value on the date meets the target "
        "or not); in_progress (saving goals: not yet reached, see gap and "
        "needed_monthly); missed (the date passed short of the target); unknown "
        "(an investment with no observed value)."
    )
    target: str = Field(description="Target amount in future (nominal) USD.")
    target_date: date
    months: int = Field(description="Whole months from today to the target date.")
    start: str | None = Field(
        description="The value today: latest observation or remaining saved."
    )
    monthly_contribution: str | None = Field(
        description="Investments only: the expected contribution a month used."
    )
    return_percent: str | None = Field(
        description="Investments only: the annual return used."
    )
    return_source: Literal["investment", "default"] | None = Field(
        default=None,
        description="Investments only: the investment's own expected return or "
        "the Entity default.",
    )
    projected: str | None = Field(
        description="Investments only: the projected value on the target date."
    )
    gap: str | None = Field(
        description="Target minus projected value (investments) or minus remaining "
        "saved (goals); negative means ahead by that much."
    )
    needed_monthly: str | None = Field(
        description="Level monthly amount that reaches the target by the date, "
        "rounded up; zero when already enough."
    )
    reached_on: date | None = Field(
        description="Investments only: when the target is reached at the expected "
        "contribution; null if not within 100 years."
    )
    target_today: str | None = Field(
        description="The target in today's dollars at the Entity's inflation rate."
    )


def check_view(check: dict) -> dict:
    """domains.targets.dated_target_check as JSON values (amounts as strings)."""
    return {
        key: value.isoformat()
        if isinstance(value, date)
        else (str(value) if value is not None and not isinstance(value, int) else value)
        for key, value in check.items()
    }
