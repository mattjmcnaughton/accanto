"""Wish list ranking rules (TDD 31). Every name is synthetic."""

import pytest

from accanto.domains.wish_list import (
    WishListRejectionError,
    group_ranks,
    move_in_group,
    move_overall,
)

ORDER = ["field", "bike", "espresso", "dive", "knife", "chrono", "headphones"]
GROUP = {
    "field": "watches",
    "bike": None,
    "espresso": "kitchen",
    "dive": "watches",
    "knife": "kitchen",
    "chrono": "watches",
    "headphones": None,
}


def test_moving_overall_shifts_only_the_items_between():
    assert move_overall(ORDER, "chrono", 2) == [
        "field",
        "chrono",
        "bike",
        "espresso",
        "dive",
        "knife",
        "headphones",
    ]


def test_moving_within_a_group_trades_overall_places_with_the_passed_item():
    # Like a recruit who becomes the second quarterback: Chronograph passes Dive
    # watch and takes its #4 overall; items outside Watches keep their places.
    moved = move_in_group(ORDER, GROUP, "chrono", 2)
    assert moved == [
        "field",
        "bike",
        "espresso",
        "chrono",
        "knife",
        "dive",
        "headphones",
    ]
    assert group_ranks(moved, GROUP)["chrono"] == 2
    # Jumping to the top of the group takes the group's best overall slot.
    top = move_in_group(ORDER, GROUP, "chrono", 1)
    assert top[:4] == ["chrono", "bike", "espresso", "field"]
    assert [top[n] for n in (1, 2, 4, 6)] == ["bike", "espresso", "knife", "headphones"]


def test_ungrouped_items_rank_among_themselves():
    assert move_in_group(ORDER, GROUP, "headphones", 1)[1] == "headphones"
    assert group_ranks(ORDER, GROUP) == {
        "field": 1,
        "bike": 1,
        "espresso": 1,
        "dive": 2,
        "knife": 2,
        "chrono": 3,
        "headphones": 2,
    }


@pytest.mark.parametrize("rank", [0, 4])
def test_a_rank_outside_the_group_is_refused(rank):
    with pytest.raises(WishListRejectionError):
        move_in_group(ORDER, GROUP, "dive", rank)
