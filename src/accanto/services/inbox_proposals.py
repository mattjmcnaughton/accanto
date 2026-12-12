"""The inbox proposal run: the built-in agent proposes for every waiting item (TDD 12).

A person starts a run from the Inbox (or the API). It is a job run of kind
`inbox_proposals` (TDD 11): each step reads the next 25 waiting items that have
no proposal, oldest first, asks the model for one proposal per item in a single
request, and stores each through the inbox's own propose command, which
validates references and dry-runs the record checks. Nothing is recorded.

- Every item in a step ends with a proposal, so the run always advances. When
  the model is unsure, returns nothing for an item, or returns a proposal the
  command rejects, the item gets an empty proposal whose rationale says why: it
  shows as "Needs you" in the Inbox.
- Each step acts as the owner through the session or API key that started the
  run, re-checked every step, under the `agent` interface. Signing out, a
  revoked key, the agent turned off or Read only stops the run with a code.
- A step is safe to repeat: it only takes items still without a proposal, and
  each write's idempotency key names the run, item and revision.
"""

import hashlib
import json
import re
from collections.abc import Callable
from decimal import Decimal
from functools import cache
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import func, select

from accanto.domains.inbox import lookup_name
from accanto.dtos import tools as t
from accanto.models import inbox as st
from accanto.models import monthly as m
from accanto.repositories import jobs
from accanto.services import agent_keys, agent_settings, inbox
from accanto.services.access import RejectionError, resolve_stored_credential
from accanto.services.destinations import read_destinations
from accanto.services.jobs import Step, StepError
from accanto.services.monthly import authorize, read_plans
from accanto.services.openrouter import (
    STUB_MODEL_ID,
    AgentUnavailableError,
    agent_model_id,
    resolve_model,
)
from accanto.services.retrieval import (
    OpenRouterSearch,
    RetrievalUnavailableError,
    StubRetriever,
    retrieve,
)
from accanto.services.savings import read_accounts
from accanto.services.spending_subcategories import read_spending_subcategories
from accanto.services.tags import read_tags

if TYPE_CHECKING:
    from pydantic_ai.messages import ModelResponse
    from pydantic_ai.models.function import AgentInfo, FunctionModel

KIND = "inbox_proposals"
CHUNK = 25
# Payee lookup (TDD 28): web searches one step may run, for unsure items only.
LOOKUPS_PER_STEP = 5
log = structlog.get_logger(__name__)


@cache
def _agent():
    # pydantic-ai loads on the first run, not at app startup (see app.py).
    from accanto.agents.inbox_proposer import build_proposer_agent

    return build_proposer_agent()


# Start, read and stop ---------------------------------------------------------


async def _settings_allow(session, entity_id):
    settings = await agent_settings.current(session, entity_id)
    if not settings["enabled"]:
        return "agent_disabled"
    if settings["mode"] == "read_only":
        return "read_only"
    return None


async def start_run(
    session, actor, entity_uuid, config, *, wake: Callable[[], None] | None
):
    """Queue a run and wake the worker after commit, or return the active run."""
    async with session.begin():
        actor, entity = await authorize(session, actor, entity_uuid, lock=True)
        # The starter's own or provisioned key pays for the run (TDD 24).
        await agent_keys.model_key(session, actor.user_id, config)
        # Steps re-check this credential by UUID; a schedule has none to store.
        if actor.credential_kind not in {"session", "api_key", "oauth"}:
            raise RejectionError(
                "proposal_run_credential",
                "Start a proposal run from Accanto or a connected agent.",
                403,
            )
        blocked = await _settings_allow(session, entity["id"])
        if blocked == "agent_disabled":
            raise RejectionError(
                "agent_disabled", "Turn on Vicino in Settings first.", 409
            )
        if blocked == "read_only":
            raise RejectionError(
                "read_only",
                "The Agent mode is Read only: agents cannot change this Entity.",
                403,
            )
        await jobs.start(
            session,
            entity["id"],
            KIND,
            actor.user_id,
            (actor.credential_kind, actor.credential_uuid),
            stale_after=config.job_stale_after,
        )
        view = await _view(session, entity["id"], config.job_stale_after)
    # An existing queued run may have missed its original signal.
    if wake is not None:
        wake()
    return view


async def read_run(session, actor, entity_uuid, config):
    async with session.begin():
        _, entity = await authorize(session, actor, entity_uuid, lock=False)
        return await _view(session, entity["id"], config.job_stale_after)


async def stop_run(session, actor, entity_uuid, config):
    """Cancel the active run; proposals already set stay."""
    async with session.begin():
        _, entity = await authorize(session, actor, entity_uuid, lock=True)
        run = await jobs.latest(
            session, entity["id"], KIND, stale_after=config.job_stale_after
        )
        if run is not None and run["state"] in {"queued", "running"}:
            await jobs.cancel(session, entity["id"], run["uuid"])
        return await _view(session, entity["id"], config.job_stale_after)


async def _view(session, entity_id, stale_after):
    """The latest run's progress and the waiting items' proposal counts."""
    run = await jobs.latest(session, entity_id, KIND, stale_after=stale_after)
    has = func.coalesce(func.jsonb_typeof(st.staged.c.proposal), "null") == "object"
    waiting, proposed, unsure = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(has),
                func.count().filter(
                    has,
                    st.staged.c.proposal["category"].astext.is_(None),
                    st.staged.c.proposal["skip"].astext != "true",
                    st.staged.c.proposal["refund_of"].astext.is_(None),
                ),
            ).where(st.staged.c.entity_id == entity_id, st.staged.c.status == "waiting")
        )
    ).one()
    return {
        "run": None
        if run is None
        else {
            "id": str(run["uuid"]),
            "state": run["state"],
            "steps": run["steps"],
            "counts": run["counts"],
            "error_code": run["error_code"],
            "started_at": run["created_at"].isoformat(),
            "finished_at": run["finished_at"] and run["finished_at"].isoformat(),
        },
        "waiting": waiting,
        "proposed": proposed,
        "needs_you": unsure,
        "chunk": CHUNK,
        "blocked": await _settings_allow(session, entity_id),
    }


# One step ---------------------------------------------------------------------


def _options(plans, accounts, investments, recipients, subcategories, tags):
    """Assignment ids by category, with names marked untrusted."""

    def named(rows):
        return [{"id": str(r.id), "name": {"untrusted": r.name}} for r in rows if r.id]

    lines: dict[str, dict] = {"income": {}, "fixed_cost": {}}
    for plan in plans:
        for revision in t.project_plan(plan).revisions:
            for line in revision.incomes:
                lines["income"][line.id] = line
            for line in revision.fixed_costs:
                lines["fixed_cost"][line.id] = line
    goals = [
        {"id": str(g.id), "name": {"untrusted": f"{a.name}: {g.name}"}}
        for a in t.project_savings(accounts).accounts
        if a.active
        for g in a.goals
    ]

    def active(rows):
        return [r for r in rows if r.active]

    return {
        "income": named(lines["income"].values()),
        "fixed_cost": named(lines["fixed_cost"].values()),
        "spending": named(
            active(
                t.project_spending_subcategories(subcategories).spending_subcategories
            )
        ),
        "saving": goals,
        "investing": named(
            active(t.project_destinations("investment", investments).destinations)
        ),
        "giving": named(
            active(t.project_destinations("giving", recipients).destinations)
        ),
        "tags": named(active(t.project_tags(tags).tags)),
    }


HISTORY_PER_PAYEE = 3
# The entry field that holds each category's assignment (see domains/inbox.py).
ASSIGNMENT_FIELD = {
    "income": "source_id",
    "fixed_cost": "fixed_cost_id",
    "spending": "spending_subcategory_id",
    "saving": "saving_goal_id",
    "investing": "investment_id",
    "giving": "giving_recipient_id",
}


def _payee_key(column):
    return func.lower(func.btrim(column))


def _outcome(entry):
    """The completion an actual entry was recorded with, in proposal terms."""
    if entry["refund_of"]:
        return {"refund": True}
    category = entry["category"]
    outflow = category in {"spending", "fixed_cost", "investing", "giving"}
    return {
        "category": category,
        "assignment": entry[ASSIGNMENT_FIELD[category]] or "unassigned",
        "funding": (entry["funding_goal_id"] or "income") if outflow else None,
        "tag_ids": sorted(entry["tag_ids"]),
    }


def _same(proposal, outcome):
    if outcome.get("skip") or proposal.get("skip"):
        return bool(outcome.get("skip")) == bool(proposal.get("skip"))
    if outcome.get("refund"):
        return bool(proposal.get("refund_of"))
    return (
        proposal.get("category") == outcome["category"]
        and (proposal.get("assignment") or "unassigned") == outcome["assignment"]
        and (proposal.get("funding") or "income") == (outcome["funding"] or "income")
        and sorted(proposal.get("tag_ids") or []) == outcome["tag_ids"]
    )


async def _history(session, entity_id, items):
    """How the owner finished earlier items with the batch's payees, newest
    first, and whether that accepted or corrected the agent's proposal."""
    from accanto.services.monthly import entry_snapshots

    payees = {it.payee.strip().lower() for it in items if it.payee.strip()}
    if not payees:
        return []
    s = st.staged
    key = _payee_key(s.c.latest["payee"].astext)
    ranked = (
        select(
            s,
            func.row_number()
            .over(partition_by=key, order_by=(s.c.financial_date.desc(), s.c.id.desc()))
            .label("rank"),
        )
        .where(
            s.c.entity_id == entity_id,
            s.c.status.in_(["recorded", "skipped"]),
            key.in_(payees),
        )
        .subquery()
    )
    async with session.begin():
        rows = (
            (
                await session.execute(
                    select(ranked)
                    .where(ranked.c.rank <= HISTORY_PER_PAYEE)
                    .order_by(ranked.c.financial_date.desc(), ranked.c.id.desc())
                )
            )
            .mappings()
            .all()
        )
        entry_ids = [r["actual_entry_id"] for r in rows if r["actual_entry_id"]]
        entries = {}
        if entry_ids:
            found = await session.execute(
                select(m.entries).where(
                    m.entries.c.id.in_(entry_ids), m.entries.c.deleted_at.is_(None)
                )
            )
            snapshots = await entry_snapshots(session, found.mappings().all())
            entries = {snap["id"]: snap for snap in snapshots}
        splits = await inbox.item_splits(session, entity_id, rows)
    history = []
    for row in rows:
        if row["status"] == "skipped":
            outcome = {"skip": True}
        elif row["actual_entry_id"] in entries:
            outcome = _outcome(entries[row["actual_entry_id"]])
        else:
            continue  # Its entry was deleted since.
        latest = row["latest"]
        past = {
            "payee": {"untrusted": latest["payee"]},
            "date": row["financial_date"].isoformat(),
            "amount": latest["amount"],
            "memo": latest.get("memo") and {"untrusted": latest["memo"]},
            "owner_chose": outcome,
        }
        split = splits.get((row["source_id"], row["parent_ref"]))
        if split:
            past["split_of"] = split["total"]
        proposal = row["proposal"]
        if proposal and row["proposed_interface"] in {"agent", "mcp"}:
            if not (proposal.get("category") or proposal.get("skip")):
                past["agent"] = "unsure"
            elif _same(proposal, outcome):
                past["agent"] = "accepted"
            else:
                past["agent"] = "corrected"
                past["agent_proposed"] = {
                    k: proposal.get(k)
                    for k in ("category", "assignment", "funding", "skip", "tag_ids")
                    if proposal.get(k)
                }
        if row["note"]:
            past["owner_note"] = {"untrusted": row["note"]}
        history.append(past)
    return history


def _prompt(items, options, agent_md, history=(), evidence=None):
    facts = [
        {
            "item_id": str(it.id),
            "date": it.date.isoformat(),
            "amount": str(it.amount),
            "payee": {"untrusted": it.payee},
            "memo": it.memo and {"untrusted": it.memo},
            "account": {"untrusted": it.account_name},
            "source_category": it.source_category and {"untrusted": it.source_category},
            "kind": it.kind,
            "note": it.note and {"untrusted": it.note},
            "split_of": it.split_total,
        }
        for it in items
    ]
    parts = [
        f"ITEMS:\n{json.dumps(facts)}",
        f"OPTIONS:\n{json.dumps(options)}",
    ]
    if history:
        parts.append(f"HISTORY:\n{json.dumps(history)}")
    if agent_md.strip():
        parts.append(f"AGENT.md (the owner's standing preferences):\n{agent_md}")
    if evidence:
        from accanto.agents.inbox_proposer import web_evidence_block

        parts.append(web_evidence_block(evidence))
    return "\n\n".join(parts)


def _unsure(answer) -> bool:
    return answer is None or not (answer.category or answer.skip or answer.refund_of)


async def _look_up(retriever, items, answers):
    """Web evidence per item_id for up to LOOKUPS_PER_STEP unsure outflows.
    Only the cleaned merchant name leaves Accanto, once per name; an outage
    leaves the item as it was (counted, never logged with the name)."""
    names: dict[str, tuple[str, list]] = {}
    for it in items:
        if not _unsure(answers.get(it.id)):
            continue
        name = lookup_name(it.payee, Decimal(it.amount), it.kind)
        if name is None:
            continue
        folded = name.casefold()
        if folded not in names and len(names) >= LOOKUPS_PER_STEP:
            continue
        names.setdefault(folded, (name, []))[1].append(it)
    evidence, counts = {}, {"looked_up": 0, "lookup_failed": 0}
    for name, matched in names.values():
        try:
            documents = await retrieve(retriever, name)
        except RetrievalUnavailableError:
            counts["lookup_failed"] += 1
            continue
        counts["looked_up"] += 1
        if documents:
            for it in matched:
                evidence[str(it.id)] = documents
    return evidence, counts


async def _with_lookups(retriever, items, answers, options, agent_md, history, model):
    """Payee lookup (TDD 28): re-propose looked-up items with their evidence.
    Any failure keeps the first answers, so a run never fails for a lookup."""
    from pydantic_ai.usage import UsageLimits

    evidence, counts = await _look_up(retriever, items, answers)
    if not evidence:
        return answers, counts
    again = [it for it in items if str(it.id) in evidence]
    try:
        result = await _agent().run(
            _prompt(again, options, agent_md, history, evidence),
            model=model,
            usage_limits=UsageLimits(request_limit=2),
        )
    except Exception as error:
        log.warning("payee_lookup_model_failed", error=type(error).__name__)
        counts["lookup_failed"] += len(evidence)
        return answers, counts
    allowed = {it.id for it in again}
    return {
        **answers,
        **{p.item_id: p for p in result.output.proposals if p.item_id in allowed},
    }, counts


def proposal_step(config, sessions, model_resolver=None, retriever_factory=None):
    """The job handler for `inbox_proposals`, bound to sessions and config.
    retriever_factory(model) builds the Payee lookup retriever (TDD 28)."""

    def retriever(built_model):
        if retriever_factory is not None:
            return retriever_factory(built_model)
        if agent_model_id(config) == STUB_MODEL_ID:
            return StubRetriever()
        return OpenRouterSearch(built_model)

    def model(key):
        if model_resolver is not None:
            return model_resolver(config, key)
        if agent_model_id(config) == STUB_MODEL_ID:
            return build_stub_proposer()
        return resolve_model(config, key)

    async def step(run) -> Step:
        if run.credential_kind is None or run.credential_uuid is None:
            raise StepError("proposal_run_credential")
        async with sessions() as session:
            async with session.begin():
                try:
                    actor = await resolve_stored_credential(
                        session, run.credential_kind, run.credential_uuid
                    )
                except RejectionError:
                    raise StepError("invalid_credential") from None
                actor = actor.acting_as("agent")
                entity_uuid = await session.scalar(
                    select(m.entities.c.uuid).where(m.entities.c.id == run.entity_id)
                )
                try:
                    _, entity = await authorize(session, actor, entity_uuid, lock=False)
                except RejectionError:
                    raise StepError("entity_not_found") from None
                blocked = await _settings_allow(session, entity["id"])
                if blocked:
                    raise StepError(blocked)
                try:
                    key = await agent_keys.model_key(session, actor.user_id, config)
                except RejectionError as error:
                    raise StepError(error.code) from None
                current = await agent_settings.current(session, entity["id"])
                agent_md, payee_lookup = (
                    current["instructions"],
                    current["payee_lookup"],
                )
            rows = await inbox.read_inbox(
                session,
                actor,
                entity_uuid,
                statuses=["waiting"],
                month=None,
                source=None,
                proposed=False,
                limit=CHUNK,
            )
            if not rows:
                return Step(done=True)
            items = [t.project_item(row) for row in rows]
            options = _options(
                await read_plans(session, actor, entity_uuid),
                await read_accounts(session, actor, entity_uuid),
                await read_destinations(session, actor, entity_uuid, "investment"),
                await read_destinations(session, actor, entity_uuid, "giving"),
                await read_spending_subcategories(session, actor, entity_uuid),
                await read_tags(session, actor, entity_uuid),
            )
            history = await _history(session, entity["id"], items)
        from pydantic_ai.usage import UsageLimits

        lookups = {}
        try:
            built = model(key)
            result = await _agent().run(
                _prompt(items, options, agent_md, history),
                model=built,
                usage_limits=UsageLimits(request_limit=2),
            )
            answers = {p.item_id: p for p in result.output.proposals}
        except AgentUnavailableError:
            raise StepError("agent_unavailable") from None
        except Exception as error:
            log.warning("inbox_proposal_model_failed", error=type(error).__name__)
            raise StepError("upstream_error") from None
        if payee_lookup:
            answers, lookups = await _with_lookups(
                retriever(built), items, answers, options, agent_md, history, built
            )

        counts = {"proposed": 0, "needs_you": 0, "failed": 0, **lookups}
        for it in items:
            answer = answers.get(it.id)
            body = (
                answer.model_dump(mode="json", exclude={"item_id"})
                if answer
                else {"rationale": "Not sure: the agent returned nothing for this."}
            )
            written = await _propose(sessions, actor, entity_uuid, run, it, body)
            if written is None and answer is not None:
                written = await _propose(
                    sessions,
                    actor,
                    entity_uuid,
                    run,
                    it,
                    {"rationale": "Not sure: the agent's proposal was not valid."},
                )
            if written is None:
                counts["failed"] += 1
            elif written:
                counts["proposed"] += 1
            else:
                counts["needs_you"] += 1
        # A step that set nothing cannot advance; stop instead of repeating it.
        done = counts["proposed"] + counts["needs_you"] == 0 or len(items) < CHUNK
        return Step(counts=counts, done=done)

    return step


async def _propose(sessions, actor, entity_uuid, run, it, body):
    """Set one proposal: True when it chooses something, False when it is
    empty (Needs you), None when the command rejected it."""
    fields = {**body, "expected_revision": it.revision}
    fields["rationale"] = (fields.get("rationale") or "")[:2000]
    # One key per run, item, revision and attempt (proposal or its fallback).
    key = hashlib.sha256(
        f"proposal-run:{run.uuid}:{it.id}:{it.revision}:{len(body)}".encode()
    ).hexdigest()
    try:
        async with sessions() as session:
            await inbox.propose(session, actor, entity_uuid, it.id, key, fields)
    except RejectionError as error:
        if error.status == 401 or error.code == "entity_not_found":
            raise StepError(error.code) from None
        return None
    return bool(body.get("category") or body.get("skip") or body.get("refund_of"))


# The deterministic stand-in (AGENT_MODEL=stub) --------------------------------

_ITEMS = re.compile(r"^ITEMS:\n(.*)$", re.M)
_EVIDENCE = re.compile(r"^<web_evidence>\n(.*)\n</web_evidence>$", re.M)


def _stub(messages, info: "AgentInfo") -> "ModelResponse":
    """Transfers are skipped, items with web evidence are guilt-free spending,
    payees with "Unknown" stay unsure, other outflows are guilt-free spending
    and inflows unassigned income."""
    text = "".join(
        str(part.content)
        for message in messages
        for part in message.parts
        if getattr(part, "part_kind", "") == "user-prompt"
    )
    match = _ITEMS.search(text)
    items = json.loads(match.group(1)) if match else []
    found = _EVIDENCE.search(text)
    evidence = json.loads(found.group(1)) if found else {}
    proposals = []
    for item in items:
        base = {"item_id": item["item_id"]}
        payee = item["payee"]["untrusted"]
        if item["kind"] != "ordinary":
            proposals.append({**base, "skip": True, "rationale": "Stub: a transfer."})
        elif evidence.get(item["item_id"]):
            domain = evidence[item["item_id"]][0]["domain"]
            proposals.append(
                {**base, "category": "spending", "rationale": f"Looked up {domain}."}
            )
        elif "unknown" in payee.lower():
            proposals.append({**base, "rationale": "Not sure: stub cannot tell."})
        elif item["amount"].startswith("-"):
            proposals.append(
                {**base, "category": "spending", "rationale": "Stub: an outflow."}
            )
        else:
            proposals.append(
                {
                    **base,
                    "category": "income",
                    "assignment": "unassigned",
                    "rationale": "Stub: an inflow.",
                }
            )
    from pydantic_ai.messages import ModelResponse, ToolCallPart

    return ModelResponse(
        parts=[ToolCallPart(info.output_tools[0].name, {"proposals": proposals})]
    )


def build_stub_proposer() -> "FunctionModel":
    from pydantic_ai.models.function import FunctionModel

    return FunctionModel(_stub)
