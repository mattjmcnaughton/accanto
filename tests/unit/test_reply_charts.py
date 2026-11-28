"""Reply charts: the closed chart shape and the show_chart arguments.

The server builds every chart, but the shape is still the boundary the stored
reply and the client rely on, so hostile or malformed specs must not validate.
"""

import asyncio
from decimal import Decimal

import pytest
from pydantic import ValidationError

from accanto.domains import projections
from accanto.dtos import tools as t
from accanto.services.tools import _controlled_chart, show_chart

FLAT = {
    "operation": "growth",
    "start": "0.00",
    "monthly_contribution": "100.00",
    "months": 24,
    "annual_return_percent": "0",
    "basis": "real",
}
SCENARIO = {"name": "100 a month", "growth": FLAT}

GOOD = {
    "kind": "line",
    "title": "Synthetic chart",
    "unit": "Per month",
    "source": "summarize_activity",
    "points": ["Sep 2026", "Oct 2026"],
    "series": [
        {
            "key": "spending",
            "name": "Guilt-free",
            "color": "free",
            "values": ["120.00", None],
        }
    ],
}


def test_a_well_formed_chart_validates_and_keeps_unknowns():
    chart = t.Chart.model_validate(GOOD)

    assert chart.series[0].values == ["120.00", None]


@pytest.mark.parametrize(
    "change",
    [
        # An extra field, such as an event handler or raw HTML, is refused.
        {"onload": "alert(1)"},
        {"html": "<script>alert(1)</script>"},
        # Colors are palette names, never CSS that could load a URL.
        {
            "series": [
                {
                    **GOOD["series"][0],
                    "color": "red;background:url(https://example.invalid/p)",
                }
            ]
        },
        {"series": [{**GOOD["series"][0], "style": "position:fixed"}]},
        # Values are decimal strings: no floats, exponents, NaN or script.
        {"series": [{**GOOD["series"][0], "values": [120.5, None]}]},
        {"series": [{**GOOD["series"][0], "values": ["1e9", None]}]},
        {"series": [{**GOOD["series"][0], "values": ["NaN", None]}]},
        {"series": [{**GOOD["series"][0], "values": ["javascript:alert(1)", None]}]},
        # Keys are slugs; series and points are bounded and aligned.
        {"series": [{**GOOD["series"][0], "key": "<b>x</b>"}]},
        {"series": [{**GOOD["series"][0], "values": ["1.00"]}]},
        {"series": [{**GOOD["series"][0], "key": f"s{i}"} for i in range(9)]},
        {"series": [GOOD["series"][0], GOOD["series"][0]]},
        {
            "points": ["x"] * 241,
            "series": [{**GOOD["series"][0], "values": [None] * 241}],
        },
        {"title": "x" * 81},
        {"marker": 2},
        {"version": 2},
        {"kind": "pie"},
    ],
)
def test_hostile_or_malformed_charts_are_rejected(change):
    with pytest.raises(ValidationError):
        t.Chart.model_validate({**GOOD, **change})


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"source": "spending_by_month"}, "needs start and end"),
        (
            {"source": "spending_by_month", "start": "2024-01-01", "end": "2026-01-01"},
            "at most 24 months",
        ),
        (
            {
                "source": "plan_vs_recorded",
                "start": "2025-11-01",
                "end": "2026-10-01",
                "category": "spending",
            },
            None,
        ),
        (
            {
                "source": "plan_vs_recorded",
                "start": "2025-10-01",
                "end": "2026-10-01",
                "category": "spending",
            },
            "at most 12 months",
        ),
        (
            {"source": "plan_vs_recorded", "start": "2026-01-01", "end": "2026-03-01"},
            "needs a category",
        ),
        ({"source": "growth"}, "needs the growth"),
        (
            {"source": "growth", "growth": FLAT, "scenarios": [SCENARIO] * 2},
            "needs the growth",
        ),
        ({"source": "growth", "scenarios": [SCENARIO]}, "at least 2"),
        ({"source": "growth", "scenarios": [SCENARIO] * 2}, "names must be unique"),
        (
            {"source": "spending_by_month", "start": "2026-01-15", "end": "2026-03-01"},
            "first calendar day",
        ),
    ],
)
def test_chart_arguments_are_bounded(arguments, message):
    if message is None:
        t.ChartInput.model_validate({"title": "Synthetic", **arguments})
        return
    with pytest.raises(ValidationError, match=message):
        t.ChartInput.model_validate({"title": "Synthetic", **arguments})


def test_scenarios_share_years_and_a_shorter_one_ends_in_a_gap():
    # 300.00 a month at 0% reaches the shared 3,000.00 target in month 10, so
    # it stops in year 1; 100.00 a month runs its 24 months. Year 2 of the
    # shorter run is unknown, never repeated or zero.
    arguments = t.ChartInput.model_validate(
        {
            "source": "growth",
            "title": "Synthetic what-ifs",
            "scenarios": [
                {"name": "100 a month", "growth": {**FLAT, "target": "3000"}},
                {
                    "name": "300 a month",
                    "growth": {
                        **FLAT,
                        "monthly_contribution": "300.00",
                        "months": None,
                        "target": "3000.00",
                    },
                },
            ],
        }
    )

    chart = asyncio.run(show_chart(None, None, arguments, None))

    assert chart.points == ["Year 1", "Year 2"]
    assert [(s.name, s.values) for s in chart.series] == [
        ("100 a month", ["1200.00", "2400.00"]),
        ("300 a month", ["3000.00", None]),
        ("Target", ["3000.00", "3000.00"]),
    ]


# Chart controls -------------------------------------------------------------

CONTROL = {
    "key": "years",
    "label": "Years",
    "value": "2",
    "min": "1",
    "max": "100",
    "step": "1",
    "slider_max": "50",
}


@pytest.mark.parametrize(
    "change",
    [
        # Only the six known assumptions; never a key the model or a note names.
        {"numbers": [{**CONTROL, "key": "payee"}]},
        {"numbers": [{**CONTROL, "onchange": "alert(1)"}]},
        {"numbers": [{**CONTROL, "label": "x" * 41}]},
        {"numbers": [{**CONTROL, "max": "1e9"}]},
        {"numbers": [CONTROL, CONTROL]},
        {"investment_ids": ["../../entities"]},
        {"basis": "both"},
    ],
)
def test_hostile_chart_controls_are_rejected(change):
    controls = {"basis": "real", "numbers": [CONTROL], **change}
    with pytest.raises(ValidationError):
        t.Chart.model_validate({**GOOD, "controls": controls})


@pytest.mark.parametrize(
    ("value", "low", "high", "step", "kept"),
    [
        ("250", "1", "100", "1", "100"),  # above the max
        ("-5", "0", "1000000", "0.01", "0"),  # below the min
        ("6.125", "-50", "50", "0.01", "6.12"),  # half-even down
        ("6.135", "-50", "50", "0.01", "6.14"),  # half-even up
    ],
)
def test_control_values_stay_within_range_and_step(value, low, high, step, kept):
    got = projections.within(Decimal(value), Decimal(low), Decimal(high), Decimal(step))
    assert got == Decimal(kept)


def test_steps_count_from_the_minimum_not_zero():
    # From a min of 0.5 in steps of 1, 2.0 is 1.5 steps: half-even to 2 steps,
    # so 2.5. Counted from zero it would stay 2.
    got = projections.within(
        Decimal("2.0"), Decimal("0.5"), Decimal("10"), Decimal("1")
    )
    assert got == Decimal("2.5")


def test_a_controlled_chart_shows_todays_dollars_and_marks_the_target_year():
    # 1,000.00 plus 100.00 a month at 0% is 2,200.00 after year 1 and 3,400.00
    # after year 2. At 10% inflation those are 2,200 / 1.1 = 2,000.00 and
    # 3,400 / 1.21 = 2,809.92 in today's dollars; contributions 1,200 / 1.1 =
    # 1,090.91 and 2,400 / 1.21 = 1,983.47. The 2,000.00 target is reached in
    # year 1 in today's dollars (point 0).
    values = {
        "start": Decimal("1000.00"),
        "monthly_contribution": Decimal("100.00"),
        "annual_return_percent": Decimal("0"),
        "years": Decimal("2"),
        "inflation_percent": Decimal("10"),
        "target": Decimal("2000.00"),
    }

    chart = _controlled_chart("Synthetic", "nominal", values)

    assert chart.unit == "Today's dollars"
    assert [(s.key, s.values) for s in chart.series] == [
        ("balance", ["2000.00", "2809.92"]),
        ("contributed", ["1090.91", "1983.47"]),
        ("target", ["2000.00", "2000.00"]),
    ]
    assert chart.marker == 0
    assert chart.controls is not None
    assert [c.key for c in chart.controls.numbers] == list(values)


def test_a_growth_chart_from_show_chart_carries_its_controls():
    arguments = t.ChartInput.model_validate(
        {"source": "growth", "title": "Synthetic growth", "growth": FLAT}
    )

    chart = asyncio.run(show_chart(None, None, arguments, None))

    assert chart.controls is not None
    # A real return is after inflation already, so there is no inflation control.
    assert {c.key: c.value for c in chart.controls.numbers} == {
        "start": "0.00",
        "monthly_contribution": "100.00",
        "annual_return_percent": "0.00",
        "years": "2",
        "target": None,
    }
