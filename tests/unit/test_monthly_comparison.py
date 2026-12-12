"""Independently worked, deliberately synthetic monthly comparison examples."""

from accanto.domains.monthly_comparison import (
    actual_metrics,
    breakdown,
    cash_flow,
    compare_category,
    funding_split,
    ratio,
    summary,
    with_estimates,
)


def entry(identity, amount, **extra):
    return {
        "uuid": amount + str(identity),
        "source_id": identity,
        "amount": amount,
        **extra,
    }


def test_missing_identity_is_not_completed_by_unplanned_or_adjustment():
    expected = [
        {"id": "a", "name": "Same", "planned": "100.00"},
        {"id": "b", "name": "Same", "planned": "200.00"},
    ]
    entries = [
        entry("a", "50.00"),
        entry("other", "25.00"),
        entry(None, "10.00", is_adjustment=True),
    ]
    result = compare_category(expected, entries, "source_id", "300.00")
    assert result["recorded"] == "85.00"
    assert result["incomplete"]
    assert result["difference"] is None
    assert result["items"][1]["recorded"] is None
    assert len(result["unplanned"]) == 2
    assert result["adjustments"] == [entries[-1]]
    completed = compare_category(
        expected, [*entries, entry("b", "0.00")], "source_id", "300.00"
    )
    assert not completed["incomplete"]
    assert completed["difference"] == "-215.00"


def test_spending_breakdown_groups_every_entry_once_and_adds_up_to_the_total():
    def spend(subcategory, amount, **extra):
        return {
            "spending_subcategory_id": subcategory,
            "spending_subcategory_name": {"b": "Books", "e": "Eating out"}.get(
                subcategory
            ),
            "amount": amount,
            **extra,
        }

    # A refund nets against its purchase's subcategory; an adjustment is Unassigned.
    entries = [
        spend("b", "18.40"),
        spend(None, "7.05"),
        spend("e", "62.10"),
        spend("b", "-18.40", is_refund=True),
        spend("e", "30.00"),
        spend(None, "-2.50", is_adjustment=True),
    ]
    lines = breakdown(entries, "spending_subcategory_id", "spending_subcategory_name")
    assert [(line["name"], line["recorded"]) for line in lines] == [
        ("Eating out", "92.10"),
        ("Books", "0.00"),
        (None, "4.55"),
    ]
    assert sum(len(line["entries"]) for line in lines) == len(entries)
    recorded = compare_category([], entries, "spending_subcategory_id", "500.00")
    assert recorded["recorded"] == "96.65" and recorded["items"] == []
    assert len(recorded["unplanned"]) == len(entries)

    # Optional estimates sit beside the groups without changing them. An estimated
    # subcategory with no entry joins before Unassigned; estimates need not add up.
    estimated, totals = with_estimates(
        lines,
        [
            {"id": "e", "name": "Eating out", "amount": "80.00"},
            {"id": "h", "name": "Hobbies", "amount": "45.50"},
        ],
        "500.00",
    )
    assert [(x["name"], x["recorded"], x["estimated"]) for x in estimated] == [
        ("Eating out", "92.10", "80.00"),
        ("Books", "0.00", None),
        ("Hobbies", None, "45.50"),
        (None, "4.55", None),
    ]
    assert totals == {"estimated": "125.50", "unestimated": "374.50"}
    _, over = with_estimates(
        lines, [{"id": "e", "name": "Eating out", "amount": "520.00"}], "500.00"
    )
    assert over == {"estimated": "520.00", "unestimated": "-20.00"}
    unchanged, none = with_estimates(lines, [], "500.00")
    assert none == {"estimated": None, "unestimated": None}
    assert [x["estimated"] for x in unchanged] == [None, None, None]


def test_funding_split_adds_up_to_recorded_and_refunds_keep_their_origin():
    entries = [
        {"amount": "120.00", "funding_origin": "income"},
        {"amount": "900.00", "funding_origin": "savings"},
        # A refund of a savings-funded purchase returns to savings.
        {"amount": "-150.00", "funding_origin": "savings", "is_refund": True},
        {"amount": "-5.25", "funding_origin": "income", "is_adjustment": True},
    ]
    assert funding_split(entries) == {
        "income_funded": "114.75",
        "savings_funded": "750.00",
    }
    assert funding_split(entries[:1]) == {
        "income_funded": "120.00",
        "savings_funded": "0.00",
    }
    assert funding_split([]) == {"income_funded": None, "savings_funded": None}


def test_net_saving_and_savings_funded_investing_are_distinct():
    comparisons = {
        category: {"recorded": amount, "incomplete": False}
        for category, amount in (
            ("saving", "500.00"),
            ("investing", "2000.00"),
            ("fixed_cost", "100.00"),
        )
    }
    entries = [
        {"category": "spending", "amount": "1000.00", "funding_origin": "savings"}
    ]
    result = summary(comparisons, entries)
    assert result["net_saving"] == "-500.00"
    entries = [
        {"category": "investing", "amount": "2000.00", "funding_origin": "savings"}
    ]
    result = summary(comparisons, entries)
    assert result["total_investing"] == "2000.00"
    assert result["income_funded_investing"] == "0.00"
    assert result["savings_used"] == "2000.00"


def test_ratio_discloses_distinct_bases_and_unavailable():
    assert (
        ratio("planned", "Fixed costs", "2500.00", "Net income", "4000.00")[
            "percentage"
        ]
        == "62.50"
    )
    assert (
        ratio("planned", "Fixed costs", "2500.00", "Total funding", "5000.00")[
            "percentage"
        ]
        == "50.00"
    )
    assert (
        ratio("actual", "Saving", None, "Net income", "4000.00")["percentage"] is None
    )
    assert ratio("actual", "Saving", "0.00", "Net income", "0.00")["percentage"] is None


def test_incomplete_expected_outflows_withhold_net_saving_but_keep_subtotal():
    comparisons = {
        "saving": {"recorded": "500.00", "incomplete": False},
        "investing": {
            "recorded": None,
            "incomplete": True,
            "items": [{"recorded": None}],
        },
        "fixed_cost": {"recorded": "0.00", "incomplete": False, "items": []},
        "giving": {"recorded": None, "incomplete": True, "items": []},
    }
    result = summary(
        comparisons,
        [{"category": "spending", "amount": "0.00", "funding_origin": "income"}],
    )
    assert result["new_saving"] == "500.00"
    assert result["savings_used"] == "0.00"
    assert result["savings_used_incomplete"]
    assert result["net_saving"] is None
    comparisons["investing"]["items"] = []
    assert (
        summary(comparisons, [{"category": "spending", "amount": "0.00"}])["net_saving"]
        == "500.00"
    )


def test_unknown_spending_withholds_net_saving_even_when_other_outflows_known():
    comparisons = {
        "saving": {"recorded": "500.00", "incomplete": False},
        "investing": {
            "recorded": "1000.00",
            "incomplete": False,
            "items": [{"recorded": "1000.00"}],
        },
        "fixed_cost": {"recorded": "0.00", "incomplete": False, "items": []},
        "giving": {"recorded": "0.00", "incomplete": False, "items": []},
        "spending": {"recorded": None, "incomplete": True},
    }
    entries = [
        {"category": "investing", "amount": "1000.00", "funding_origin": "savings"}
    ]
    unknown = summary(comparisons, entries)
    assert unknown["savings_used"] == "1000.00"
    assert unknown["savings_used_incomplete"]
    assert unknown["net_saving"] is None
    assert (
        ratio("actual", "Net saving", unknown["net_saving"], "net income", "4000.00")[
            "percentage"
        ]
        is None
    )
    comparisons["spending"] = {"recorded": "0.00", "incomplete": False}
    complete = summary(
        comparisons, [*entries, {"category": "spending", "amount": "0.00"}]
    )
    assert not complete["savings_used_incomplete"]
    assert complete["net_saving"] == "-500.00"
    assert (
        ratio("actual", "Net saving", complete["net_saving"], "net income", "4000.00")[
            "percentage"
        ]
        == "-12.50"
    )


def test_cash_flow_counts_what_is_recorded_so_far_and_names_the_gaps():
    def line(identity, name, planned):
        return {"id": identity, "name": name, "planned": planned}

    def spent(category, amount, origin="income", **extra):
        return {
            "category": category,
            "amount": amount,
            "funding_origin": origin,
            **extra,
        }

    entries = {
        "income": [spent("income", "4000.00", source_id="pay")],
        "fixed_cost": [spent("fixed_cost", "1500.00", fixed_cost_id="rent")],
        "spending": [
            spent("spending", "400.00"),
            spent("spending", "200.00", "savings"),
        ],
        "saving": [spent("saving", "700.00", saving_goal_id="trip")],
        "investing": [],
        "giving": [spent("giving", "50.00")],
    }
    expected = {
        "income": [line("pay", "Salary", "4000.00")],
        "fixed_cost": [
            line("rent", "Rent", "1500.00"),
            line("ins", "Insurance", "90.00"),
        ],
        "spending": [],
        "saving": [line("trip", "Trip", "700.00")],
        "investing": [line("brk", "Brokerage", "300.00")],
        "giving": [],
    }
    keys = {
        "income": "source_id",
        "fixed_cost": "fixed_cost_id",
        "spending": "spending_subcategory_id",
        "saving": "saving_goal_id",
        "investing": "investment_id",
        "giving": "giving_recipient_id",
    }
    comparisons = {
        category: compare_category(expected[category], rows, keys[category], "0.00")
        for category, rows in entries.items()
    }
    amounts = summary(comparisons, [e for rows in entries.values() for e in rows])
    flow = cash_flow(comparisons, amounts)
    # Out so far: 1500 + 600 + 700 + 50; investing stays unknown, not zero.
    assert flow["outflows"]["investing"] is None
    assert flow["total_out"] == "2850.00"
    assert flow["net"] == "1150.00"
    assert flow["savings_funded"] == "200.00"
    assert flow["net_without_savings_funded"] == "1350.00"
    # Built: 700 saved + nothing recorded invested - 200 spent from savings.
    assert flow["built"] == "500.00"
    assert flow["incomplete"]
    assert flow["missing"] == [
        {"category": "fixed_cost", "id": "ins", "name": "Insurance"},
        {"category": "investing", "id": "brk", "name": "Brokerage"},
    ]

    metrics = {m["numerator_label"]: m for m in actual_metrics(comparisons, amounts)}
    assert metrics["All fixed costs"]["missing"] == [flow["missing"][0]]
    assert metrics["All investment contributions"]["missing"] == [flow["missing"][1]]
    # Net saving waits on the planned investing and fixed lines, not on giving.
    assert metrics["Net saving"]["missing"] == flow["missing"]
    assert metrics["New saving"]["percentage"] == "17.50"
    assert metrics["New saving"]["missing"] == []


def test_cash_flow_without_income_has_no_net_and_names_the_empty_category():
    comparisons = {
        category: compare_category([], [], None, "0.00")
        for category in ("income", "fixed_cost", "spending", "saving", "investing")
    }
    comparisons["giving"] = compare_category(
        [], [{"category": "giving", "amount": "25.00"}], None, "0.00"
    )
    flow = cash_flow(comparisons, summary(comparisons, []))
    assert flow["net"] is None
    assert flow["net_without_savings_funded"] is None
    assert flow["total_out"] == "25.00"
    assert flow["built"] is None
    assert {"category": "income", "id": None, "name": None} in flow["missing"]
    assert not any(gap["category"] == "giving" for gap in flow["missing"])
