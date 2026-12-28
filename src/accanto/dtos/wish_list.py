"""Wish list contracts (TDD 31). Items hold no money; Promotion creates a goal."""

from datetime import date
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from accanto.domains.monthly import money
from accanto.dtos.monthly import Input
from accanto.dtos.savings import TARGET_DATE

Name = Annotated[str, Field(min_length=1, max_length=120)]


def _positive(value: str) -> str:
    amount = money(value)
    if amount <= 0:
        raise ValueError("Enter an amount greater than zero.")
    return str(amount)


class WishListGroupInput(Input):
    name: Name
    expected_revision: None = None


class WishListGroupEdit(Input):
    name: Name
    expected_revision: int = Field(ge=1)


class WishListItemInput(Input):
    name: Name
    cost: str = Field(description="The estimated price, a positive USD decimal.")
    wish_list_group_id: UUID | None = Field(
        default=None, description="The item's group; omit or null for Ungrouped."
    )
    note: str | None = Field(default=None, max_length=500)
    expected_revision: None = None

    @field_validator("cost")
    @classmethod
    def positive(cls, value: str) -> str:
        return _positive(value)


class WishListItemEdit(Input):
    """Every field is replaced; an open item only."""

    name: Name
    cost: str
    wish_list_group_id: UUID | None = None
    note: str | None = Field(default=None, max_length=500)
    expected_revision: int = Field(ge=1)

    @field_validator("cost")
    @classmethod
    def positive(cls, value: str) -> str:
        return _positive(value)


class WishListRank(Input):
    """Move an open item to a rank overall, or within its group (exactly one)."""

    overall_rank: int | None = Field(default=None, ge=1)
    group_rank: int | None = Field(
        default=None,
        ge=1,
        description="Its rank among its group's items. It trades overall places "
        "with the group item it passes; other items keep theirs.",
    )
    expected_revision: int = Field(ge=1)

    @model_validator(mode="after")
    def one_rank(self):
        if (self.overall_rank is None) == (self.group_rank is None):
            raise ValueError("Give either overall_rank or group_rank.")
        return self


class WishListPromotion(Input):
    """Create a finite saving goal from an open item; it then leaves the ranking."""

    saving_account_id: UUID = Field(description="An active savings account.")
    name: Name = Field(description="The goal's name, usually the item's.")
    target: str = Field(description="The Saving target, usually the item's cost.")
    target_date: date | None = TARGET_DATE
    expected_revision: int = Field(ge=1)

    @field_validator("target")
    @classmethod
    def positive(cls, value: str) -> str:
        return _positive(value)


class WishListPurchase(Input):
    """Mark an open or promoted item purchased, change its date, or undo with null."""

    purchased_on: date | None = Field(
        description="The day it was bought, today or earlier; null undoes the mark "
        "(refused while it has reflections)."
    )
    expected_revision: int = Field(ge=1)


class WishListReflectionInput(Input):
    """A free-form note on a purchased item, such as whether it was worth it."""

    body: str = Field(min_length=1, max_length=4000)
    expected_revision: None = None


class WishListReflectionEdit(Input):
    body: str = Field(min_length=1, max_length=4000)
    expected_revision: int = Field(ge=1)


class WishListReflection(BaseModel):
    uuid: UUID
    body: str
    created_at: str
    revision: int


class WishListGroup(BaseModel):
    uuid: UUID
    name: str
    revision: int


class PromotedGoal(BaseModel):
    uuid: UUID
    name: str
    saving_account_id: UUID
    saving_account_name: str
    target: str | None
    target_date: date | None
    remaining_saved: str
    active: bool
    completed: bool


class WishListItem(BaseModel):
    uuid: UUID
    name: str
    cost: str
    wish_list_group_id: UUID | None
    note: str | None
    overall_rank: int | None = Field(description="Null once promoted.")
    group_rank: int | None = Field(description="Among its group's open items.")
    saving_goal: PromotedGoal | None = Field(description="Set once promoted.")
    promoted_at: str | None
    purchased_on: date | None = None
    reflections: list[WishListReflection] = []
    revision: int


class WishList(BaseModel):
    groups: list[WishListGroup]
    items: list[WishListItem] = Field(description="Open items, in Overall rank.")
    promoted: list[WishListItem] = Field(
        description="Promoted and not yet purchased, newest promotion first."
    )
    purchased: list[WishListItem] = Field(description="Newest purchase first.")
    total: str = Field(description="Open items' costs. Counted nowhere else.")
