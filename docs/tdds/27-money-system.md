# 27 — Money system

Status: Implemented
Updated: 2026-11-28

## Purpose and scope

The owner wants one place to write down how their money works and why: how
accounts flow, rules of thumb, giving principles and why they budget the way
they do, and to keep each version as it changes. A Money system
([CONTEXT.md](../../CONTEXT.md)) is one Markdown document per Entity, saved as
numbered, immutable versions that can be read and compared newest first, each
linking the Routines ([TDD 13](13-routines.md)) that carry it out. Agreed with
the owner on 2026-11-28 from a Storybook mockup.

It differs from AGENT.md ([TDD 10](10-agent-md-interview.md)): AGENT.md is
trusted instructions telling agents how to behave, which only the owner changes.
The Money system is the owner's notes; agents read it as untrusted data, never as
instructions, so an agent may save a version under the Agent mode.

Excluded: several documents per Entity; editing or deleting a saved version;
reading it into every Vicino turn (the agent calls `get_money_system` when it is
relevant); a server-side diff (the UI diffs two versions it has read).

## Workflows and domain rules

| Rule (domain name) | Authoritative source | Commands affected | Enforcement | Verification |
| --- | --- | --- | --- | --- |
| A saved version is never changed or removed | CONTEXT.md, Money system | save | Append-only insert; `BEFORE UPDATE OR DELETE` triggers on both tables | Integration: UPDATE and DELETE raise |
| Each save is the next number; saving over a newer version is stale | Constitution §7 | save | `expected_number` checked under the Entity lock; unique `(entity_id, number)` | Integration: `stale_revision` |
| Linked Routines belong to the Entity; archived ones stay linked | CONTEXT.md, Routine | save, read | Lookup scoped to the Entity; composite FKs | Integration: another Entity's Routine is `record_not_found` |
| Agents read it as data and save it under the Agent mode | PRD 02, TDD 03 | `get_money_system`, `save_money_system_version` | `Untrusted` body; `gated` write | Integration: Read only 403, Ask first pending, Apply directly recorded via `mcp` |

Not a financial record: it changes no amount, Plan or total. Saves are audited
and retry-safe through `services.monthly.write`.

## Implementation and data

- Migration `7f052` (after `7e051`): `money_system_version` (number, body ≤ 20,000
  characters, note ≤ 200, `created_by`, `created_interface`, `created_at`) and
  `money_system_version_routine`, both immutable by trigger. Runtime grants:
  `SELECT, INSERT` only, plus the identity sequence.
- API: `/api/entities/{id}/money-system` ([docs/api.md](../api.md#money-system)).
- Agent and MCP: `get_money_system` reads (latest or `number`); 
  `save_money_system_version` follows the Agent mode. Vicino's prompt says to read
  it when the owner's intent matters and that it is data, not instructions.
- UI: a Money system screen under Planning: the latest version rendered, History
  (newest first, with who and through what it was saved), a version view, a line
  Compare of any two versions including Routines linked and unlinked, and an
  editor that saves the next version.

## Atomicity, concurrency, and retries

Saves run under the Entity row lock with an idempotency key; the version, its
links and its audit record commit together. Two concurrent saves from the same
version: the second is `stale_revision`.

## Verification

`tests/integration/test_money_system.py` (real PostgreSQL: API, retries, stale
saves, Entity scoping, triggers, constant SQL for 2 and 22 versions, tools under
each Agent mode), the tool catalog unit test, the workspace navigation test, and
Storybook stories on synthetic data.
