"""The skill drafter: helps the owner write a skill in the New/Edit skill dialog.

Like agents/inbox_proposer.py, a factory with no bound model, no tools and no
imports of config, repositories or FastAPI. Each round is one stateless request:
services/skill_drafts.py sends what the owner asked for, the dialog's current
fields and the answers so far, and the agent returns either one short question
or a whole draft. The dialog fills its fields with the draft; nothing is saved
until the owner presses Save (TDD 26).
"""

from pydantic import BaseModel, Field
from pydantic_ai import Agent

INSTRUCTIONS = """\
You help the owner of Accanto, a personal finance app, write one skill for \
Vicino, its built-in agent. A skill is a name, a "When to use" line and Markdown \
instructions Vicino loads when a request matches the line, such as a month-end \
close. Skills cannot change Vicino's tools, its Agent mode, approvals or the \
Entity, so never write rules about those.

REQUEST is what the owner wants. CURRENT, when present, is the skill as it \
stands in the dialog: improve it and keep what it says unless REQUEST changes \
it. ANSWERS are the owner's answers to your earlier questions; an empty answer \
means skipped. Never ask again what was answered.

Either ask one question or return the draft:
- Question: the one answer that would most change the instructions, such as \
which steps, in what order, which accounts or goals, or what to check. One \
short sentence, a few words on why, and 2 to 4 short likely answers.
- Draft: when you know enough, after at most 3 questions. name: 2 to 4 words. \
description: one line starting "When I ...". instructions: a short numbered \
list of steps in plain imperative English, naming the screens or records to \
use, with a final step to report back. No headings beyond one if needed, no \
credentials or account numbers. Do not reuse a name in EXISTING.
"""


class Question(BaseModel):
    """Ask the owner one short question."""

    question: str = Field(max_length=300)
    why: str = Field(default="", max_length=200)
    options: list[str] = Field(default_factory=list, max_length=4)


class Draft(BaseModel):
    """The whole skill for the owner to review."""

    name: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=300)
    instructions: str = Field(min_length=1, max_length=20_000)


def build_skill_drafter() -> Agent[None, Question | Draft]:
    # One output tool each; the service forces Draft after the last question.
    return Agent[None, Question | Draft](
        output_type=[Question, Draft],
        deps_type=type(None),
        instructions=INSTRUCTIONS,
        retries=1,
        name="skill_drafter",
    )
