# 30 — Inbox splits

Status: Implemented
Updated: 2026-12-12

## Purpose and scope

One charge often pays for two things, such as groceries and a gift in one store
receipt. YNAB splits already reach the Inbox as separate lines (TDD 02). This
lets the owner, or an agent, split a waiting item in Accanto so each part
records as its own actual entry. YNAB stays unsplit: Accanto only reads from it.

Excluded: writing splits back to YNAB as subtransactions (needs a write-scoped
token), splitting an item from an Entry schedule, a YNAB split line or a
recorded item, editing lines in place (unsplit and split again), proposal runs
that propose a split, split templates, and percentage or even splits.

## Workflows and domain rules

| Rule | Source | Enforcement | Verification |
| --- | --- | --- | --- |
| Lines are 2 to 20 positive exact-cent amounts that add up exactly to the item; each takes its sign | Constitution §1 (exact money) | Pure `domains.inbox.split_amounts`; `SplitInput` | `tests/unit/test_inbox.py` |
| Only a waiting, whole transaction from a source splits | CONTEXT.md, Inbox split | `transition(…, "split")`; `services.inbox.write_split` | `test_inbox_splits.py` |
| A split stages lines the way a YNAB split does | TDD 02 | Lines get `parent_ref` = original `source_ref` and `source_ref` `<original>~<n>`, the original's facts and note; the original gets status `split` and loses its proposal | `test_inbox_splits.py` |
| The source stays the truth | TDD 02, F7 | `synced_status`: an economic change returns a `split` original to waiting, a delete removes it; either way its local lines get the deleted rule (waiting lines removed, recorded ones conflict). A YNAB split of it marks it removed, so its local lines follow | `test_inbox_splits.py` |
| Unsplit only while no line is recorded | Entries are never edited by inbox state | `split_recorded` rejection | `test_inbox_splits.py` |
| Agents split under Agent mode | TDD 03 | `split_inbox_item`, `unsplit_inbox_item` catalog writes | `test_inbox_splits.py` (Ask first drafts a Pending change the owner applies), `test_tool_catalog.py` |

## Implementation and data

- Migration `7k057`: adds `split` to `staged_transaction_status_check`. Writes
  no data, adds no table, so runtime grants are unchanged. Downgrade deletes
  local lines of split originals and returns them to waiting.
- Rollback compatibility: the 7j056 app on a 7k057 database would list split
  originals beside their lines; downgrade first.
- `GET /inbox` hides `split` originals by default, like `removed`. Waiting
  counts, Inbox zero and pairs already count only `waiting`.
- Categorizer: each line is an ordinary item. Agents see `split_total`, and the
  proposer prompt and HISTORY carry `split_of`, the whole transaction's amount.
- Inbox: `S` or the Split field opens a line editor that shows what is left to
  split; the split's group row says where it was split and offers Unsplit.

## Review and funding

Each line records an ordinary entry on the original's date, so Review and
Activity count each part under its own category and funding origin. Every
entry still has exactly one funding origin.
