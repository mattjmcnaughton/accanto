"""Pure Transactions inbox rules and the YNAB mapping, on synthetic values."""

from datetime import date
from decimal import Decimal

import pytest

from accanto.domains.inbox import (
    Completion,
    InboxRejectionError,
    StagedFacts,
    command_for,
    lookup_name,
    split_amounts,
    synced_status,
    transition,
    validate_shape,
)
from accanto.integrations.ynab import SourceError, cents, staged_inputs
from tests.fakes import ynab_server as y

GOAL = "11111111-1111-4111-8111-111111111111"
LINE = "22222222-2222-4222-8222-222222222222"


@pytest.mark.parametrize(
    ("milliunits", "expected"),
    [(12340, "12.34"), (-12340, "-12.34"), (0, "0.00"), (-1240180, "-1240.18")],
)
def test_milliunits_become_exact_cents(milliunits, expected):
    assert cents(milliunits) == Decimal(expected)
    assert str(cents(milliunits)) == expected


@pytest.mark.parametrize("milliunits", [12345, -1, 999])
def test_partial_cents_are_rejected_not_rounded(milliunits):
    with pytest.raises(SourceError) as error:
        cents(milliunits)
    assert error.value.code == "partial_cents"


def test_ynab_mapping_splits_lines_and_derives_kind():
    fake = y.FakeYnab()
    accounts = {a["id"]: a for a in fake.accounts}
    inputs = {
        i.source_ref: i
        for i in staged_inputs([tx for _, tx in fake.transactions.values()], accounts)
    }
    lines = [i for i in inputs.values() if i.parent_ref == "tx-split-0001"]
    assert sorted(str(i.amount) for i in lines) == ["-150.40", "-30.00", "-32.00"]
    assert sum(i.amount for i in lines) == Decimal("-212.40")
    assert "tx-split-0001" not in inputs  # the parent itself is not staged
    charity = inputs["tx-split-0001:sub-0003"]
    assert charity.payee == "Sample Warehouse Club"
    assert charity.memo == "Register round-up"
    assert charity.source_category == (y.CATEGORY["Charity"], "Charity")
    assert inputs["tx-0007"].kind == "transfer_on_budget"
    assert inputs["tx-0008"].kind == "card_payment"
    assert inputs["tx-0009"].kind == "transfer_tracking"
    assert inputs["tx-0001"].kind == "ordinary"
    assert inputs["tx-0006"].amount == Decimal("3100.00")
    bistro = inputs["tx-0011"]
    assert (bistro.approved, bistro.cleared) == (False, False)


OUT = StagedFacts(date(2026, 11, 6), Decimal("-640.00"), "Sample Plumbing Co", None)
IN = StagedFacts(date(2026, 11, 9), Decimal("48.00"), "Example Outfitters", "Return")
TRIP = "7e7c1b0a-5d1f-4c1e-9c44-2a1d6f3b9a10"


def test_proposed_tags_reach_the_command_but_never_a_refund_or_skip():
    giving = command_for(
        OUT, Completion(category="giving", assignment="unassigned", tag_ids=(TRIP,))
    )
    assert giving.kind == "giving" and giving.fields["tag_ids"] == [TRIP]
    for completion in (
        Completion(refund_of=GOAL, tag_ids=(TRIP,)),
        Completion(skip=True, tag_ids=(TRIP,)),
    ):
        with pytest.raises(InboxRejectionError, match="refund|skip"):
            command_for(IN, completion)


def test_outflow_with_savings_funding_maps_to_entry_command():
    command = command_for(OUT, Completion(category="spending", funding=GOAL))
    assert command.kind == "entry"
    assert command.fields == {
        "date": "2026-11-06",
        "amount": "640.00",
        "note": "Sample Plumbing Co",
        "category": "spending",
        "funding_goal_id": GOAL,
        "spending_subcategory_id": None,
    }


def test_spending_assignment_is_an_optional_spending_subcategory():
    def chosen(assignment):
        completion = Completion(category="spending", assignment=assignment)
        return command_for(OUT, completion).fields["spending_subcategory_id"]

    assert chosen(LINE) == LINE
    assert chosen("unassigned") is None
    assert chosen(None) is None


def test_each_category_maps_to_its_existing_command():
    assert (
        command_for(IN, Completion(category="income", assignment=LINE)).fields[
            "source_id"
        ]
        == LINE
    )
    giving = command_for(OUT, Completion(category="giving", assignment="unassigned"))
    assert (giving.kind, giving.fields["giving_recipient_id"]) == ("giving", None)
    invest = command_for(OUT, Completion(category="investing", assignment=LINE))
    assert (invest.kind, invest.fields["investment_id"]) == ("investment", LINE)
    assert invest.fields["funding_goal_id"] is None
    saving = command_for(OUT, Completion(category="saving", assignment=GOAL))
    assert saving.fields["saving_goal_id"] == GOAL
    assert "funding_goal_id" not in saving.fields
    refund = command_for(IN, Completion(refund_of=LINE))
    assert refund.kind == "refund"
    assert refund.fields == {
        "date": "2026-11-09",
        "amount": "48.00",
        "note": "Example Outfitters · Return",
        "purchase_id": LINE,
    }
    # The owner's date replaces the source's, for refunds as for entries.
    moved = Completion(refund_of=LINE, financial_date=date(2026, 12, 1))
    assert command_for(IN, moved).fields["date"] == "2026-12-01"


@pytest.mark.parametrize(
    ("facts", "completion", "code"),
    [
        (IN, Completion(category="spending"), "needs_refund_link"),
        (OUT, Completion(category="income", assignment=LINE), "outflow_income"),
        (OUT, Completion(category="fixed_cost"), "needs_choice"),
        (OUT, Completion(), "needs_choice"),
        (OUT, Completion(refund_of=LINE), "outflow_refund"),
        (OUT, Completion(skip=True), "skip_proposed"),
    ],
)
def test_incomplete_or_contradictory_completions_are_rejected(facts, completion, code):
    with pytest.raises(InboxRejectionError) as error:
        command_for(facts, completion)
    assert error.value.code == code


@pytest.mark.parametrize(
    "completion",
    [
        Completion(skip=True, category="spending"),
        Completion(skip=True, financial_date=date(2026, 12, 1)),
        Completion(refund_of=LINE, category="spending"),
        Completion(assignment=LINE),
        Completion(category="saving", assignment="unassigned"),
        Completion(category="income", funding=GOAL),
        Completion(category="other"),
    ],
)
def test_impossible_shapes_are_rejected(completion):
    with pytest.raises(InboxRejectionError):
        validate_shape(completion)


def test_status_transitions():
    assert transition("waiting", "record") == "recorded"
    assert transition("skipped", "unskip") == "waiting"
    assert transition("recorded", "undo") == "waiting"
    assert transition("conflict", "delete") == "removed"
    for status, action in [
        ("recorded", "record"),
        ("skipped", "record"),
        ("waiting", "undo"),
    ]:
        with pytest.raises(InboxRejectionError):
            transition(status, action)


def test_source_changes_flag_recorded_items_and_never_unrecord_them():
    assert synced_status("recorded", deleted=True, changed=False) == "conflict"
    assert synced_status("recorded", deleted=False, changed=True) == "conflict"
    assert synced_status("recorded", deleted=False, changed=False) == "recorded"
    assert synced_status("waiting", deleted=True, changed=False) == "removed"
    assert synced_status("skipped", deleted=False, changed=True) == "skipped"
    # A split original waits whole again when its amount changes in the source.
    assert synced_status("split", deleted=False, changed=True) == "waiting"
    assert synced_status("split", deleted=False, changed=False) == "split"
    assert synced_status("split", deleted=True, changed=False) == "removed"


def test_split_lines_take_the_item_sign_and_add_up_exactly():
    assert split_amounts(Decimal("-100.01"), [Decimal("40.00"), Decimal("60.01")]) == [
        Decimal("-40.00"),
        Decimal("-60.01"),
    ]
    assert split_amounts(Decimal("25.00"), [Decimal("5.00"), Decimal("20.00")]) == [
        Decimal("5.00"),
        Decimal("20.00"),
    ]
    assert transition("waiting", "split") == "split"
    assert transition("split", "unsplit") == "waiting"


@pytest.mark.parametrize(
    "amounts",
    [
        ["100.00"],  # one line is not a split
        ["40.00", "60.00", "0.01"],  # a cent over
        ["40.00", "59.99"],  # a cent short
        ["-40.00", "140.00"],  # sizes are positive
        ["0.00", "100.00"],
        ["40.005", "59.995"],  # partial cents add up but are not cents
        ["5.00"] * 21,  # too many lines (even though they would not add up)
    ],
)
def test_split_rejects_lines_that_are_not_an_exact_partition(amounts):
    with pytest.raises(InboxRejectionError) as error:
        split_amounts(Decimal("-100.00"), [Decimal(a) for a in amounts])
    assert error.value.code == "invalid_split"


@pytest.mark.parametrize(
    ("payee", "name"),
    [
        ("SQ *BLUE HERON 0412", "BLUE HERON"),
        ("TST* Sample Bakery #22", "Sample Bakery"),
        ("PAYPAL *EXAMPLESTORE", "EXAMPLESTORE"),
        ("7-ELEVEN 34567", "7-ELEVEN"),
        ("Example Cafe, LLC", "Example Cafe LLC"),
        # A star that is not a processor prefix is part of the name.
        ("STAR*LIGHT CINEMA", "STAR LIGHT CINEMA"),
        # Person-to-person, transfers, accounts and references never leave.
        ("Zelle payment to Jordan", None),
        ("Venmo Sample Person", None),
        ("Transfer to Savings", None),
        ("ACH DEBIT 123456789", None),
        ("POS A1B2C3D4", None),
        ("POS DEBIT Sample Hardware", "Sample Hardware"),
        ("someone@example.test", None),
        ("#4411 22", None),
    ],
)
def test_lookup_name_keeps_only_a_merchant_name(payee, name):
    assert lookup_name(payee, Decimal("-12.00"), "ordinary") == name


def test_lookup_name_refuses_inflows_and_transfers():
    # An inflow's payer may be a person or an employer; a transfer is the owner's.
    assert lookup_name("Sample Grocer", Decimal("12.00"), "ordinary") is None
    assert lookup_name("Sample Grocer", Decimal("0"), "ordinary") is None
    assert lookup_name("Sample Grocer", Decimal("-12.00"), "card_payment") is None
    assert lookup_name("Sample Grocer", Decimal("-0.01"), "ordinary") == "Sample Grocer"
