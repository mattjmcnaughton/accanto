# 31 — Wish list: ranked wants, promoted to saving goals and marked bought

Status: Implemented
Updated: 2026-12-28

## Purpose and scope

The owner asked for a wish list: things he wants to buy with what they cost,
organized into groups such as Watches, ranked within a group and across the
board, and promotable into savings. Read with [CONTEXT.md](../../CONTEXT.md)
(Wish list, Wish list item, Cost, Wish list group, Overall rank, Group rank,
Promotion, Promoted item, Purchased item, Purchase date, Reflection; "Wish
list — agreed direction") and
[TDD 29](29-dated-targets.md) (Target date, On-track check).

Decided with the owner (2026-12-28): a group's order follows the one Overall
rank ("like recruiting rankings: the #3 quarterback who becomes #2 takes at
least the passed quarterback's overall rank"); promoted items stay visible on
the wish list; the wish list is its own screen next to Savings. Later the same day he asked to
mark items purchased and to keep a general reflection section on them: free-form
notes added at any time, replacing the earlier 1-, 3- and 12-month checkpoints,
with no reminders.

Excluded, deferred: reflection checkpoints or reminders, links fetched for
prices, images, several lists, suggesting a Plan allocation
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
| Marking bought takes an open or promoted item out of the rank and records nothing financial | CONTEXT Purchased item | purchase | Service sets `purchased_on`, clears `position`; no entry, goal or savings write; check `wish_list_item_state` (position null ⇔ promoted or purchased) | Integration: ranks close up; promoted goal unchanged |
| Purchase date is today or earlier in the Entity time zone | CONTEXT Purchase date | purchase | Pure `purchase_date` (`invalid_wish_list`, 422) | Integration: a future date refused |
| A purchased item is read-only apart from its date and reflections | CONTEXT Purchased item | edit, delete, rank, promote | Service rejects `wish_list_item_purchased` (409) | Integration |
| Undo is refused while reflections exist; an undone open item rejoins the bottom, a promoted one stays promoted | CONTEXT Purchased item | purchase (`purchased_on: null`) | Service checks reflections (`wish_list_item_has_reflections`, 409) | Integration: undo after deleting the reflection lands at the bottom |
| Reflections only on purchased items, free-form, 1–4,000 characters | CONTEXT Reflection | create, edit, delete reflection | Service (`wish_list_item_not_purchased`, 409); `clean_reflection`; check on `body` length | Integration; MCP save and delete |

## Implementation and data

Migration `7l058` (two tables, additive): `wish_list_group(entity_id, name,
revision)` and `wish_list_item(entity_id, name, cost, wish_list_group_id, note,
position, saving_goal_id, promoted_at, revision)` with composite Entity foreign
keys, so an item names only its Entity's group and goal.

Migration `7m059` (additive): `wish_list_item.purchased_on` (date), the check
`wish_list_item_open_or_promoted` replaced by `wish_list_item_state` (goal ⇔
promoted time; position null ⇔ promoted or purchased; position ≥ 1), and the
table `wish_list_reflection(entity_id, wish_list_item_id, body, revision,
created_at)` with a composite Entity foreign key to its item.

- Domain: `domains/wish_list.py` (names, notes, `move_overall`,
  `move_in_group`, `group_ranks`).
- Service: `services/wish_list.py`, dispatched from `services.monthly.write`
  (`create_/edit_/delete_wish_list_group`, `create_/edit_/delete_/rank_/
  promote_/purchase_wish_list_item`, `create_/edit_/delete_wish_list_reflection`).
  Promotion passes the account's current revision to
  the existing goal command and reads the goal it inserted.
- API: `/api/entities/{id}/wish-list` ([api.md](../api.md#wish-list)).
- Agent catalog and MCP: `list_wish_list` reads; `save_wish_list_group`,
  `delete_wish_list_group`, `save_wish_list_item`, `delete_wish_list_item`,
  `rank_wish_list_item`, `promote_wish_list_item`, `mark_wish_list_purchased`,
  `save_wish_list_reflection` and `delete_wish_list_reflection` follow the
  Agent mode; names, notes and reflections are untrusted.
- UI: the Wish list screen (`#/wishlist`, Balances, after Savings) with Overall
  and By group views, drag and up/down buttons, item, group and Promote dialogs,
  the Promoted to savings cards with Bought it, and the Purchased section with
  free-form reflections and an Edit purchase dialog (date and undo).

The read is constant in SQL statements as the list grows; it replays savings
history once, only when some item is promoted, to show the goals' remaining
saved. Reflections load in one more statement, only when some item is
purchased.

## Atomicity, concurrency, and retries

Every write runs under the Entity lock with the shared retry identity and
audit. Item and group edits check `expected_revision`; ranking checks the moved
item's revision and bumps only it (other items' positions move without a
revision change). A retried promotion returns its recorded response and creates
no second goal. Reflections are edited and deleted by revision; adding one and
undoing the purchase both run under the Entity lock, so a reflection never
lands on an item whose purchase was just undone.

## Verification

`tests/unit/test_wish_list.py`, `tests/integration/test_wish_list.py` (API,
retries, stale revisions, cross-Entity refusal, read cost, MCP list and a
pending write), `features/wishList/WishList.test.tsx`, and the E2E journey step
that groups, ranks, promotes, marks an item bought and adds a reflection.

## Delivery and compatibility

Two new tables; reapply the runtime grants. `7k057` code never reads them, so
rolling the app back is safe; the downgrade drops the wish list (and leaves the
promoted goals, which are ordinary goals).

`7m059` adds a column, a table and a looser check that every `7l058` row already
meets; reapply the grants for `wish_list_reflection` and its sequence. `7l058`
code ignores both, so rolling the app back is safe, though it would show a
purchased item as promoted or open without a rank. Its downgrade deletes
reflections and purchased items (to restore the stricter check), so never run
it on data that matters.
