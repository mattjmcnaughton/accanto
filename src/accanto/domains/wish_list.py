"""Pure Wish list rules (TDD 31): names, notes and the two rankings.

A Wish list item is something wanted but not committed to; it holds no money.
Open items share one Overall rank. A group's order is that same rank filtered
to the group, so the Group rank is never stored and cannot contradict it.
"""

from collections.abc import Hashable, Mapping
from datetime import date

MAX_NAME = 120
MAX_NOTE = 500
MAX_REFLECTION = 4000


class WishListRejectionError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def clean_name(value: str, what: str) -> str:
    """Trim and collapse whitespace; group names compare ignoring case elsewhere."""
    name = " ".join(value.split())
    if not name:
        raise WishListRejectionError("invalid_wish_list", f"Name the {what}.")
    if len(name) > MAX_NAME:
        raise WishListRejectionError(
            "invalid_wish_list", f"Use at most {MAX_NAME} characters for a {what} name."
        )
    return name


def clean_note(value: str | None) -> str | None:
    note = (value or "").strip()
    if len(note) > MAX_NOTE:
        raise WishListRejectionError(
            "invalid_wish_list", f"Use at most {MAX_NOTE} characters for a note."
        )
    return note or None


def purchase_date(value: date, today: date) -> date:
    """The day the owner says an item was bought: today or earlier."""
    if value > today:
        raise WishListRejectionError(
            "invalid_wish_list", "A purchase date cannot be in the future."
        )
    return value


def clean_reflection(value: str) -> str:
    body = value.strip()
    if not body:
        raise WishListRejectionError("invalid_wish_list", "Write the reflection.")
    if len(body) > MAX_REFLECTION:
        raise WishListRejectionError(
            "invalid_wish_list",
            f"Use at most {MAX_REFLECTION} characters for a reflection.",
        )
    return body


def _check_rank(rank: int, count: int) -> None:
    if not 1 <= rank <= count:
        raise WishListRejectionError(
            "invalid_wish_list_rank", f"Choose a rank from 1 to {count}."
        )


def move_overall[T: Hashable](order: list[T], item: T, rank: int) -> list[T]:
    """The Overall rank after moving item to rank (1 is most wanted)."""
    _check_rank(rank, len(order))
    rest = [other for other in order if other != item]
    return [*rest[: rank - 1], item, *rest[rank - 1 :]]


def move_in_group[T: Hashable, G](
    order: list[T], group_of: Mapping[T, G | None], item: T, rank: int
) -> list[T]:
    """The Overall rank after moving item to rank within its own group.

    The group's items trade the overall positions they already hold, so every
    item outside the group keeps its place. Passing the group's second item
    takes at least the overall position that item held.
    """
    group = group_of[item]
    slots = [n for n, other in enumerate(order) if group_of[other] == group]
    members = [order[n] for n in slots]
    reordered = move_overall(members, item, rank)
    result = list(order)
    for slot, member in zip(slots, reordered, strict=True):
        result[slot] = member
    return result


def group_ranks[T: Hashable, G](
    order: list[T], group_of: Mapping[T, G | None]
) -> dict[T, int]:
    """Each open item's position among its group's items, from the Overall rank."""
    seen: dict[G | None, int] = {}
    ranks: dict[T, int] = {}
    for item in order:
        group = group_of[item]
        seen[group] = seen.get(group, 0) + 1
        ranks[item] = seen[group]
    return ranks
