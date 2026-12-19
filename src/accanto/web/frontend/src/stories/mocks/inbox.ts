/**
 * A stateful, synthetic Transactions inbox for stories: reads and every inbox command, so keys
 * pressed in Storybook really record, skip and undo. The checks here only imitate the server's
 * record command closely enough to show its rejections; the backend is the authority.
 */
import { http, HttpResponse, delay } from "msw";
import type {
  Completion,
  ProposalRun,
  StagedTransaction,
  TransactionSource,
} from "../../lib/inbox";
import type { Activity } from "../../lib/monthly";
import * as data from "./fixtures";

const entity = "/api/entities/:entity";
const SOURCE = "0b5e7c1d-0000-4000-8000-00000000a001";
export const IDS = {
  primaryPay: "8fa97fe8-4901-41cc-8796-cf84eaf97119",
  rent: "6e8226b8-189a-433f-b49b-37865af43cf5",
  kitchen: "adfc1a96-d20b-42f9-b488-c0d1f2f0fa00",
  tripGoal: "470c29f0-b477-4fc8-bfa1-aa1f14e81676",
  travelUnallocated: "a3f961ab-8b03-4932-8072-769a49a2b7ed",
  outfittersPurchase: "c0ffee00-0000-4000-8000-00000000b001",
  bookshopEntry: "c0ffee00-0000-4000-8000-00000000b002",
};
const AGENT = {
  user_id: data.session.user.id,
  interface: "direct_api",
  at: "2026-11-20T14:05:00Z",
};

let serial = 0;
function staged(
  date: string,
  amount: string,
  payee: string,
  category: string | null,
  extra: Partial<StagedTransaction> = {},
  proposal?: Completion & { rationale: string },
): StagedTransaction {
  serial += 1;
  const n = String(serial).padStart(4, "0");
  return {
    id: `5ea9ed00-0000-4000-8000-00000000${n}`,
    source_id: SOURCE,
    source_ref: `tx-${n}`,
    parent_ref: null,
    split: null,
    account_ref: "acc-checking",
    account_name: "Example Checking",
    financial_date: date,
    amount,
    payee,
    source_category: category ? { id: `cat-${category}`, name: category } : null,
    memo: null,
    kind: "ordinary",
    cleared: true,
    approved: true,
    deleted_in_source: false,
    status: "waiting",
    actual_entry_id: null,
    rejection: null,
    changed_after_staging: false,
    proposal: proposal ?? null,
    proposal_rejection: null,
    proposed_by: proposal ? AGENT : null,
    note: "",
    noted_at: null,
    staged_at: "2026-11-20T13:00:00Z",
    revision: proposal ? 2 : 1,
    ...extra,
  };
}

/** The mockup's kinds of transaction, with proposals an agent set through the API. */
export function seedInbox(): StagedTransaction[] {
  serial = 0;
  const split = { parent_ref: "tx-split", split: { lines: 3, total: "-212.40" } };
  return [
    staged(
      "2026-10-28",
      "-46.50",
      "Sample Pharmacy",
      "Health",
      { changed_after_staging: true },
      {
        category: "spending",
        rationale: "Pharmacy purchases have been guilt-free spending.",
      },
    ),
    staged(
      "2026-10-30",
      "-15.99",
      "Example Streaming",
      "Subscriptions",
      {},
      {
        category: "fixed_cost",
        assignment: "unassigned",
        rationale: "A monthly subscription; no Fixed cost matches it yet.",
      },
    ),
    staged(
      "2026-11-02",
      "-84.37",
      "Sample Street Market",
      "Groceries",
      {},
      {
        category: "spending",
        rationale: "Groceries are guilt-free spending.",
      },
    ),
    staged("2026-11-03", "-37.15", "Placeholder Hardware", "Home Maintenance"),
    staged("2026-11-03", "-129.00", "Example Outfitters", "Clothing", {
      status: "recorded",
      actual_entry_id: IDS.outfittersPurchase,
    }),
    staged(
      "2026-11-04",
      "-6.50",
      "Example Coffee Cart",
      "Dining Out",
      {},
      {
        category: "spending",
        rationale: "Dining out has always been guilt-free spending.",
      },
    ),
    staged(
      "2026-11-05",
      "-386.40",
      "Mock Air Tickets",
      "Vacation",
      {},
      {
        category: "spending",
        funding: IDS.tripGoal,
        rationale: "Trip costs are paid from the Mountain trip goal.",
      },
    ),
    staged(
      "2026-11-06",
      "-640.00",
      "Sample Plumbing Co",
      "Home Repair",
      {
        proposal_rejection: {
          code: "invalid_savings",
          message:
            "Fixture travel · Unallocated has $400.00 saved, and this outflow needs $640.00. Shortfall: $240.00.",
        },
      },
      {
        category: "spending",
        funding: IDS.travelUnallocated,
        rationale: "Repairs come from savings when a goal can cover them.",
      },
    ),
    staged("2026-11-07", "-24.00", "Example Bookshop", "Books", {
      status: "conflict",
      deleted_in_source: true,
      actual_entry_id: IDS.bookshopEntry,
    }),
    staged("2026-11-09", "48.00", "Example Outfitters", "Clothing", { memo: "Store return" }),
    staged(
      "2026-11-13",
      "3100.00",
      "Demo Payroll Co",
      "Inflow: Ready to Assign",
      {},
      {
        category: "income",
        assignment: IDS.primaryPay,
        rationale: "Payroll from this payee is Primary pay.",
      },
    ),
    staged("2026-11-13", "85.00", "Placeholder Pay App", "Inflow: Ready to Assign"),
    staged("2026-11-14", "-150.40", "Sample Warehouse Club", "Groceries", split, {
      category: "spending",
      rationale: "Groceries are guilt-free spending.",
    }),
    staged("2026-11-14", "-32.00", "Sample Warehouse Club", "Household Goods", split, {
      category: "spending",
      rationale: "Household goods are guilt-free spending.",
    }),
    staged(
      "2026-11-14",
      "-30.00",
      "Sample Warehouse Club",
      "Charity",
      { ...split, memo: "Register round-up" },
      {
        category: "giving",
        assignment: IDS.kitchen,
        rationale: "Round-ups go to the community kitchen.",
      },
    ),
    staged(
      "2026-11-15",
      "-500.00",
      "Transfer: Example Savings",
      null,
      { kind: "transfer_on_budget", memo: "Example Checking to Example Savings" },
      { skip: true, rationale: "Both accounts are imported; this moves existing money." },
    ),
    staged(
      "2026-11-16",
      "-1240.18",
      "Payment: Sample Rewards Card",
      null,
      { kind: "card_payment" },
      { skip: true, rationale: "The card's purchases are their own items." },
    ),
    staged("2026-11-17", "-400.00", "Transfer: Sample Brokerage", null, {
      kind: "transfer_tracking",
      memo: "Example Checking to Sample Brokerage (tracking)",
    }),
    staged(
      "2026-11-19",
      "-2100.00",
      "Example Property Co",
      "Rent",
      {},
      {
        category: "fixed_cost",
        assignment: IDS.rent,
        rationale: "The landlord's payee is the Rent fixed cost.",
      },
    ),
    staged(
      "2026-11-20",
      "-58.20",
      "Example Bistro",
      "Dining Out",
      { approved: false, cleared: false },
      { category: "spending", rationale: "Dining out is guilt-free spending." },
    ),
  ].map((it) => ({
    ...it,
    source_ref: it.parent_ref ? `${it.parent_ref}:${it.source_ref}` : it.source_ref,
  }));
}

const entry = (uuid: string, date: string, amount: string, note: string): Activity => ({
  uuid,
  financial_date: date,
  category: "spending",
  amount,
  source_id: null,
  fixed_cost_id: null,
  fixed_cost_name: null,
  debt_account_id: null,
  note,
  revision: 1,
  is_adjustment: false,
  funding_origin: "income",
  saving_goal_id: null,
  funding_goal_id: null,
  is_refund: false,
  refund_of: null,
  remaining_refundable: amount,
});
const seedActivity = () => [
  ...data.activity,
  entry(IDS.outfittersPurchase, "2026-11-03", "129.00", "Example Outfitters"),
  entry(IDS.bookshopEntry, "2026-11-07", "24.00", "Example Bookshop"),
];
export const source: TransactionSource = {
  id: SOURCE,
  kind: "ynab",
  name: "Fixture household plan",
  external_ref: "plan-fixture",
  start_date: "2026-10-01",
  connected: true,
  synced: true,
  last_synced_at: "2026-11-20T13:00:00Z",
  accounts: [{ id: "acc-checking", name: "Example Checking" }],
  waiting: 0,
  revision: 2,
};

const saved = Object.fromEntries(
  data.savingsAccounts.flatMap((a) =>
    a.goals.map((g) => [
      g.uuid,
      { name: `${a.name} · ${g.name}`, saved: Number(g.remaining_saved) },
    ]),
  ),
);
const reject = (status: number, code: string, message: string) =>
  HttpResponse.json({ detail: { code, message } }, { status });
const usd = (n: number) => `$${n.toFixed(2)}`;

/** Handlers over one in-memory inbox; pass items to start from another state. */
/** Synthetic YNAB accounts for setup stories; more than fit on one screen. */
export const manyAccounts = Array.from({ length: 28 }, (_, i) => ({
  id: `acc-${i}`,
  name: `${["Example Checking", "Sample Card", "Fixture Savings", "Mock Brokerage"][i % 4]} ${i + 1}`,
  type: ["checking", "creditCard", "savings", "otherAsset"][i % 4],
  on_budget: i % 4 !== 3,
  closed: false,
  selected: false,
}));

/**
 * The "Payroll 401(k)" schedule's two waiting items for Oct 30, with their planned proposals,
 * and the paycheck YNAB synced on Oct 28: the deposit and the schedule's income pair (TDD 18).
 */
export function scheduledPayday(): StagedTransaction[] {
  const schedule = {
    schedule_id: "5c4e0000-0000-4000-8000-000000000001",
    name: "Payroll 401(k)",
    scheduled_on: "2026-10-30",
  };
  const from = (n: string, amount: string, memo: string, proposal: Completion) => ({
    ...staged(
      "2026-10-30",
      amount,
      "Payroll 401(k)",
      null,
      {},
      {
        ...proposal,
        rationale: "Planned by this schedule.",
      },
    ),
    id: `5ea9ed00-0000-4000-8000-00000000f00${n}`,
    source_id: null,
    source_ref: `line-${n}`,
    account_name: "Payroll 401(k)",
    memo,
    schedule,
    proposed_by: { ...AGENT, interface: "schedule" },
  });
  const pay = from("1", "1200.00", "401(k) deferral", {
    category: "income",
    assignment: IDS.primaryPay,
  });
  const fund = from("2", "-1200.00", "401(k) contribution", {
    category: "investing",
    assignment: "848f2d7d-0096-42de-a4e1-c492fba6f588",
    funding: "income",
  });
  const deposit = {
    ...staged("2026-10-28", "1200.00", "Example Employer Payroll", "Inflow: Ready to Assign"),
    id: "5ea9ed00-0000-4000-8000-00000000f003",
    source_ref: "tx-f003",
  };
  const pairOf = (it: StagedTransaction) => ({
    item_id: it.id,
    status: it.status,
    from_schedule: Boolean(it.schedule),
    payee: it.payee,
    financial_date: it.financial_date,
    amount: it.amount,
  });
  return [{ ...deposit, pair: pairOf(pay) }, { ...pay, pair: pairOf(deposit) }, fund];
}

/** What the stand-in agent proposes for an item without a proposal. */
function agentProposal(it: StagedTransaction): Completion & { rationale: string } {
  if (Number(it.amount) > 0)
    return { rationale: "Not sure: an inflow with no memo. Income, or a refund to link?" };
  if (it.kind === "transfer_tracking")
    return { rationale: "Not sure: a transfer to a tracking account. Is it an investment?" };
  return { category: "spending", rationale: "Hardware has been guilt-free spending." };
}

/** Every waiting item with a proposal, as after a finished proposal run. */
export function proposedInbox(): StagedTransaction[] {
  return seedInbox().map((it) =>
    it.status === "waiting" && !it.proposal
      ? { ...it, proposal: agentProposal(it), proposed_by: AGENT_RUN, revision: it.revision + 1 }
      : it,
  );
}
const AGENT_RUN = { ...AGENT, interface: "agent" };

export function inboxApi(
  items: StagedTransaction[] = seedInbox(),
  sources = [source],
  {
    syncDelay = 400,
    run = "none",
    blocked = null,
  }: {
    syncDelay?: number | "infinite";
    /** Why the agent cannot propose, such as "read_only". */
    blocked?: string | null;
    /** The proposal run: none yet, held mid-way, interrupted, or finished. */
    run?: "none" | "held" | "interrupted" | "done";
  } = {},
) {
  const state = {
    items: structuredClone(items),
    activity: seedActivity() as Array<Activity & { deleted_at?: string | null }>,
    run: (run === "none"
      ? null
      : {
          id: "run-1",
          state: run === "held" ? "running" : run === "interrupted" ? "failed" : "succeeded",
          steps: 1,
          counts: {},
          error_code: run === "interrupted" ? "interrupted" : null,
          started_at: "2026-11-20T14:00:00Z",
          finished_at: null,
        }) as ProposalRun["run"],
  };
  const runView = (): ProposalRun => {
    const waiting = state.items.filter((i) => i.status === "waiting");
    const proposed = waiting.filter((i) => i.proposal);
    return {
      run: state.run,
      waiting: waiting.length,
      proposed: proposed.length,
      needs_you: proposed.filter((i) => !i.proposal?.category && !i.proposal?.skip).length,
      chunk: 25,
      blocked,
    };
  };
  /** One step of the stand-in run per poll: the next 25 waiting items without a proposal. */
  function step() {
    if (state.run?.state !== "running" || run === "held") return;
    const next = state.items.filter((i) => i.status === "waiting" && !i.proposal).slice(0, 25);
    for (const it of next) bump(it, { proposal: agentProposal(it), proposed_by: AGENT_RUN });
    if (next.length < 25) state.run = { ...state.run, state: "succeeded" };
  }
  const find = (id: string) => state.items.find((i) => i.id === id);
  function noteOne(it: StagedTransaction | undefined, revision: unknown, note: string) {
    if (!it) return { status: 404, code: "record_not_found", message: "Record is unavailable." };
    if (!["waiting", "skipped"].includes(it.status))
      return {
        status: 409,
        code: "inbox_status",
        message: "This item is recorded. Its note is on the actual entry.",
      };
    if (revision !== it.revision)
      return { status: 409, code: "stale_revision", message: "Reload and reconcile." };
    bump(it, { note, noted_at: note ? new Date().toISOString() : null });
    return { ok: true as const, item: it };
  }
  const bump = (it: StagedTransaction, changes: Partial<StagedTransaction>) =>
    Object.assign(it, changes, { revision: it.revision + 1 });

  function recordOne(it: StagedTransaction | undefined, body: Record<string, unknown>) {
    if (!it) return { status: 404, code: "record_not_found", message: "Record is unavailable." };
    if (it.status !== "waiting")
      return { status: 409, code: "inbox_status", message: "This item is already recorded." };
    if (body.expected_revision !== it.revision)
      return { status: 409, code: "stale_revision", message: "Reload and reconcile." };
    const c = (body.completion as Completion | undefined) ?? it.proposal ?? {};
    const amount = Number(it.amount);
    const fail = (code: string, message: string) => {
      it.rejection = { code, message };
      return { status: 422, code, message };
    };
    if (!c.category && !c.refund_of) return fail("needs_choice", "Choose a category.");
    if (c.refund_of) {
      const purchase = state.activity.find((e) => e.uuid === c.refund_of);
      const left = Number(purchase?.remaining_refundable ?? 0);
      if (!purchase || left < amount)
        return fail(
          "invalid_refund",
          `Refunds exceed the purchase by ${usd(amount - left)}. Remaining refundable: ${usd(left)}.`,
        );
      purchase.remaining_refundable = (left - amount).toFixed(2);
    } else if (c.funding && c.funding !== "income") {
      const goal = saved[c.funding];
      if (goal && goal.saved < -amount)
        return fail(
          "invalid_savings",
          `${goal.name} has ${usd(goal.saved)} saved, and this outflow needs ${usd(-amount)}. Shortfall: ${usd(-amount - goal.saved)}.`,
        );
    }
    const uuid = crypto.randomUUID();
    const recorded: Activity = {
      ...entry(
        uuid,
        c.financial_date ?? it.financial_date,
        Math.abs(amount).toFixed(2),
        [it.payee, it.memo, it.note].filter(Boolean).join(" · "),
      ),
      category: c.refund_of ? "spending" : (c.category ?? "spending"),
      refund_of: c.refund_of ?? null,
    };
    state.activity.push(recorded);
    bump(it, { status: "recorded", actual_entry_id: uuid, rejection: null });
    return { ok: true as const, item: it, entry: recorded };
  }

  return [
    http.get(`${entity}/inbox/proposal-run`, () => {
      step();
      return HttpResponse.json(runView());
    }),
    http.post(`${entity}/inbox/proposal-run`, async () => {
      await delay(200);
      state.run = {
        id: crypto.randomUUID(),
        state: "running",
        steps: 0,
        counts: {},
        error_code: null,
        started_at: "2026-11-20T14:00:00Z",
        finished_at: null,
      };
      return HttpResponse.json(runView(), { status: 202 });
    }),
    http.delete(`${entity}/inbox/proposal-run`, () => {
      if (state.run) state.run = { ...state.run, state: "cancelled" };
      return HttpResponse.json(runView());
    }),
    http.get(`${entity}/inbox`, () =>
      HttpResponse.json(state.items.filter((i) => !["removed", "split"].includes(i.status))),
    ),
    http.get(`${entity}/inbox/linked-entries`, () => {
      const items = state.items.filter((i) => i.status !== "removed");
      const entries = state.activity.filter(
        (e) => !e.deleted_at && items.some((i) => i.actual_entry_id === e.uuid),
      );
      const purchases = state.activity.filter(
        (e) =>
          !e.deleted_at &&
          (items.some((i) => i.proposal?.refund_of === e.uuid) ||
            entries.some((r) => r.refund_of === e.uuid)),
      );
      return HttpResponse.json({ entries, purchases });
    }),
    http.get(`${entity}/inbox/:item/refund-candidates`, ({ params, request }) => {
      const item = state.items.find((i) => i.id === params.item);
      const q = new URL(request.url).searchParams.get("q")?.toLowerCase() ?? "";
      const same = (note: string) =>
        Number(note.toLowerCase().startsWith(item?.payee.toLowerCase() ?? ""));
      return HttpResponse.json(
        item && Number(item.amount) > 0
          ? state.activity
              .filter(
                (e) =>
                  !e.deleted_at &&
                  !e.is_adjustment &&
                  !e.refund_of &&
                  ["fixed_cost", "spending", "giving"].includes(e.category) &&
                  e.financial_date <= item.financial_date &&
                  Number(e.remaining_refundable) >= Number(item.amount) &&
                  `${e.note} ${e.financial_date} ${e.amount}`.toLowerCase().includes(q),
              )
              .sort(
                (a, b) =>
                  same(b.note) - same(a.note) || b.financial_date.localeCompare(a.financial_date),
              )
              .slice(0, 50)
          : [],
      );
    }),
    http.get(`${entity}/sources`, () =>
      HttpResponse.json(
        sources.map((s) => ({
          ...s,
          waiting: state.items.filter((i) => i.status === "waiting").length,
        })),
      ),
    ),
    http.get(`${entity}/activity`, () =>
      HttpResponse.json(state.activity.filter((e) => !e.deleted_at)),
    ),
    http.post(`${entity}/inbox/skip`, async ({ request }) => {
      const body = (await request.json()) as {
        items: Array<{ item_id: string; expected_revision: number }>;
      };
      await delay(250);
      return HttpResponse.json({
        results: body.items.map(({ item_id, expected_revision }) => {
          const it = find(item_id);
          if (!it || it.status !== "waiting" || it.revision !== expected_revision)
            return {
              item_id,
              ok: false,
              error: {
                code: "stale_revision",
                message: "Reload the current record and reconcile.",
              },
            };
          bump(it, { status: "skipped", rejection: null });
          return { item_id, ok: true, item: it };
        }),
      });
    }),
    http.post(`${entity}/inbox/record`, async ({ request }) => {
      const body = (await request.json()) as { items: Array<Record<string, unknown>> };
      await delay(250);
      return HttpResponse.json({
        results: body.items.map((x) => {
          const r = recordOne(find(String(x.item_id)), x);
          return "ok" in r
            ? { item_id: x.item_id, ...r }
            : { item_id: x.item_id, ok: false, error: { code: r.code, message: r.message } };
        }),
      });
    }),
    http.put(`${entity}/inbox/note`, async ({ request }) => {
      const body = (await request.json()) as {
        note: string;
        items: Array<{ item_id: string; expected_revision: number }>;
      };
      await delay(200);
      return HttpResponse.json({
        results: body.items.map((x) => {
          const r = noteOne(find(x.item_id), x.expected_revision, body.note);
          return "ok" in r
            ? { item_id: x.item_id, ...r }
            : { item_id: x.item_id, ok: false, error: { code: r.code, message: r.message } };
        }),
      });
    }),
    http.put(`${entity}/inbox/:item/note`, async ({ params, request }) => {
      const body = (await request.json()) as { expected_revision: number; note: string };
      await delay(200);
      const r = noteOne(find(String(params.item)), body.expected_revision, body.note);
      return "ok" in r ? HttpResponse.json(r) : reject(r.status, r.code, r.message);
    }),
    http.post(`${entity}/inbox/:item/:action`, async ({ params, request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      const it = find(String(params.item));
      await delay(200);
      if (params.action === "record") {
        const r = recordOne(it, body);
        return "ok" in r ? HttpResponse.json(r) : reject(r.status, r.code, r.message);
      }
      if (!it) return reject(404, "record_not_found", "Record is unavailable.");
      if (body.expected_revision !== it.revision)
        return reject(409, "stale_revision", "Reload the current record and reconcile.");
      const action = String(params.action);
      if (action === "split") {
        // Lines take the item's sign and sit right after it (TDD 30).
        const amounts = body.amounts as string[];
        const sign = it.amount.startsWith("-") ? "-" : "";
        const total = { lines: amounts.length, total: it.amount };
        const lines = amounts.map((amount, i) => ({
          ...it,
          id: `${it.id.slice(0, -2)}${String(90 + i)}`,
          source_ref: `${it.source_ref}~${i + 1}`,
          parent_ref: it.source_ref,
          split: total,
          amount: `${sign}${amount}`,
          proposal: null,
          proposed_by: null,
          revision: 1,
        }));
        state.items.splice(state.items.indexOf(it) + 1, 0, ...lines);
        bump(it, { status: "split", proposal: null, proposed_by: null });
        return HttpResponse.json({ ...it, lines });
      }
      if (action === "unsplit") {
        const whole = state.items.find(
          (x) => x.source_ref === it.parent_ref && x.status === "split",
        );
        if (!whole) return reject(409, "inbox_status", "This item is not split here.");
        state.items = state.items.filter(
          (x) => !(x.parent_ref === whole.source_ref && x.source_ref.includes("~")),
        );
        bump(whole, { status: "waiting" });
        return HttpResponse.json({ ...whole, lines: [] });
      }
      const allowed: Record<string, string> = {
        skip: "waiting",
        unskip: "skipped",
        undo: "recorded",
        resolve: "conflict",
      };
      if (it.status !== allowed[action])
        return reject(409, "inbox_status", "This item is not in a state for that action.");
      if (action === "skip") bump(it, { status: "skipped", rejection: null });
      else if (action === "unskip") bump(it, { status: "waiting" });
      else if (action === "undo" || body.resolution === "delete") {
        const e = state.activity.find((x) => x.uuid === it.actual_entry_id);
        if (e) e.deleted_at = "2026-11-21T10:00:00Z";
        bump(it, { status: action === "undo" ? "waiting" : "removed", actual_entry_id: null });
      } else bump(it, { status: "recorded" });
      return HttpResponse.json(action === "undo" ? { item: it } : it);
    }),
    http.get(`${entity}/sources/ynab/plans`, () =>
      HttpResponse.json([{ id: "plan-fixture", name: "Fixture household plan", currency: "USD" }]),
    ),
    http.post(`${entity}/sources/ynab`, () =>
      HttpResponse.json({
        ...source,
        synced: false,
        last_synced_at: null,
        accounts: [],
        revision: 1,
      }),
    ),
    http.get(`${entity}/sources/:source/accounts`, () => HttpResponse.json(manyAccounts)),
    http.put(`${entity}/sources/:source/accounts`, async () => {
      await delay(300);
      return HttpResponse.json({ ...source, synced: false, last_synced_at: null });
    }),
    http.post(`${entity}/sources/:source/sync`, async () => {
      await delay(syncDelay);
      return HttpResponse.json({
        source: sources[0],
        counts: { added: 0, changed: 0, removed: 0, conflicts: 0, unchanged: 0, ignored: 0 },
      });
    }),
    http.post(`${entity}/sources/:source/sync-and-propose`, async () => {
      await delay(syncDelay);
      state.run = {
        id: crypto.randomUUID(),
        state: "running",
        steps: 0,
        counts: {},
        error_code: null,
        started_at: "2026-11-20T14:00:00Z",
        finished_at: null,
      };
      return HttpResponse.json({
        source: sources[0],
        counts: { added: 0, changed: 0, removed: 0, conflicts: 0, unchanged: 0, ignored: 0 },
        proposals: runView(),
        proposal_error: null,
      });
    }),
  ];
}
