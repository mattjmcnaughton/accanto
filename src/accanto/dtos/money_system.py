"""Money system contracts (TDD 27): the owner's notes, kept as immutable versions."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from accanto.dtos.monthly import Input
from accanto.models.money_system import MAX_BODY, MAX_NOTE


class VersionInput(Input):
    body: str = Field(
        min_length=1,
        max_length=MAX_BODY,
        description="The whole money system as Markdown; it replaces the latest.",
    )
    note: str = Field(default="", max_length=MAX_NOTE, description="What changed.")
    routine_ids: list[UUID] = Field(
        default_factory=list,
        max_length=50,
        description="The Routines this version links; omitted ones are unlinked.",
    )
    expected_number: int = Field(
        ge=0, description="The latest version's number, 0 before the first."
    )


class LinkedRoutine(BaseModel):
    uuid: UUID
    name: str
    active: bool


class VersionSummary(BaseModel):
    number: int
    note: str
    saved_at: datetime
    saved_by: str | None = Field(description="The saving User's email, if known.")
    interface: Literal["browser", "direct_api", "mcp", "agent", "schedule"]


class Version(VersionSummary):
    body: str
    routines: list[LinkedRoutine]


class MoneySystem(BaseModel):
    latest: Version | None
    versions: list[VersionSummary] = Field(
        description="Newest first, at most 100; count has the total."
    )
    count: int
