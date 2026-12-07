"""HTTP contracts for the built-in agent, its settings and Pending changes."""

from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr

from accanto.dtos.monthly import Input


class AgentSettingsInput(Input):
    enabled: bool
    mode: Literal["read_only", "ask_first", "apply_directly"]
    instructions: str = Field(default="", max_length=20_000)
    # Inbox proposal runs may search the web for merchant names (TDD 28).
    # Omitted keeps the current value, so a client that predates it cannot
    # turn it off by saving.
    payee_lookup: bool | None = None
    # 0 before the settings were first saved.
    expected_revision: int = Field(ge=0)


class ApplyInput(Input):
    # The owner may edit the drafted input before applying it.
    input: dict | None = None


class ApplyAllChange(Input):
    id: UUID
    input: dict | None = None


class ApplyAllInput(Input):
    # The changes the owner saw, with any edits; applied in drafted order.
    changes: list[ApplyAllChange] = Field(min_length=1, max_length=100)


class DismissInput(Input):
    expected_revision: int = Field(ge=1)


class ModelKeyInput(Input):
    # SecretStr keeps it out of reprs. No length constraint here: FastAPI's 422
    # echoes the rejected input, so services.agent_keys checks it instead.
    key: SecretStr


class SkillInput(Input):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=300)
    instructions: str = Field(min_length=1, max_length=20_000)
    enabled: bool = True


class SkillEditInput(SkillInput):
    expected_revision: int = Field(ge=1)


class SkillDeleteInput(Input):
    expected_revision: int = Field(ge=1)


class SkillDraftFields(Input):
    """What the skill dialog holds now; any field may still be empty."""

    name: str = Field(default="", max_length=60)
    description: str = Field(default="", max_length=300)
    instructions: str = Field(default="", max_length=20_000)


class SkillDraftAnswer(Input):
    question: str = Field(max_length=300)
    # Empty when the owner skipped the question.
    answer: str = Field(default="", max_length=1000)


class SkillDraftInput(Input):
    request: str = Field(min_length=1, max_length=2000)
    current: SkillDraftFields | None = None
    answers: list[SkillDraftAnswer] = Field(default_factory=list, max_length=3)
    # The owner asked for the draft without more questions.
    draft_now: bool = False
