"""Reply charts: the closed chart shape and the show_chart arguments.

The server builds every chart, but the shape is still the boundary the stored
reply and the client rely on, so hostile or malformed specs must not validate.
"""

import pytest
from pydantic import ValidationError

from accanto.dtos import tools as t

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
