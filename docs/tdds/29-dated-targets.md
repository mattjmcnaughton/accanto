# 29 — Dated targets: balance targets on investments, target dates on goals

Status: Implemented
Updated: 2026-12-08

## Purpose and scope

The owner asked to know whether he is on track: "if I want to have $550,000 six
years from now and I'm saving $300 a month and there's a 3% growth rate, am I on
track or not?" Read with [CONTEXT.md](../../CONTEXT.md) (Balance target, Target
date, On-track check, Contribution target, Saving target), [TDD 09](09-agent-financial-math.md)
(growth, required contribution, rounding up) and [TDD 14](14-projections.md)
(investment assumptions).

Decided with the owner (2026-12-08): keep the investment Contribution target and
add the dated Balance target beside it; amounts are future (nominal) dollars
with a today's-dollars line; a saving goal shows what it takes to get there by
its date, the monthly amount needed and the gap, with no contribution field and
no Plan allocation deciding it.

Excluded: target markers on Projections, Home alerts and Notifications, Review
pace checks against recorded contributions, targets in today's dollars, cash
yield, the Plan allocation shown beside a goal's need.

## Data model

Migration `7j056`, additive, nothing backfilled, no new table (grants unchanged):

| Column | Type | Rule |
| --- | --- | --- |
| `investment.balance_target` | numeric(14,2), null | positive; set with its date or both null (check constraint) |
| `investment.balance_target_date` | date, null | within 100 years of the Entity's today |
| `saving_goal.target_date` | date, null | needs the goal's `target` (check constraint) |

Writes use the existing audited, idempotent commands (`create_/edit_investment`,
`create_/edit_saving_goal`). An edit that omits the fields keeps them; an
investment edit sending either writes both; clearing a goal's target clears its
date.

## On-track check

`domains/targets.dated_target_check` is pure and reuses `grow` and
`required_contribution`. Months are whole months from the Entity's today to the
date (at least one when the date is later this month).

- **Investment:** start = latest observation (none → `unknown`), monthly =
  expected contribution (annual ÷ 12, none when inactive), rate = expected
  return else the Entity default (`return_source`). Projected value on the date,
  `gap` = target − projected, `needed_monthly` (rounded up), `reached_on` at the
  expected contribution; `on_track` or `behind`.
- **Saving goal:** start = remaining saved; no growth, no projection;
  `in_progress` with `gap` and `needed_monthly`. Archived or inactive goals have
  none.
- Both: `reached` when start ≥ target; `missed` once the date passes short;
  `target_today` = target ÷ (1 + inflation)^(months/12).

Computed on each read, never stored. The investment list reads no extra SQL (it
already reads the latest observation); a savings write's snapshot reads the
Entity row once more for its time zone and inflation.

## Interfaces

- API: the fields and `target_check` on investment and savings reads and writes
  ([api.md](../api.md#projections)).
- Agent catalog and MCP: `list_destinations` and `list_savings` return the
  target, date and check; `save_destination` and `save_goal` accept them (shared
  DTOs), following the Agent mode.
- UI: a target block on investment and goal cards (heading, status chip, lines);
  Balance target fields in the investment dialog; a Target date field in the
  goal dialog.

## Verification

Unit tests against closed-form future values (the owner's example: from
$400,000, projected $501,225.67, $48,774.33 short, $919.89 a month); an
integration test for writes, omission, refusals, the default return and the
goal check; frontend tests for both cards and dialogs.
