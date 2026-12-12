"""Pure identity comparisons and transparent same-period financial metrics."""

from decimal import ROUND_HALF_EVEN, Decimal

ZERO = Decimal("0.00")
OUTFLOWS = {"spending", "fixed_cost", "investing", "giving"}


def total(entries):
    return sum((Decimal(e["amount"]) for e in entries), ZERO)


def compare_category(expected, entries, identity_key, planned):
    """Unplanned amounts count once without filling missing expected identities."""
    identities = {line["id"] for line in expected}
    items = []
    for line in expected:
        matches = [e for e in entries if e.get(identity_key) == line["id"]]
        recorded = total(matches) if matches else None
        items.append(
            {
                **line,
                "recorded": recorded,
                "difference": None
                if recorded is None
                else recorded - Decimal(line["planned"]),
                "entries": matches,
            }
        )
    incomplete = not entries or any(line["recorded"] is None for line in items)
    recorded = total(entries) if entries else None
    return {
        "planned": planned,
        "recorded": str(recorded) if recorded is not None else None,
        "incomplete": incomplete,
        "difference": str(recorded - Decimal(planned))
        if recorded is not None and not incomplete and planned is not None
        else None,
        "items": items,
        "unplanned": [
            e
            for e in entries
            if identity_key is not None and e.get(identity_key) not in identities
        ],
        "adjustments": [e for e in entries if e.get("is_adjustment")],
    }


def funding_split(entries):
    """Recorded outflows split by Funding origin: from income and from savings.

    Each entry has exactly one origin, and a refund keeps its purchase's, so the
    parts add up to the recorded total. Both are None, like recorded, with no entry.
    """
    if not entries:
        return {"income_funded": None, "savings_funded": None}
    savings = total([e for e in entries if e.get("funding_origin") == "savings"])
    return {
        "income_funded": str(total(entries) - savings),
        "savings_funded": str(savings),
    }


def breakdown(entries, identity_key, name_key):
    """Recorded entries grouped by assignment, with no planned amounts.

    Every entry falls in exactly one group (Unassigned has id None), so the groups
    add up to the category's recorded total. Largest first; Unassigned last.
    """
    groups: dict = {}
    for entry in entries:
        identity = entry.get(identity_key)
        group = groups.setdefault(
            identity,
            {"id": identity, "name": entry.get(name_key), "entries": []},
        )
        group["entries"].append(entry)
    lines = [
        {**group, "recorded": str(total(group["entries"]))} for group in groups.values()
    ]
    return sorted(
        lines, key=lambda line: (line["id"] is None, -Decimal(line["recorded"]))
    )


def with_estimates(lines, estimates, planned):
    """Put a Plan's optional Spending estimates beside the recorded breakdown.

    estimates are {"id", "name", "amount"}. Each breakdown line gains `estimated`
    (None when its subcategory has none); an estimated subcategory with no entry
    joins as a line whose recorded is None, so recorded lines still add up to the
    category total. Estimates need not add up to planned: `unestimated` is planned
    minus their sum, negative when they exceed it, and None without estimates.
    """
    amounts = {line["id"]: line for line in estimates}
    result = [
        {**line, "estimated": amounts[line["id"]]["amount"]}
        if line["id"] in amounts
        else {**line, "estimated": None}
        for line in lines
    ]
    shown = {line["id"] for line in lines}
    waiting = [
        {
            "id": line["id"],
            "name": line["name"],
            "entries": [],
            "recorded": None,
            "estimated": line["amount"],
        }
        for line in estimates
        if line["id"] not in shown
    ]
    # Estimated lines with nothing recorded go before Unassigned, which stays last.
    split = len(result) - (1 if result and result[-1]["id"] is None else 0)
    result[split:split] = waiting
    estimated = sum((Decimal(line["amount"]) for line in estimates), ZERO)
    return result, {
        "estimated": str(estimated) if estimates else None,
        "unestimated": str(Decimal(planned) - estimated) if estimates else None,
    }


def summary(comparisons, entries):
    def known(category):
        value = comparisons[category]
        return Decimal(value["recorded"]) if not value["incomplete"] else None

    saving = known("saving")
    outflows = [e for e in entries if e["category"] in OUTFLOWS]
    used = (
        total([e for e in outflows if e.get("funding_origin") == "savings"])
        if outflows
        else None
    )
    missing_outflows = comparisons.get("spending", {}).get("incomplete", False) or any(
        item["recorded"] is None
        for category in ("fixed_cost", "investing", "giving")
        for item in comparisons.get(category, {}).get("items", [])
    )
    result = {
        "new_saving": saving,
        "savings_used": used,
        "net_saving": saving - used
        if saving is not None and used is not None and not missing_outflows
        else None,
        "total_investing": known("investing"),
    }
    for category in ("fixed_cost", "investing"):
        result[f"income_funded_{category}"] = (
            total(
                [
                    e
                    for e in entries
                    if e["category"] == category
                    and e.get("funding_origin") != "savings"
                ]
            )
            if known(category) is not None
            else None
        )
    return {
        **{
            key: str(value) if value is not None else None
            for key, value in result.items()
        },
        "savings_used_incomplete": missing_outflows or not outflows,
    }


CATEGORIES = ("income", "fixed_cost", "spending", "saving", "investing", "giving")


def missing_lines(comparisons, categories):
    """What keeps these categories unknown: each planned line with no entry, and a
    category with no entry and no planned line as one gap whose id and name are None."""
    gaps = []
    for category in categories:
        value = comparisons[category]
        lines = [
            {"category": category, "id": item["id"], "name": item["name"]}
            for item in value.get("items", [])
            if item["recorded"] is None
        ]
        if not lines and value["recorded"] is None:
            lines = [{"category": category, "id": None, "name": None}]
        gaps += lines
    return gaps


def cash_flow(comparisons, amounts):
    """Recorded net cash flow and Built this month, from what is recorded so far.

    An unknown category stays None, never zero; `incomplete` and `missing` say what
    is still unknown, so the figures read as recorded so far until it is empty.
    """

    def recorded(category):
        value = comparisons[category]["recorded"]
        return None if value is None else Decimal(value)

    income = recorded("income")
    outflows = {category: recorded(category) for category in CATEGORIES[1:]}
    known = [amount for amount in outflows.values() if amount is not None]
    out = sum(known, ZERO) if known else None
    used = Decimal(amounts["savings_used"] or ZERO)
    net = None if income is None else income - (out or ZERO)
    built = (
        None
        if outflows["saving"] is None and outflows["investing"] is None
        else (outflows["saving"] or ZERO) + (outflows["investing"] or ZERO) - used
    )

    def text(value):
        return None if value is None else str(value)

    return {
        "income": text(income),
        "outflows": {category: text(value) for category, value in outflows.items()},
        "total_out": text(out),
        "net": text(net),
        "savings_funded": amounts["savings_used"],
        "net_without_savings_funded": text(None if net is None else net + used),
        "built": text(built),
        "incomplete": any(comparisons[c]["incomplete"] for c in CATEGORIES),
        "missing": missing_lines(comparisons, CATEGORIES),
    }


def ratio(
    basis,
    numerator_label,
    numerator,
    denominator_label,
    denominator,
    components=None,
    missing=(),
):
    reason = (
        "Required amount is unknown or incomplete."
        if numerator is None or denominator is None
        else "Denominator is zero."
        if Decimal(denominator) == 0
        else None
    )
    return {
        "key": f"{basis}:{numerator_label}:{denominator_label}",
        "basis": basis,
        "label": f"{numerator_label} ÷ {basis} {denominator_label}",
        "numerator_label": numerator_label,
        "denominator_label": denominator_label,
        "numerator": numerator,
        "denominator": denominator,
        "percentage": str(
            (Decimal(numerator) / Decimal(denominator) * 100).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_EVEN
            )
        )
        if reason is None
        else None,
        "unavailable_reason": reason,
        "components": components or [],
        # The lines with no entry that make a required amount unknown.
        "missing": list(missing) if numerator is None or denominator is None else [],
    }


def planned_metrics(plan):
    income = plan["income"]
    funding = plan["funding_total"]
    components = [
        {"name": "Planned net income", "amount": income},
        *[
            {
                "name": f"Selected savings: {line['account_name']}",
                "amount": line["amount"],
            }
            for line in plan["savings_funding"]
        ],
    ]
    metrics = []
    for name, numerator in (
        ("All fixed costs", plan["fixed_cost_total"]),
        ("New saving", plan["saving_total"]),
        ("All investment contributions", plan["investing_total"]),
    ):
        metrics.append(
            ratio(
                "planned",
                name,
                numerator,
                "net income",
                income,
                [{"name": "Planned net income", "amount": income}],
            )
        )
        metrics.append(
            ratio("planned", name, numerator, "total funding", funding, components)
        )
    return metrics


def actual_metrics(comparisons, amounts):
    income = (
        comparisons["income"]["recorded"]
        if not comparisons["income"]["incomplete"]
        else None
    )
    fixed = (
        comparisons["fixed_cost"]["recorded"]
        if not comparisons["fixed_cost"]["incomplete"]
        else None
    )

    def gaps(*categories):
        return missing_lines(comparisons, ("income", *categories))

    # Net saving waits on every outflow's planned lines, but on an unplanned
    # category only when it is guilt-free spending (see summary).
    net_saving_gaps = gaps("saving", "spending") + [
        gap
        for gap in missing_lines(comparisons, ("fixed_cost", "investing", "giving"))
        if gap["id"] is not None
    ]
    return [
        ratio(
            "actual",
            label,
            amount,
            "net income",
            income,
            [{"name": "Recorded same-month net income", "amount": income}],
            missing,
        )
        for label, amount, missing in (
            ("All fixed costs", fixed, gaps("fixed_cost")),
            (
                "Income-funded fixed costs",
                amounts["income_funded_fixed_cost"],
                gaps("fixed_cost"),
            ),
            ("New saving", amounts["new_saving"], gaps("saving")),
            ("Net saving", amounts["net_saving"], net_saving_gaps),
            (
                "All investment contributions",
                amounts["total_investing"],
                gaps("investing"),
            ),
            (
                "Income-funded investment contributions",
                amounts["income_funded_investing"],
                gaps("investing"),
            ),
        )
    ]
