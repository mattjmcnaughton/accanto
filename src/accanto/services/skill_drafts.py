"""Draft a skill with Vicino in the skill dialog (TDD 26).

One stateless round per request: the dialog holds the owner's request, its
current fields and the answers so far, and gets back one question or a whole
draft that fills its fields. Nothing is stored or audited; the owner saves the
skill as usual. Browser session only (the router), since it spends the User's
model key (TDD 24) like a Vicino turn, and Vicino must be on for the Entity.

Logs carry only the outcome, the answer count and timings: never the request,
answers or draft.
"""

import asyncio
import json
import re
import time
from functools import cache
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import func, select

from accanto.models import agent as a
from accanto.services import agent_keys, agent_settings
from accanto.services.access import RejectionError
from accanto.services.monthly import authorize
from accanto.services.openrouter import (
    STUB_MODEL_ID,
    AgentUnavailableError,
    agent_model_id,
    resolve_model,
)

if TYPE_CHECKING:
    from pydantic_ai.messages import ModelResponse
    from pydantic_ai.models.function import AgentInfo, FunctionModel

log = structlog.get_logger(__name__)
# After this many answers the next round must return the draft.
MAX_QUESTIONS = 3


@cache
def _agent():
    # pydantic-ai loads on the first draft, not at app startup (see app.py).
    from accanto import telemetry
    from accanto.agents.skill_drafter import build_skill_drafter

    telemetry.instrument_agents()
    return build_skill_drafter()


def _prompt(body: dict, existing: list[str]) -> str:
    parts = [f"REQUEST:\n{body['request']}"]
    current = {k: v for k, v in (body.get("current") or {}).items() if v}
    if current:
        parts.append(f"CURRENT:\n{json.dumps(current)}")
    if body["answers"]:
        parts.append(f"ANSWERS:\n{json.dumps(body['answers'])}")
    if existing:
        parts.append(f"EXISTING:\n{json.dumps(existing)}")
    if body["draft_now"] or len(body["answers"]) >= MAX_QUESTIONS:
        parts.append("Return the draft now.")
    return "\n\n".join(parts)


async def draft(sessions, actor, entity_uuid, body: dict, config, slots, model=None):
    """{"question": {question, why, options}} or {"draft": {name, description,
    instructions}}; slots is the agent's reply semaphore, shared with turns."""
    async with sessions() as session, session.begin():
        _, entity = await authorize(session, actor, entity_uuid, lock=False)
        if not (await agent_settings.current(session, entity["id"]))["enabled"]:
            raise RejectionError(
                "agent_disabled", "Turn on Vicino in Settings first.", 409
            )
        key = await agent_keys.model_key(session, actor.user_id, config)
        existing = list(
            await session.scalars(
                select(a.skills.c.name)
                .where(a.skills.c.entity_id == entity["id"])
                .order_by(func.lower(a.skills.c.name))
            )
        )
    try:
        if model is None:
            model = (
                build_stub_drafter()
                if agent_model_id(config) == STUB_MODEL_ID
                else resolve_model(config, key)
            )
    except AgentUnavailableError as error:
        raise RejectionError("agent_unavailable", str(error), 503) from None
    if slots.locked():
        raise RejectionError(
            "agent_busy", "Vicino is busy. Try again in a moment.", 429
        )
    from pydantic_ai import UsageLimits

    from accanto.agents.skill_drafter import Draft

    final = body["draft_now"] or len(body["answers"]) >= MAX_QUESTIONS
    started = time.monotonic()
    try:
        async with slots, asyncio.timeout(config.agent_reply_timeout):
            result = await _agent().run(
                _prompt(body, existing),
                model=model,
                output_type=Draft if final else None,
                usage_limits=UsageLimits(request_limit=3),
            )
    except Exception as error:
        log.warning("skill_draft_failed", error=type(error).__name__)
        raise RejectionError(
            "draft_failed", "Vicino could not draft this skill. Try again.", 502
        ) from None
    output = result.output
    kind = "draft" if isinstance(output, Draft) else "question"
    log.info(
        "skill_draft",
        outcome=kind,
        answers=len(body["answers"]),
        ms=round((time.monotonic() - started) * 1000),
    )
    return {kind: output.model_dump()}


# The deterministic stand-in (AGENT_MODEL=stub) --------------------------------

STUB_QUESTIONS = (
    ("Which steps should Vicino take, in order?", ["Sync, then review", "Just review"]),
    ("What should it check before it finishes?", ["Unassigned spending", "Nothing"]),
)
_SECTION = re.compile(r"^([A-Z]+):\n(.*?)(?=\n\n[A-Z]+:\n|\n\nReturn |\Z)", re.M | re.S)
_ASK = re.compile(
    r"^(?:please\s+)?(?:help\s+me\s+)?(?:write|draft|make|create|improve)?\s*"
    r"(?:a|an|my|this)?\s*",
    re.I,
)


def _stub_name(request: str, current: dict) -> str:
    if current.get("name"):
        return current["name"]
    words = re.sub(r"\bskill\b", "", _ASK.sub("", request), flags=re.I).split()
    name = " ".join(words[:4]).strip(" .!?") or "New skill"
    return name[:1].upper() + name[1:60]


def _stub(messages, info: "AgentInfo") -> "ModelResponse":
    """Asks STUB_QUESTIONS one per round, then drafts numbered steps from the
    answers (or the current instructions plus the answers)."""
    from pydantic_ai.messages import ModelResponse, ToolCallPart

    text = "".join(
        str(part.content)
        for message in messages
        for part in message.parts
        if getattr(part, "part_kind", "") == "user-prompt"
    )
    sections = {m.group(1): m.group(2).strip() for m in _SECTION.finditer(text)}
    answers = json.loads(sections.get("ANSWERS", "[]"))
    current = json.loads(sections.get("CURRENT", "{}"))
    tools = {tool.name: tool for tool in info.output_tools}
    asking = next((n for n in tools if "Question" in n), None)
    if asking and len(answers) < len(STUB_QUESTIONS):
        question, options = STUB_QUESTIONS[len(answers)]
        why = "So the steps match how you work."
        args = {"question": question, "why": why, "options": options}
        return ModelResponse(parts=[ToolCallPart(asking, args)])
    name = _stub_name(sections.get("REQUEST", ""), current)
    steps = [s for s in (a["answer"].strip() for a in answers) if s]
    lines = [current["instructions"]] if current.get("instructions") else []
    lines += [f"{i}. {step}." for i, step in enumerate(steps, start=1)]
    lines.append(f"{len(steps) + 1}. Tell me what you did and what needs me.")
    draft = {
        "name": name,
        "description": current.get("description") or f"When I ask for {name.lower()}",
        "instructions": "\n".join(lines),
    }
    drafting = next(n for n in tools if n not in {asking})
    return ModelResponse(parts=[ToolCallPart(drafting, draft)])


def build_stub_drafter() -> "FunctionModel":
    from pydantic_ai.models.function import FunctionModel

    return FunctionModel(_stub)
