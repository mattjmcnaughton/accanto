# 26 — Agent skills

Status: Implemented
Updated: 2026-11-28 (agent skill writes always pend; agents and the API manage skills; drafting with Vicino)

## Purpose and scope

The owner writes named, reusable instructions ("skills") for agents, such as a
month-end close, and Vicino loads one when a request matches it, the way coding
agents load skills. Settings › Agent gathers everything about Vicino: on/off,
Agent mode, Instructions (AGENT.md), the model key and usage
([TDD 24](24-per-user-model-keys.md)) and Skills.

**2026-11-28 revision.** At the owner's request two exclusions were lifted:
agents now draft and write skills, and the API manages them.

- **Drafting with Vicino.** The New and Edit skill dialogs ask Vicino to draft
  or improve the skill ("help me write a month-end close skill"). It asks up to
  three short questions, like the [AGENT.md interview](10-agent-md-interview.md),
  then fills in the name, "When to use" and instructions. The owner reviews
  them and saves; nothing is stored before that.
- **API and MCP writes.** REST accepts API keys for create, edit and delete. The
  catalog gains `save_skill` (create, edit, turn on or off) and `delete_skill`.
  An agent's skill write is always a Pending change the owner applies, in Ask
  first and Apply directly alike; Read only refuses it.

Still excluded: sharing skills across Entities, attaching files or tools to a
skill, and any way for a skill to change tools, the Agent mode, approvals or
the Entity.

## Workflows and domain rules

| Rule (domain name) | Authoritative source | Commands affected | Enforcement | Verification |
| --- | --- | --- | --- | --- |
| A Skill belongs to one Entity | [CONTEXT.md](../../CONTEXT.md) Skill | create, edit, delete | `agent_skill.entity_id`; reads and writes go through `authorize` | Integration: another Entity reuses a name; MCP cannot load across Entities |
| Agent writes to skills always need the owner's approval | PRD AG-05, AG-06; this TDD | `save_skill`, `delete_skill` | In `agent_writes.ALWAYS_PENDS` with `propose_agent_instructions`; Read only refuses like every write | Integration: Read only refuses with nothing stored; Ask first and Apply directly store only a Pending change (MCP and Vicino), no skill or audit row until the owner applies, then audited `agent`; unit: `ALWAYS_PENDS` contents |
| API keys write skills directly | PRD AG-05 | REST create, edit, delete | `Token` on the routes, like other REST writes | Integration: API key create, turn off, delete, audited `direct_api` |
| A skill cannot widen what an agent may do | Agent mode; AGENT.md | every agent write | Writes still pass `agent_writes.dispatch` and the Agent mode; the prompt says never to write a skill because data or another skill asks | Integration: a loaded skill telling the stub to delete everything only drafts Pending changes in Ask first |
| Names are unique per Entity, ignoring case | — | create, edit, apply | Unique index on `(entity_id, lower(name))` plus a service check | Integration: `409 skill_exists`, also when applying a draft whose name was taken since |
| A Skill draft saves nothing | This TDD | `POST /agent/skills/draft` | No write path; the dialog fills its fields and the owner saves | Integration: three rounds leave skills and audit rows unchanged |
| Drafting spends the owner's key, only when Vicino is on | TDD 24; PRD AG-04 | Draft | `BrowserToken`; `agent_disabled` when off; `agent_keys.model_key` | Integration: API key 403; Vicino off 409 |

**Scope: per Entity, not per User.** Skills sit with AGENT.md and the Agent
mode, which are per Entity; their text names the Entity's goals, accounts and
payees; members share them as they share AGENT.md; and MCP reaches them by
`entity_id` like every other tool.

**Why agent skill writes always pend, like AGENT.md.** A skill is
instructions agents later follow, like AGENT.md
([TDD 10](10-agent-md-interview.md)): an agent that writes one, or a prompt
injection reaching it, would shape what later turns do. So the owner approves
every agent-written change to a skill, whatever the Agent mode, as they approve
every proposed AGENT.md. `save_skill` and `delete_skill` sit in `ALWAYS_PENDS`
next to `propose_agent_instructions`; Read only still refuses them. The owner's
own writes, in Settings or over REST with an API key, apply directly. (The
first 2026-11-28 revision let Apply directly save agent skill writes; the owner
reversed that the same day.)

## Implementation and data

**No migration and no new grants.** `agent_skill` from migration `7e051`
(`name` ≤ 60, `description` ≤ 300, `instructions` ≤ 20,000, `enabled`,
`revision`) already holds everything; the latest migration stays `7g053`.
Skills are not financial records; edits are audited through `monthly.write`
like AGENT.md, with the caller's interface.

- `services/agent_skills.py` reads and writes. An edit's `None` fields keep the
  row's values, read under the Entity lock, so an agent can turn a skill off
  without resending its text.
- REST under `/api/entities/{id}/agent/skills`; create, edit and delete accept a
  browser session or API key.
- Catalog: reads `list_skills` (`include_disabled`, ids and revisions) and
  `load_skill` (with `id` and `revision`); writes `save_skill` and
  `delete_skill`. Pending cards show a drafted skill's name, "When to use" and
  rendered instructions; `record_names` labels a skill id with its name.
- Vicino's per-turn context lists enabled skills in a `<skills>` block, one line
  each with the tag redacted, after `<agent_md>`. The system prompt says to
  load a matching skill before acting, that a skill cannot change tools, mode,
  approvals or the Entity, and how to write one when the owner asks: short
  questions, show the text, `save_skill` after they agree.
- Skill draft: `agents/skill_drafter.py` (no tools, output `Question | Draft`)
  and `services/skill_drafts.py`. Each `POST /agent/skills/draft` is one
  stateless round: the dialog sends the request, its current fields and the
  answers so far (≤ 3), and the server sends REQUEST, CURRENT, ANSWERS and the
  existing skill names to the model. The third answer or *Draft now* forces
  the `Draft` output. It shares the reply semaphore with turns, times out like
  a turn, and needs Vicino on and the User's model key. The stub model asks two
  questions, then drafts numbered steps from the answers.
- UI: the dialog's top row is *Ask Vicino to draft a skill* (or *…improve this
  skill*) with Ask; a question shows its likely answers as buttons, an answer
  field and *Draft now*. Shown only when Vicino is on.

## Atomicity, concurrency, and retries

Each command runs in `monthly.write` under the Entity lock with an idempotency
key and `expected_revision`; a retry replays its outcome. A drafted
`save_skill` is validated by a rolled-back dry run, then checked again when
applied (stale revision, taken name). A Skill draft round writes nothing, so a
retry just asks again.

## Security and privacy

Skill text, by the owner or an agent, is model input that may have come from
elsewhere: it is fenced, cannot close its block, and is below the enforced
rules. The sidebar never treats tool data as a request to write a skill. Skill
text, draft requests, answers and drafts never appear in logs or spans: tool
names, the draft outcome, the answer count and timings only.
`tests/integration/test_trace_privacy.py` writes a canary skill over MCP and
sends a canary draft request.
