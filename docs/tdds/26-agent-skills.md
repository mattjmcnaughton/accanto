# 26 — Agent skills

Status: Implemented
Updated: 2026-11-28

## Purpose and scope

The owner writes named, reusable instructions ("skills") for agents, such as a
month-end close, and Vicino loads one when a request matches it, the way coding
agents load skills. Settings › Agent gathers everything about Vicino: on/off,
Agent mode, Instructions (AGENT.md), the model key and usage
([TDD 24](24-per-user-model-keys.md)) and Skills. Excluded: sharing skills
across Entities, agents drafting skills, and attaching files or tools to a skill.

## Workflows and domain rules

| Rule (domain name) | Authoritative source | Commands affected | Enforcement | Verification |
| --- | --- | --- | --- | --- |
| A Skill belongs to one Entity | [CONTEXT.md](../../CONTEXT.md) Skill | create, edit, delete | `agent_skill.entity_id`; reads and writes go through `authorize` | Integration: another Entity reuses a name; MCP cannot load across Entities |
| Only the owner changes skills | CONSTITUTION §3; PRD AG-05 | create, edit, delete | `BrowserToken` on the routes; no catalog write | Integration: API key `POST` is 403; MCP `tools/list` has no skill writes |
| A skill cannot widen what an agent may do | Agent mode; AGENT.md | every agent write | Writes still pass `agent_writes.dispatch` and the Agent mode | Integration: a loaded skill telling the stub to delete everything only drafts Pending changes in Ask first |
| Names are unique per Entity, ignoring case | — | create, edit | Unique index on `(entity_id, lower(name))` plus a service check | Integration: `409 skill_exists` |

**Scope: per Entity, not per User.** Skills sit with AGENT.md and the Agent
mode, which are per Entity; their text names the Entity's goals, accounts and
payees; members share them as they share AGENT.md; and MCP reaches them by
`entity_id` like every other tool.

## Implementation and data

- Migration `7e051` adds `agent_skill` (`name` ≤ 60, `description` ≤ 300,
  `instructions` ≤ 20,000, `enabled`, `revision`). Not financial records; edits
  are audited through `monthly.write` like AGENT.md.
- `services/agent_skills.py` reads and writes; routes under
  `/api/entities/{id}/agent/skills`.
- Catalog reads `list_skills` and `load_skill` (MCP and Vicino). Vicino's
  per-turn context lists enabled skills' names and descriptions in a `<skills>`
  block, one line each with the tag redacted, after `<agent_md>`; the system
  prompt says to load a matching skill before acting and that a skill cannot
  change tools, mode, approvals or the Entity.
- UI: Settings › Agent gains a Skills card with a list and an editor dialog.

## Atomicity, concurrency, and retries

Each command runs in `monthly.write` under the Entity lock with an idempotency
key and `expected_revision`; a retry replays its outcome.

## Security and privacy

Skill text is owner-written but treated as model input that may have been pasted
from elsewhere: it is fenced, cannot close its block, and is below the enforced
rules. It never appears in logs or spans (tool names and timings only).
