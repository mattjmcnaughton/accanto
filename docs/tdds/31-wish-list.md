# 31 — Wish list: ranked wants promoted to saving goals

Status: Implemented
Updated: 2026-12-28

## Purpose and scope

The owner asked for a wish list: things he wants to buy with what they cost,
organized into groups such as Watches, ranked within a group and across the
board, and promotable into savings. Read with [CONTEXT.md](../../CONTEXT.md)
(Wish list, Wish list item, Cost, Wish list group, Overall rank, Group rank,
Promotion, Promoted item; "Wish list — agreed direction") and
[TDD 29](29-dated-targets.md) (Target date, On-track check).

Decided with the owner (2026-12-28): a group's order follows the one Overall
rank ("like recruiting rankings: the #3 quarterback who becomes #2 takes at
least the passed quarterback's overall rank"); promoted items stay visible on
the wish list; the wish list is its own screen next to Savings.

Excluded, deferred: marking items purchased and the 1-, 3- and 12-month
Reflections the owner asked for (terms recorded as deferred in CONTEXT.md),
links fetched for prices, images, several lists, suggesting a Plan allocation
at promotion, undoing a promotion, Home or Notification prompts.

## Workflows and domain rules

| Rule | Source | Commands | Enforcement | Verification |
| --- | --- | --- | --- | --- |
| Items hold no money and enter no total | CONTEXT Wish list | all | No link to entries, Plans or Reviews; `total` is a read-only sum of open costs | Integration: totals; Review untouched in E2E |
| Cost is positive USD | CONTEXT Cost | create, edit | DTO and service (`money`, > 0); check `cost > 0` | Integration: 0, −5, 12.345 refused |
| One Overall rank, 1..n, no gaps | CONTEXT Overall rank | create (bottom), delete, rank, promote | Service rewrites positions under the Entity lock; deferred unique `(entity_id, position)` | Integration: ranks after delete and promote |
| Group rank is the Overall rank filtered | CONTEXT Group rank | rank (`group_rank`) | Pure `move_in_group` swaps the group's slots; never stored | Unit: asymmetric order; integration: Chronograph takes #4 |
| Group names unique ignoring case | CONTEXT Wish list group | create, rename | Service check (409) and unique index on `lower(name)` | Integration: "watches" refused |
| Deleting a group ungroups its items in place | CONTEXT Wish list group | delete group | Service nulls the link, then deletes | Integration: order unchanged |
| Promotion creates one finite goal and closes the item together | CONTEXT Promotion | promote | `write_savings("create_saving_goal")` and the item update in one transaction; check that an item is open (position) xor promoted (goal, time) | Integration: refused date creates no goal; retry creates one |
| A promoted item is read-only | CONTEXT Promoted item | edit, delete, rank, promote | Service rejects `wish_list_item_promoted` (409) | Integration |

## Implementation and data

Migration `7l058` (two tables, additive): `wish_list_group(entity_id, name,
revision)` and `wish_list_item(entity_id, name, cost, wish_list_group_id, note,
position, saving_goal_id, promoted_at, revision)` with composite Entity foreign
keys, so an item names only its Entity's group and goal.

- Domain: `domains/wish_list.py` (names, notes, `move_overall`,
  `move_in_group`, `group_ranks`).
- Service: `services/wish_list.py`, dispatched from `services.monthly.write`
  (`create_/edit_/delete_wish_list_group`, `create_/edit_/delete_/rank_/
  promote_wish_list_item`). Promotion passes the account's current revision to
  the existing goal command and reads the goal it inserted.
- API: `/api/entities/{id}/wish-list` ([api.md](../api.md#wish-list)).
- Agent catalog and MCP: `list_wish_list` reads; `save_wish_list_group`,
  `delete_wish_list_group`, `save_wish_list_item`, `delete_wish_list_item`,
  `rank_wish_list_item` and `promote_wish_list_item` follow the Agent mode;
  names and notes are untrusted.
- UI: the Wish list screen (`#/wishlist`, Balances, after Savings) with Overall
  and By group views, drag and up/down buttons, item, group and Promote dialogs,
  and the Promoted to savings cards.

The read is constant in SQL statements as the list grows; it replays savings
history once, only when some item is promoted, to show the goals' remaining
saved.

## Atomicity, concurrency, and retries

Every write runs under the Entity lock with the shared retry identity and
audit. Item and group edits check `expected_revision`; ranking checks the moved
item's revision and bumps only it (other items' positions move without a
revision change). A retried promotion returns its recorded response and creates
no second goal.

## Verification

`tests/unit/test_wish_list.py`, `tests/integration/test_wish_list.py` (API,
retries, stale revisions, cross-Entity refusal, read cost, MCP list and a
pending write), `features/wishList/WishList.test.tsx`, and the E2E journey step
that groups, ranks and promotes.

## Delivery and compatibility

Two new tables; reapply the runtime grants. `7k057` code never reads them, so
rolling the app back is safe; the downgrade drops the wish list (and leaves the
promoted goals, which are ordinary goals).
