/**
 * A stateful, synthetic Money system for stories: four versions of an invented household's
 * notes, linked to the synthetic routines. Saving in a story adds a version until it reloads.
 */
import { http, HttpResponse, delay } from "msw";
import type { LinkedRoutine, Version, VersionInput } from "../../lib/moneySystem";
import { ROUTINE_IDS } from "./routines";

const route = "/api/entities/:entity/money-system";
const saturday: LinkedRoutine = {
  uuid: ROUTINE_IDS.saturday,
  name: "Saturday money check",
  active: true,
};
const monthly: LinkedRoutine = { uuid: ROUTINE_IDS.monthly, name: "Monthly review", active: true };

const v1 = `## How money flows
- Both paychecks land in Shared checking.
- Fixed costs are paid from Shared checking.

## Rules of thumb
- Keep one month of fixed costs as a buffer.`;

const v2 = `## How money flows
- Both paychecks land in Shared checking.
- On the 1st, fixed costs move to the Bills account.
- Each of us gets $300 a month of guilt-free spending.

## Rules of thumb
- Keep one month of fixed costs as a buffer.
- Anything over $500 waits 48 hours.`;

const v3 = `## How money flows
- Both paychecks land in Shared checking.
- On the 1st, fixed costs move to the Bills account.
- Each of us gets $300 a month of guilt-free spending.

## Rules of thumb
- Keep three months of fixed costs in the emergency fund.
- Anything over $500 waits 48 hours.

## Giving
- Give 10% first, before saving.`;

const v4 = `## How money flows
- Both paychecks land in Shared checking.
- On the 1st, fixed costs move to the Bills account.
- Each of us gets $350 a month of guilt-free spending.

## Rules of thumb
- Keep three months of fixed costs in the emergency fund.
- Anything over $500 waits 48 hours.
- Raises go half to investing, half to spending.

## Giving
- Give 10% first, before saving.
- Pick one new local recipient each year.

## Why we budget this way
We want to spend without guilt on what we care about, and not think about the rest.`;

function seed(): Version[] {
  const version = (
    number: number,
    body: string,
    note: string,
    saved_at: string,
    routines: LinkedRoutine[],
    agent = false,
  ): Version => ({
    number,
    body,
    note,
    saved_at,
    saved_by: "sam@example.test",
    interface: agent ? "agent" : "browser",
    routines,
  });
  return [
    version(4, v4, "Raised guilt-free spending; added why", "2026-11-02T15:00:00Z", [
      saturday,
      monthly,
    ]),
    version(
      3,
      v3,
      "Bigger emergency fund; giving section",
      "2026-08-30T15:00:00Z",
      [saturday, monthly],
      true,
    ),
    version(2, v2, "Bills account and the 48-hour rule", "2026-04-12T15:00:00Z", [saturday]),
    version(1, v1, "", "2026-01-04T15:00:00Z", []),
  ];
}

/** The seeded read, for stories that only read it. */
export const moneySystemRead = () => {
  const versions = seed();
  return {
    latest: versions[0],
    versions: versions.map(({ body: _b, routines: _r, ...rest }) => rest),
  };
};

export function moneySystemApi({ empty = false }: { empty?: boolean } = {}) {
  let versions = empty ? [] : seed();
  const summary = ({ body: _b, routines: _r, ...rest }: Version) => rest;
  return {
    reset: () => {
      versions = empty ? [] : seed();
    },
    handlers: [
      http.get(route, async () => {
        await delay(150);
        return HttpResponse.json({
          latest: versions[0] ?? null,
          versions: versions.map(summary),
          count: versions.length,
        });
      }),
      http.get(`${route}/versions/:number`, async ({ params }) => {
        await delay(100);
        const found = versions.find((v) => v.number === Number(params.number));
        return found
          ? HttpResponse.json(found)
          : HttpResponse.json(
              { detail: { code: "not_found", message: "No such version." } },
              { status: 404 },
            );
      }),
      http.post(`${route}/versions`, async ({ request }) => {
        const body = (await request.json()) as VersionInput;
        const known = [saturday, monthly];
        const saved: Version = {
          number: (versions[0]?.number ?? 0) + 1,
          body: body.body,
          note: body.note,
          saved_at: new Date().toISOString(),
          saved_by: "sam@example.test",
          interface: "browser",
          routines: known.filter((r) => body.routine_ids.includes(r.uuid)),
        };
        versions = [saved, ...versions];
        return HttpResponse.json(saved, { status: 201 });
      }),
    ],
  };
}
