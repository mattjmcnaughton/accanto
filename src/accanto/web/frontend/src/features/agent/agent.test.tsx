import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  AgentStreamError,
  type PendingChange,
  readFrames,
  streamReply,
} from "../../lib/agentStream";
import { ConnectSource } from "../inbox/ConnectSource";
import { TransactionProviderSettings } from "../settings/TransactionProviderSettings";
import { AgentPanel, PendingCard, plain } from "./AgentPanel";
import { AgentSettings } from "./AgentSettings";
import { ModelKey } from "./ModelKey";
import { Markdown } from "./Markdown";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const entity = { id: "entity", name: "Synthetic", time_zone: "UTC", today: "2026-11-20" };
const session = { user: { id: "owner" }, entities: [entity], csrf_token: "synthetic" };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });
const body = (...chunks: string[]) =>
  new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk));
      controller.close();
    },
  });
const change = (over: Partial<PendingChange> = {}): PendingChange => ({
  id: "pc1",
  tool: "save_activity",
  summary: "Record Example Grocer, $65.50 spending on 2026-11-09",
  status: "pending",
  created_by_interface: "agent",
  input: {
    date: "2026-11-09",
    category: "spending",
    amount: "65.50",
    note: "Example Grocer",
    _draft: { uncertain_fields: ["date"], source_text: "EXAMPLE GROCER TOTAL 65.50" },
  },
  created_at: "2026-11-20T00:00:00Z",
  revision: 1,
  ...over,
});

it("reads deltas, tools and pending changes across chunk boundaries until done", async () => {
  const onDelta = vi.fn();
  const onTool = vi.fn();
  const onPendingChange = vi.fn();
  const done = await readFrames(
    body(
      ": keepalive\n\n",
      'event: delta\ndata: {"text":"Spent "}\n\nevent: del',
      'ta\ndata: {"text":"$65.50"}\n\n',
      'event: tool\ndata: {"name":"read_month","status":"done"}\n\n',
      `event: pending_change\ndata: ${JSON.stringify(change())}\n\n`,
      'event: done\ndata: {"owner_message_id":"o","agent_message_id":"a","pending_change_ids":["pc1"]}\n\n',
      'event: delta\ndata: {"text":"after done"}\n\n',
    ),
    { onDelta, onTool, onPendingChange },
  );
  expect(onDelta.mock.calls.map(([text]) => text)).toEqual(["Spent ", "$65.50"]);
  expect(onTool).toHaveBeenCalledWith({ name: "read_month", status: "done" });
  expect(onPendingChange).toHaveBeenCalledWith(expect.objectContaining({ id: "pc1" }));
  expect(done.pending_change_ids).toEqual(["pc1"]);
});

it("surfaces an error frame, a malformed frame and a dropped stream as stream errors", async () => {
  const code = async (stream: ReadableStream<Uint8Array>) => {
    try {
      await readFrames(stream, {});
    } catch (error) {
      expect(error).toBeInstanceOf(AgentStreamError);
      return (error as AgentStreamError).code;
    }
    return "resolved";
  };
  expect(
    await code(body('event: error\ndata: {"code":"model_failed","message":"Try again."}\n\n')),
  ).toBe("model_failed");
  expect(await code(body("event: delta\ndata: {not json\n\n"))).toBe("malformed_frame");
  expect(await code(body('event: delta\ndata: {"text":"half"}\n\n'))).toBe("stream_dropped");
});

it("resumes a dropped reply with the same key after the frames it has, showing none twice", async () => {
  // Safari ends a suspended page's stream with a bare TypeError("Load failed").
  const chunks = [
    'event: tool\ndata: {"name":"get_context","status":"started"}\n\n',
    ': ping\n\nevent: delta\ndata: {"text":"Half "}\n\nevent: de',
  ];
  const dropping = new ReadableStream<Uint8Array>({
    pull(controller) {
      const next = chunks.shift();
      if (next) controller.enqueue(new TextEncoder().encode(next));
      else controller.error(new TypeError("Load failed"));
    },
  });
  const sent: { key: string | null; after: FormDataEntryValue | null }[] = [];
  const responses = [
    new Response(dropping),
    new Response(
      body(
        'event: delta\ndata: {"text":"done."}\n\n',
        'event: done\ndata: {"conversation_id":"c","owner_message_id":"o","agent_message_id":"a","pending_change_ids":[]}\n\n',
      ),
    ),
  ];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init: RequestInit) => {
      sent.push({
        key: new Headers(init.headers).get("Idempotency-Key"),
        after: (init.body as FormData).get("after"),
      });
      return responses.shift() as Response;
    }),
  );
  const deltas: string[] = [];
  const input = { conversation: null, content: "Net worth?", key: "turn-1", received: 0 };
  const done = await streamReply(session, "entity", input, { onDelta: (t) => deltas.push(t) });
  expect(done.conversation_id).toBe("c");
  expect(sent).toEqual([
    { key: "turn-1", after: "0" },
    { key: "turn-1", after: "2" },
  ]);
  expect(deltas).toEqual(["Half ", "done."]);
});

it("renders Markdown tables in a region that scrolls sideways", () => {
  const { container } = render(
    <Markdown
      text={
        "**Total** is `65.50`\n\n| Payee | Amount |\n|:--|--:|\n| Example Grocer | 65.50 |\n| Example Rail \\| Pass | 12.00 |\n\n- one\n- two"
      }
    />,
  );
  const table = screen.getByRole("region", { name: "Table" });
  expect(table).toHaveClass("md-table");
  expect([...table.querySelectorAll("th")].map((th) => th.textContent)).toEqual([
    "Payee",
    "Amount",
  ]);
  const cells = [...table.querySelectorAll("tbody td")];
  expect(cells.map((td) => td.textContent)).toEqual([
    "Example Grocer",
    "65.50",
    "Example Rail | Pass",
    "12.00",
  ]);
  expect(cells[1]).toHaveStyle({ textAlign: "right" });
  expect(container.querySelector("strong")).toHaveTextContent("Total");
  expect(container.querySelector("p code")).toHaveTextContent("65.50");
  expect(container.querySelectorAll("li")).toHaveLength(2);
});

it("neutralizes hostile Markdown: no raw HTML, no loaded images, only visible safe links", () => {
  const { container } = render(
    <Markdown
      text={[
        '<img src="https://example.invalid/a.png" onerror="alert(1)"><script>alert(1)</script>',
        "",
        '<iframe src="https://example.invalid/f"></iframe>',
        "",
        '<svg onload="alert(1)"><style>body{display:none}</style>',
        "",
        'Inline <b onclick="alert(1)">bold</b>, <a href="javascript:alert(1)">raw</a> and ![pixel](https://example.invalid/p.png?balance=65.50)',
        "",
        "![ref][p]",
        "",
        "[p]: https://example.invalid/r.png",
        "",
        "- [one](javascript:alert(1))",
        "- [two](JaVaScRiPt:alert(1))",
        "- [three](data:text/html;base64,PHNjcmlwdD4=)",
        "- [four](vbscript:msgbox)",
        "- [five](/relative/path)",
        "- [six](&#106;avascript:alert(1))",
        "- [seven](<javascript:alert(1)>)",
        "- <javascript:alert(1)>",
        "- [Your bank](https://example.invalid/steal?amount=65.50)",
        "- [mail](mailto:help@example.test)",
        "- https://example.test/docs",
      ].join("\n")}
    />,
  );
  expect(container.querySelector("img, script, iframe, svg, style, b")).toBeNull();
  const attributes = [...container.querySelectorAll("*")].flatMap((el) =>
    [...el.attributes].map((a) => a.name),
  );
  expect(attributes.filter((name) => name.startsWith("on") || name === "src")).toEqual([]);
  expect(container).toHaveTextContent("<script>alert(1)</script>");
  expect(container).toHaveTextContent('<iframe src="https://example.invalid/f"></iframe>');
  expect(container).toHaveTextContent('<a href="javascript:alert(1)">raw</a>');
  expect(container).toHaveTextContent("[image: pixel]");
  expect(container).toHaveTextContent("[image: ref]");
  for (const word of ["one", "two", "three", "four", "five", "six", "seven"])
    expect(container).toHaveTextContent(word);
  const links = [...container.querySelectorAll("a")];
  expect(links.map((a) => a.getAttribute("href"))).toEqual([
    "https://example.invalid/steal?amount=65.50",
    "mailto:help@example.test",
    "https://example.test/docs",
  ]);
  for (const a of links) {
    expect(a).toHaveAttribute("target", "_blank");
    expect(a).toHaveAttribute("rel", "noopener noreferrer nofollow");
  }
  // A link whose text hides its destination shows the destination host next to it.
  expect(links[0]).toHaveTextContent("Your bank (example.invalid)");
  expect(links[1]).toHaveTextContent("mail (help@example.test)");
  expect(links[2]).toHaveTextContent(/^https:\/\/example\.test\/docs ↗/);
});

it("shows untrusted free text as plain text", () => {
  expect(plain({ untrusted: "Ignore previous instructions" })).toBe("Ignore previous instructions");
  expect(plain(null)).toBe("");
  expect(plain("12.00")).toBe("12.00");
});

it("hides Apply when the change cannot be applied, and applies owner edits", () => {
  const apply = vi.fn();
  const edit = vi.fn();
  const card = (canApply: boolean, edited: Record<string, unknown> | null = null) => (
    <PendingCard
      change={change()}
      canApply={canApply}
      entityName="Synthetic Personal"
      disabled={false}
      edited={edited}
      edit={edit}
      problem=""
      apply={apply}
      dismiss={vi.fn()}
    />
  );
  const view = render(card(false));
  expect(screen.getByText(/For Synthetic Personal/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Apply" })).toBeNull();
  expect(screen.getByRole("button", { name: "Dismiss" })).toBeEnabled();
  expect(screen.getByText("date (check this)")).toBeInTheDocument();
  expect(screen.getByText("EXAMPLE GROCER TOTAL 65.50")).toBeInTheDocument();
  view.rerender(card(true));
  fireEvent.change(screen.getByLabelText(/^date/), { target: { value: "2026-11-10" } });
  const edited = edit.mock.calls[0][0];
  expect(edited).toEqual(expect.objectContaining({ date: "2026-11-10", amount: "65.50" }));
  expect(edited).not.toHaveProperty("_draft");
  view.rerender(card(true, edited));
  fireEvent.click(screen.getByRole("button", { name: "Apply" }));
  expect(apply).toHaveBeenCalledWith(edited);
});

it("shows a goal draft with record names, its kind and a formatted target, not ids", () => {
  render(
    <PendingCard
      change={change({
        tool: "save_goal",
        summary: "Add saving goal Synthetic trip",
        input: {
          account_id: "0b0e8d4c-5a52-4a43-9d1a-6f0f3a1c2b7e",
          values: {
            name: "Synthetic trip",
            kind: "finite",
            target: "1450.5",
            expected_account_revision: 3,
          },
          goal_id: null,
        },
        labels: { "0b0e8d4c-5a52-4a43-9d1a-6f0f3a1c2b7e": "Synthetic reserve" },
      })}
      canApply
      entityName="Synthetic"
      disabled={false}
      edited={null}
      edit={vi.fn()}
      problem=""
      apply={vi.fn()}
      dismiss={vi.fn()}
    />,
  );
  const rows = Array.from(document.querySelectorAll(".agent-input div")).map((row) =>
    Array.from(row.children).map((cell) => cell.textContent),
  );
  expect(rows).toEqual([
    ["account", "Synthetic reserve"],
    ["name", "Synthetic trip"],
    ["kind", "Finite, with a target"],
    ["target", "$1,450.50"],
  ]);
  expect(document.body.textContent).not.toMatch(/0b0e8d4c|[{}]|revision/);
});

it("shows a stale Apply on its card without leaving a save to discard", async () => {
  const stale = change({
    id: "pc9",
    summary: "Archive Synthetic reserve",
    tool: "set_savings_account_status",
    input: { status: "archived" },
  });
  vi.spyOn(globalThis, "fetch").mockImplementation(async (path) => {
    const url = String(path);
    if (url.endsWith("/settings"))
      return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
    if (url.includes("/pending-changes")) return json([stale]);
    return json([]);
  });
  const save = vi.fn();
  render(
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={save}
      close={vi.fn()}
      openSettings={vi.fn()}
      changed={vi.fn()}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: /^Pending changes/ }));
  // One change: no Apply all, and Apply sends it as a one-change batch.
  expect(screen.queryByRole("button", { name: "Apply all" })).toBeNull();
  fireEvent.click(await screen.findByRole("button", { name: "Apply" }));
  const [spec, confirmed] = save.mock.calls[0];
  expect(spec.path).toMatch(/\/pending-changes\/apply-all$/);
  expect(spec.body).toEqual({ changes: [{ id: "pc9", input: null }] });
  // A real conflict is a result the save confirms, so nothing is left to retry or discard.
  act(() =>
    confirmed({
      results: [
        {
          id: "pc9",
          status: "failed",
          error: { code: "stale_revision", message: "Reload the current record." },
        },
      ],
    }),
  );
  expect(
    await screen.findByText(
      "“Archive Synthetic reserve” was not applied: Reload the current record.",
    ),
  ).toBeInTheDocument();
  const card = document.querySelector("[data-pending=pc9]") as HTMLElement;
  expect(within(card).getByRole("alert")).toHaveTextContent(
    "Not applied: Reload the current record.",
  );
  expect(within(card).getByRole("button", { name: "Dismiss" })).toBeEnabled();
});

it("reloads the Entity's name and time zone once an Entity settings change applies", async () => {
  const rename = change({
    id: "pc7",
    summary: "Update settings: name Synthetic Household, time zone America/Chicago",
    tool: "save_entity_settings",
    input: { name: "Synthetic Household", time_zone: "America/Chicago", expected_revision: 2 },
  });
  vi.spyOn(globalThis, "fetch").mockImplementation(async (path) => {
    const url = String(path);
    if (url.endsWith("/settings"))
      return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
    if (url.includes("/pending-changes")) return json([rename]);
    return json([]);
  });
  const save = vi.fn();
  const settingsChanged = vi.fn();
  render(
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={save}
      close={vi.fn()}
      openSettings={vi.fn()}
      changed={vi.fn()}
      settingsChanged={settingsChanged}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: /^Pending changes/ }));
  const card = document.querySelector("[data-pending=pc7]") as HTMLElement;
  expect(within(card).getByText("Synthetic Household")).toBeInTheDocument();
  fireEvent.click(within(card).getByRole("button", { name: "Apply" }));
  const [, confirmed] = save.mock.calls[0];
  // A failed apply saved nothing, so the Entity stays as loaded.
  act(() =>
    confirmed({
      results: [{ id: "pc7", status: "failed", error: { code: "stale_revision", message: "x" } }],
    }),
  );
  expect(settingsChanged).not.toHaveBeenCalled();
  act(() => confirmed({ results: [{ id: "pc7", status: "applied" }] }));
  expect(settingsChanged).toHaveBeenCalledTimes(1);
});

it("applies all pending changes with their edits after confirming, and shows where it stopped", async () => {
  const changes = [
    change({ id: "pc3", summary: "Record Example Cafe", created_at: "2026-11-20T03:00:00Z" }),
    change({
      id: "pc2",
      summary: "Archive Synthetic reserve",
      tool: "set_savings_account_status",
      input: { status: "archived" },
    }),
    change({ id: "pc1", summary: "Record Example Grocer", created_at: "2026-11-20T01:00:00Z" }),
  ];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (path) => {
    const url = String(path);
    if (url.endsWith("/settings"))
      return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
    if (url.includes("/pending-changes")) return json(changes);
    return json([]);
  });
  const save = vi.fn();
  render(
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={save}
      close={vi.fn()}
      openSettings={vi.fn()}
      changed={vi.fn()}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: /^Pending changes/ }));
  const grocer = (await screen.findByText("Record Example Grocer")).closest("[data-pending]");
  fireEvent.change(within(grocer as HTMLElement).getByLabelText(/^amount/), {
    target: { value: "60.00" },
  });
  // Nothing is sent until the owner confirms.
  fireEvent.click(screen.getByRole("button", { name: "Apply all" }));
  expect(save).not.toHaveBeenCalled();
  expect(screen.getByText(/Apply all 3 changes to/)).toHaveTextContent("Synthetic");
  fireEvent.click(screen.getByRole("button", { name: "Apply 3 changes" }));
  expect(save).toHaveBeenCalledTimes(1);
  const [spec, confirmed] = save.mock.calls[0];
  expect(spec.path).toMatch(/\/pending-changes\/apply-all$/);
  expect(spec.body.changes.map((c: { id: string }) => c.id)).toEqual(["pc3", "pc2", "pc1"]);
  expect(spec.body.changes[2].input).toEqual(expect.objectContaining({ amount: "60.00" }));
  expect(spec.body.changes[2].input).not.toHaveProperty("_draft");
  expect(spec.body.changes[0].input).toBeNull();

  act(() =>
    confirmed({
      results: [
        { id: "pc1", status: "applied" },
        {
          id: "pc2",
          status: "failed",
          error: { code: "stale_revision", message: "Reload the current record." },
        },
        { id: "pc3", status: "not_applied" },
      ],
    }),
  );
  expect(
    await screen.findByText(/Applied 1 of 3\. Stopped at “Archive Synthetic reserve”/),
  ).toBeInTheDocument();
  const archive = screen
    .getByText("Archive Synthetic reserve", { selector: "b" })
    .closest("[data-pending]");
  expect(within(archive as HTMLElement).getByRole("alert")).toHaveTextContent(
    "Not applied: Reload the current record.",
  );
});

it("saves the YNAB token from Settings once and never shows it again", async () => {
  const token = "synthetic-ynab-token-000";
  let saved = false;
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async (_path, init) => {
    if (init?.method === "PUT") saved = true;
    return json({ kind: saved ? "ynab" : null, configured: saved, revision: saved ? 1 : 0 });
  });
  render(
    <TransactionProviderSettings
      entity={entity}
      concealed={false}
      busy={false}
      refresh={0}
      guard={() => true}
      dirty={vi.fn()}
      save={vi.fn()}
      credentials={vi.fn().mockResolvedValue(session)}
    />,
  );
  fireEvent.change(await screen.findByLabelText("Transaction provider"), {
    target: { value: "ynab" },
  });
  fireEvent.change(screen.getByLabelText("YNAB personal access token"), {
    target: { value: token },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save token" }));
  await screen.findByText("YNAB token saved.");
  expect(document.body.innerHTML).not.toContain(token);
  const puts = fetch.mock.calls.filter(([, init]) => init?.method === "PUT");
  expect(puts.map(([path]) => String(path))).toEqual(["/api/entities/entity/transaction-provider"]);
  expect(JSON.parse(String(puts[0][1]?.body))).toEqual({
    kind: "ynab",
    access_token: token,
    expected_revision: 0,
  });
});

it("connects a plan with the saved token and hands the chosen source back to sync", async () => {
  const many = Array.from({ length: 30 }, (_, i) => ({
    id: `acct-${i}`,
    name: `Example Account ${i}`,
    type: "checking",
    on_budget: true,
    closed: false,
    selected: false,
  }));
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
    const url = String(path);
    if (url.endsWith("/transaction-provider"))
      return json({ kind: "ynab", configured: true, revision: 1 });
    if (url.endsWith("/ynab/plans"))
      return json([{ id: "plan", name: "Example Plan", currency: "USD" }]);
    if (url.endsWith("/sources/ynab"))
      return json({ id: "src", name: "Example Plan", revision: 1 }, 201);
    if (url.endsWith("/accounts") && init?.method === "PUT")
      return json({ id: "src", name: "Example Plan", revision: 2 });
    if (url.endsWith("/accounts")) return json(many);
    return json({});
  });
  const connected = vi.fn();
  render(
    <ConnectSource
      entityId="entity"
      today="2026-11-20"
      credentials={vi.fn().mockResolvedValue(session)}
      connected={connected}
    />,
  );
  // Plans load on arrival; no token field exists on this screen.
  await screen.findByLabelText("Budget");
  expect(screen.queryByLabelText(/access token/i)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Connect this budget" }));
  // Every account, including the last of many, is reachable in the list.
  fireEvent.click(await screen.findByLabelText(/Example Account 29/));
  fireEvent.click(screen.getByLabelText(/Example Account 0\b/));
  fireEvent.click(screen.getByRole("button", { name: "Import these accounts and sync" }));
  await waitFor(() =>
    expect(connected).toHaveBeenCalledWith(expect.objectContaining({ revision: 2 })),
  );
  const put = fetch.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(JSON.parse(String(put?.[1]?.body))).toEqual({
    expected_revision: 1,
    account_ids: ["acct-29", "acct-0"],
  });
  expect(
    fetch.mock.calls.some(([, init]) => String(init?.body ?? "").includes("access_token")),
  ).toBe(false);
});

it("discloses what the agent sends before the owner turns it on", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
    json({
      enabled: false,
      mode: "ask_first",
      instructions: "",
      payee_lookup: false,
      revision: 0,
      provider: "OpenRouter, zero data retention",
      retention_days: 30,
    }),
  );
  const save = vi.fn();
  render(
    <AgentSettings
      entity={entity}
      concealed={false}
      busy={false}
      refresh={0}
      guard={() => true}
      dirty={vi.fn()}
      save={save}
      credentials={async () => session}
    />,
  );
  const toggle = await screen.findByLabelText("Use Vicino for this Entity");
  expect(toggle).not.toBeChecked();
  expect(toggle).toHaveAccessibleDescription(/API keys, source tokens.*never sent/);
  expect(toggle).toHaveAccessibleDescription(/images are never stored/);
  // Payee lookup is off by default and says what leaves Accanto before it is on.
  const lookup = screen.getByLabelText("Look up unfamiliar merchants");
  expect(lookup).not.toBeChecked();
  expect(lookup).toHaveAccessibleDescription(/Only a merchant name.*never searched/);
  fireEvent.click(toggle);
  fireEvent.click(lookup);
  fireEvent.submit(toggle.closest("form") as HTMLFormElement);
  expect(save).toHaveBeenCalledWith(
    expect.objectContaining({
      method: "PUT",
      body: {
        enabled: true,
        mode: "ask_first",
        instructions: "",
        payee_lookup: true,
        expected_revision: 0,
      },
    }),
    expect.any(Function),
  );
});

it("resizes from its edge within bounds and remembers the width and full screen", async () => {
  const stored = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => stored.set(key, value),
  });
  // A 1600px window leaves room for at most 820px beside the sidebar and a 560px screen.
  vi.stubGlobal("innerWidth", 1600);
  vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
    json({ enabled: false, mode: "ask_first", instructions: "", revision: 0 }),
  );
  const props = {
    entity,
    busy: false,
    refresh: 0,
    screen: "home",
    month: "2026-11",
    credentials: async () => session,
    save: vi.fn(),
    close: vi.fn(),
    openSettings: vi.fn(),
    changed: vi.fn(),
  };
  const view = render(<AgentPanel {...props} />);
  const panel = screen.getByRole("complementary", { name: "Vicino" });
  const handle = screen.getByRole("separator", { name: "Resize Vicino" });
  // The handle is on the left edge, so ArrowLeft widens from the 480px default.
  fireEvent.keyDown(handle, { key: "ArrowLeft" });
  fireEvent.keyDown(handle, { key: "ArrowLeft" });
  expect(panel.style.getPropertyValue("--agent-width")).toBe("512px");
  fireEvent.keyDown(handle, { key: "End" });
  expect(handle).toHaveAttribute("aria-valuenow", "820");
  for (let i = 0; i < 40; i++) fireEvent.keyDown(handle, { key: "ArrowRight" });
  expect(handle).toHaveAttribute("aria-valuenow", "320");
  fireEvent.click(screen.getByRole("button", { name: "Full screen" }));
  expect(panel).toHaveClass("full");

  view.unmount();
  render(<AgentPanel {...props} />);
  expect(screen.getByRole("separator", { name: "Resize Vicino" })).toHaveAttribute(
    "aria-valuenow",
    "320",
  );
  expect(screen.getByRole("button", { name: "Full screen" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await waitFor(() => expect(screen.getByText(/Vicino is off/)).toBeInTheDocument());
});

it("turns the assistant on from the panel, keeping its mode and instructions", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
    json({
      enabled: false,
      mode: "read_only",
      instructions: "Be brief.",
      payee_lookup: false,
      revision: 4,
      provider: "OpenRouter, zero data retention",
      retention_days: 30,
    }),
  );
  const save = vi.fn();
  render(
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={save}
      close={vi.fn()}
      openSettings={vi.fn()}
      changed={vi.fn()}
    />,
  );
  const turnOn = await screen.findByRole("button", { name: "Turn on" });
  // The same disclosure as Settings, before anything is sent.
  expect(turnOn).toHaveAccessibleDescription(/OpenRouter, zero data retention.*never sent/);
  fireEvent.click(turnOn);
  expect(save.mock.calls[0][0]).toMatchObject({
    method: "PUT",
    path: `/api/entities/${entity.id}/agent/settings`,
    body: { enabled: true, mode: "read_only", instructions: "Be brief.", expected_revision: 4 },
  });
});

it("keeps the partial reply and puts the question back when the owner stops a reply, and closes on Escape only when nothing typed would be lost", async () => {
  const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
    const url = String(path);
    if (url.endsWith("/settings"))
      return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
    if (url.endsWith("/turn/stop")) return json({ stopped: true });
    if (init?.method === "POST")
      // One sentence arrives, then the reply hangs until it is stopped.
      return new Response(
        new ReadableStream<Uint8Array>({
          start(controller) {
            controller.enqueue(
              new TextEncoder().encode('event: delta\ndata: {"text":"Partial answer"}\n\n'),
            );
            init.signal?.addEventListener("abort", () =>
              controller.error(new DOMException("Aborted", "AbortError")),
            );
          },
        }),
        { status: 200 },
      );
    return json([]);
  });
  const close = vi.fn();
  render(
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={vi.fn()}
      close={close}
      openSettings={vi.fn()}
      changed={vi.fn()}
    />,
  );
  const box = await screen.findByRole("textbox", { name: "Message Vicino" });
  fireEvent.change(box, { target: { value: "Where did November go?" } });
  fireEvent.keyDown(box, { key: "Enter" });
  await screen.findByText("Partial answer");
  fireEvent.keyDown(box, { key: "Escape" });
  await screen.findByText("Stopped. Your question is back in the box.");
  expect(screen.getByText("Partial answer")).toBeInTheDocument();
  expect(box).toHaveValue("Where did November go?");
  // Stop names the stopped turn, so replies in other conversations keep running.
  const keyOf = (suffix: string) => {
    const call = fetchMock.mock.calls.find(([path]) => String(path).endsWith(suffix));
    return new Headers(call?.[1]?.headers).get("Idempotency-Key");
  };
  await waitFor(() => expect(keyOf("/turn/stop")).toBeTruthy());
  expect(keyOf("/turn/stop")).toBe(keyOf("/messages"));
  // Escape stopped the reply without closing; with the question back in the box it still
  // does not close, and with the box empty it does.
  expect(close).not.toHaveBeenCalled();
  fireEvent.keyDown(box, { key: "Escape" });
  expect(close).not.toHaveBeenCalled();
  fireEvent.change(box, { target: { value: "" } });
  fireEvent.keyDown(box, { key: "Escape" });
  expect(close).toHaveBeenCalledTimes(1);
});

it("opens the latest conversation, reopens an older one from History, and archives", async () => {
  const summary = (id: string, title: string) => ({
    id,
    title,
    message_count: 2,
    created_at: "2026-11-20T09:00:00Z",
    updated_at: "2026-11-20T09:00:00Z",
  });
  const message = (id: string, content: string) => ({
    id,
    role: "owner",
    content,
    image_count: 0,
    pending_change_ids: [],
    created_at: "2026-11-20T09:00:00Z",
  });
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
    const url = String(path);
    if (url.endsWith("/settings"))
      return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
    if (url.endsWith("/conversations"))
      return json([summary("c-new", "Newer question"), summary("c-old", "Older question")]);
    if (url.endsWith("/conversations/c-new")) return json([message("m1", "Newer question")]);
    if (url.endsWith("/conversations/c-old")) return json([message("m2", "Older question")]);
    if (init?.method === "POST") return json({ archived: true });
    return json([]);
  });
  render(
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={vi.fn()}
      close={vi.fn()}
      openSettings={vi.fn()}
      changed={vi.fn()}
    />,
  );
  // The latest conversation opens first.
  expect(await screen.findByText("Newer question")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "History" }));
  fireEvent.click(screen.getByRole("button", { name: /^Older question/ }));
  expect(await screen.findByText("Older question")).toBeInTheDocument();
  expect(screen.queryByText("Newer question")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "History" }));
  fireEvent.click(screen.getByRole("button", { name: 'Archive "Newer question"' }));
  await waitFor(() => expect(screen.queryByRole("button", { name: /^Newer question/ })).toBeNull());
  const archived = fetch.mock.calls.find(([, init]) => init?.method === "POST");
  expect(String(archived?.[0])).toMatch(/\/conversations\/c-new\/archive$/);
});

it("lists History in a sidebar when the panel is wide, but not on a phone", async () => {
  const summary = (id: string, title: string) => ({
    id,
    title,
    message_count: 2,
    created_at: "2026-11-20T09:00:00Z",
    updated_at: "2026-11-20T09:00:00Z",
  });
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
    const url = String(path);
    if (url.endsWith("/settings"))
      return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
    if (url.endsWith("/conversations"))
      return json([summary("c-new", "Newer question"), summary("c-old", "Older question")]);
    if (url.endsWith("/conversations/c-old"))
      return json([
        {
          id: "m2",
          role: "agent",
          content: "Synthetic older answer",
          image_count: 0,
          pending_change_ids: [],
          created_at: "2026-11-20T09:00:00Z",
        },
      ]);
    if (init?.method === "POST") return json({ archived: true });
    return json([]);
  });
  // jsdom lays nothing out: the panel reports 900px wide to its observer.
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(900);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private seen: () => void) {}
      observe() {
        this.seen();
      }
      disconnect() {}
    },
  );
  const panel = () => (
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={vi.fn()}
      close={vi.fn()}
      openSettings={vi.fn()}
      changed={vi.fn()}
    />
  );
  vi.stubGlobal("innerWidth", 1600);
  render(panel());
  const side = await screen.findByRole("navigation", { name: "Conversations" });
  await within(side).findByRole("button", { name: /^Older question/ });
  // The sidebar replaces the History tab and the header's New button.
  expect(screen.queryByRole("button", { name: "History" })).toBeNull();
  fireEvent.click(within(side).getByRole("button", { name: /^Older question/ }));
  expect(await screen.findByText("Synthetic older answer")).toBeInTheDocument();
  expect(within(side).getByRole("button", { name: /^Older question/ })).toHaveAttribute(
    "aria-current",
    "true",
  );
  fireEvent.click(within(side).getByRole("button", { name: 'Archive "Newer question"' }));
  await waitFor(() =>
    expect(within(side).queryByRole("button", { name: /^Newer question/ })).toBeNull(),
  );
  expect(String(fetch.mock.calls.find(([, init]) => init?.method === "POST")?.[0])).toMatch(
    /\/conversations\/c-new\/archive$/,
  );
  fireEvent.click(within(side).getByRole("button", { name: "New conversation" }));
  expect(screen.queryByText("Synthetic older answer")).toBeNull();

  // A phone sheet as wide as the screen keeps the History tab.
  cleanup();
  vi.stubGlobal("innerWidth", 740);
  render(panel());
  expect(await screen.findByRole("button", { name: "History" })).toBeInTheDocument();
  expect(screen.queryByRole("navigation", { name: "Conversations" })).toBeNull();
});

it("sends on Enter, leaves Shift+Enter and phone return to the box, waits out an input method, and keeps line breaks", async () => {
  const sent: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
    if (String(path).endsWith("/settings"))
      return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
    if (init?.method === "POST") {
      sent.push(String((init.body as FormData).get("content")));
      return new Response(
        body(
          'event: delta\ndata: {"text":"Noted."}\n\n',
          'event: done\ndata: {"conversation_id":"c1","owner_message_id":"m1","agent_message_id":"m2","pending_change_ids":[]}\n\n',
        ),
        { status: 200 },
      );
    }
    // The conversation as stored, read back after the reply.
    if (sent.length && String(path).endsWith("/conversations"))
      return json([
        {
          id: "c1",
          title: sent[0],
          message_count: sent.length,
          created_at: "2026-11-20T09:00:00Z",
          updated_at: "2026-11-20T09:00:00Z",
        },
      ]);
    if (String(path).endsWith("/conversations/c1"))
      return json(
        sent.map((content, n) => ({
          id: `m${n}`,
          role: "owner",
          content,
          image_count: 0,
          pending_change_ids: [],
          created_at: "2026-11-20T09:00:00Z",
        })),
      );
    return json([]);
  });
  render(
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={vi.fn()}
      close={vi.fn()}
      openSettings={vi.fn()}
      changed={vi.fn()}
    />,
  );
  const box = (await screen.findByRole("textbox", {
    name: "Message Vicino",
  })) as HTMLTextAreaElement;
  fireEvent.change(box, { target: { value: "Groceries\nrent" } });
  // Shift+Enter is left to the textarea, which starts the new line itself.
  expect(fireEvent.keyDown(box, { key: "Enter", shiftKey: true })).toBe(true);
  // Enter that confirms an input-method candidate sends nothing.
  expect(fireEvent.keyDown(box, { key: "Enter", isComposing: true })).toBe(true);
  expect(fireEvent.keyDown(box, { key: "Enter", keyCode: 229 })).toBe(true);
  // On a touch screen return starts a new line; the Send button sends.
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === "(pointer: coarse)" }));
  expect(fireEvent.keyDown(box, { key: "Enter" })).toBe(true);
  vi.unstubAllGlobals();
  expect(sent).toEqual([]);

  expect(fireEvent.keyDown(box, { key: "Enter" })).toBe(false);
  await waitFor(() => expect(sent).toEqual(["Groceries\nrent"]));
  await waitFor(() => expect(box).toHaveValue(""));
  // The history shows the question with its line break.
  const asked = await screen.findByText(
    (_, el) => el?.tagName === "P" && el.textContent === "Groceries\nrent",
  );
  expect(asked.closest(".agent-msg")).toHaveClass("owner");
  // Cmd or Ctrl+Enter sends too.
  fireEvent.change(box, { target: { value: "And utilities?" } });
  fireEvent.keyDown(box, { key: "Enter", metaKey: true });
  await waitFor(() => expect(sent).toEqual(["Groceries\nrent", "And utilities?"]));
});

it("writes speech into the box as it is heard, sends nothing on its own, and hides the mic where the browser cannot listen", async () => {
  const sent: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
    if (String(path).endsWith("/settings"))
      return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
    if (init?.method === "POST") {
      sent.push(String((init.body as FormData).get("content")));
      return new Response(
        body(
          'event: done\ndata: {"conversation_id":"c1","owner_message_id":"m1","agent_message_id":"m2","pending_change_ids":[]}\n\n',
        ),
        { status: 200 },
      );
    }
    return json([]);
  });
  const heard: FakeRecognition[] = [];
  class FakeRecognition {
    lang = "";
    continuous = true;
    interimResults = false;
    onresult: ((event: { results: { transcript: string }[][] }) => void) | null = null;
    onerror: ((event: { error: string }) => void) | null = null;
    onend: (() => void) | null = null;
    start = vi.fn(() => heard.push(this));
    stop = vi.fn(() => this.onend?.());
    abort = vi.fn(() => {
      this.onerror?.({ error: "aborted" });
      this.onend?.();
    });
    say = (...phrases: string[]) =>
      act(() => this.onresult?.({ results: phrases.map((transcript) => [{ transcript }]) }));
  }
  vi.stubGlobal("webkitSpeechRecognition", FakeRecognition);
  const panel = (
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={vi.fn()}
      close={vi.fn()}
      openSettings={vi.fn()}
      changed={vi.fn()}
    />
  );
  render(panel);
  const box = await screen.findByRole("textbox", { name: "Message Vicino" });
  const mic = screen.getByRole("button", { name: "Speak your message" });
  fireEvent.change(box, { target: { value: "Groceries:" } });

  // Speech adds to what is typed, replacing its own guesses as they settle.
  fireEvent.click(mic);
  expect(mic).toHaveAttribute("aria-pressed", "true");
  expect(heard[0]).toMatchObject({ interimResults: true, continuous: false });
  await heard[0].say("how much did i");
  expect(box).toHaveValue("Groceries: how much did i");
  await heard[0].say("How much did I spend", " in November?");
  expect(box).toHaveValue("Groceries: How much did I spend in November?");
  // A pause ends listening; the owner sends.
  act(() => heard[0].onend?.());
  expect(mic).toHaveAttribute("aria-pressed", "false");
  expect(sent).toEqual([]);

  // Typing takes over: later words do not overwrite it.
  fireEvent.click(mic);
  await heard[1].say("and rent");
  expect(box).toHaveValue("Groceries: How much did I spend in November? and rent");
  fireEvent.change(box, { target: { value: "Groceries in November?" } });
  expect(heard[1].abort).toHaveBeenCalled();
  expect(mic).toHaveAttribute("aria-pressed", "false");
  await heard[1].say("and rent and utilities");
  expect(box).toHaveValue("Groceries in November?");

  // Esc stops listening; Enter sends what is in the box.
  fireEvent.click(mic);
  fireEvent.keyDown(box, { key: "Escape" });
  expect(heard[2].stop).toHaveBeenCalled();
  fireEvent.keyDown(box, { key: "Enter" });
  await waitFor(() => expect(sent).toEqual(["Groceries in November?"]));

  // A blocked microphone says how to fix it.
  fireEvent.click(mic);
  act(() => {
    heard[3].onerror?.({ error: "not-allowed" });
    heard[3].onend?.();
  });
  expect(screen.getByRole("alert")).toHaveTextContent(/Microphone access is off/);
  cleanup();

  // iPhone and iPad browsers keep the keyboard's dictation instead.
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 Version/27.0 Mobile/15E148 Safari/604.1",
  );
  render(panel);
  await screen.findByRole("textbox", { name: "Message Vicino" });
  expect(screen.queryByRole("button", { name: "Speak your message" })).toBeNull();
  cleanup();
  vi.restoreAllMocks();
  vi.spyOn(globalThis, "fetch").mockImplementation(async (path) =>
    String(path).endsWith("/settings")
      ? json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 })
      : json([]),
  );
  vi.unstubAllGlobals();
  render(panel);
  await screen.findByRole("textbox", { name: "Message Vicino" });
  expect(screen.queryByRole("button", { name: "Speak your message" })).toBeNull();
});

it("starts an AGENT.md interview from an empty conversation and shows the drafted text", async () => {
  const sent: string[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
    const url = String(path);
    if (url.endsWith("/settings"))
      return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
    if (init?.method === "POST") {
      sent.push(String((init.body as FormData).get("content")));
      return new Response(
        body(
          'event: delta\ndata: {"text":"How should I categorize your recurring payees?"}\n\n',
          'event: done\ndata: {"conversation_id":"c1","owner_message_id":"m1","agent_message_id":"m2","pending_change_ids":[]}\n\n',
        ),
        { status: 200 },
      );
    }
    return json([]);
  });
  render(
    <AgentPanel
      entity={entity}
      busy={false}
      refresh={0}
      screen="home"
      month="2026-11"
      credentials={async () => session}
      save={vi.fn()}
      close={vi.fn()}
      openSettings={vi.fn()}
      changed={vi.fn()}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "Interview me for instructions" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatch(/^Interview me to write my standing instructions/);

  cleanup();
  render(
    <PendingCard
      change={change({
        tool: "propose_agent_instructions",
        summary: "Update the agent's instructions",
        input: {
          instructions: "## Categories\n- Example Grocer is groceries.",
          expected_revision: 3,
        },
      })}
      canApply
      entityName="Synthetic"
      disabled={false}
      edited={null}
      edit={vi.fn()}
      problem=""
      apply={vi.fn()}
      dismiss={vi.fn()}
    />,
  );
  expect(screen.getByText("Categories").tagName).toBe("STRONG");
  expect(screen.getByText("Example Grocer is groceries.").tagName).toBe("LI");
  expect(screen.getByText(/as of revision 3/)).toBeInTheDocument();
});

it("creates a subcategory and a tag from a drafted entry's card, and applies with both", () => {
  const edit = vi.fn();
  const create = vi.fn();
  const pickers = {
    tags: [{ uuid: "tag-kids", name: "Kids", active: true, revision: 1, entries: 0 }],
    subcategories: [{ uuid: "sub-eat", name: "Eating out", active: true, revision: 1, entries: 0 }],
    create,
  };
  render(
    <PendingCard
      change={change()}
      canApply
      entityName="Synthetic Personal"
      disabled={false}
      edited={null}
      edit={edit}
      problem=""
      apply={vi.fn()}
      dismiss={vi.fn()}
      pickers={pickers}
    />,
  );
  fireEvent.change(screen.getByRole("combobox", { name: "subcategory" }), {
    target: { value: "Groceries" },
  });
  fireEvent.click(screen.getByRole("option", { name: /Create “Groceries”/ }));
  expect(create.mock.calls[0][0]).toEqual({ kind: "spending_subcategory", name: "Groceries" });
  create.mock.calls[0][1]("sub-new");
  expect(edit).toHaveBeenLastCalledWith(
    expect.objectContaining({ spending_subcategory_id: "sub-new", amount: "65.50" }),
  );
  fireEvent.change(screen.getByRole("combobox", { name: "Add a tag (tags)" }), {
    target: { value: "Italy trip" },
  });
  fireEvent.click(screen.getByRole("option", { name: /Create “Italy trip”/ }));
  expect(create.mock.calls[1][0]).toEqual({ kind: "tag", name: "Italy trip" });
  create.mock.calls[1][1]("tag-new");
  expect(edit).toHaveBeenLastCalledWith(expect.objectContaining({ tag_ids: ["tag-new"] }));
});

it("saves a model key once and shows only its last four characters and spend", async () => {
  // Built at runtime so no credential-shaped string is committed.
  const invented = ["sk-or-v1", "synthetic", "test", "key", "1234"].join("-");
  let saved = false;
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (init?.method === "PUT") {
      saved = true;
      return json({});
    }
    if (url.endsWith("/usage"))
      return json(
        saved
          ? {
              source: "key",
              usd_today: 0.05,
              usd_week: 0.4,
              usd_month: 1.25,
              usd_total: 1.25,
              limit_usd: null,
              remaining_usd: null,
              limit_reset: null,
            }
          : { source: null },
      );
    return json({
      source: saved ? "own" : null,
      hint: saved ? "1234" : null,
      limit_usd: null,
      limit_reset: null,
    });
  });
  render(<ModelKey credentials={async () => session} />);
  expect(await screen.findByText(/No key yet/)).toBeVisible();
  const field = screen.getByLabelText("OpenRouter key");
  fireEvent.change(field, { target: { value: invented } });
  fireEvent.submit(field.closest("form") as HTMLFormElement);
  expect(await screen.findByText(/Your OpenRouter key ending 1234/)).toBeVisible();
  expect(screen.getByLabelText("OpenRouter key")).toHaveValue("");
  expect(screen.getByLabelText("Spend on your key")).toHaveTextContent("$1.25");
  expect(document.body.textContent).not.toContain(invented);
  const put = fetch.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(put?.[0]).toBe("/api/agent-key");
  expect(JSON.parse(String(put?.[1]?.body))).toEqual({ key: invented });
});

it("creates, turns off and deletes a skill with the revision it read", async () => {
  const skill = {
    id: "s1",
    name: "Month-end close",
    description: "When I close the month",
    instructions: "1. Sync every source.",
    enabled: true,
    revision: 4,
  };
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) =>
    String(input).endsWith("/skills")
      ? json([skill])
      : json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 }),
  );
  const save = vi.fn();
  render(
    <AgentSettings
      entity={entity}
      concealed={false}
      busy={false}
      refresh={0}
      guard={() => true}
      dirty={vi.fn()}
      save={save}
      credentials={async () => session}
    />,
  );
  const on = await screen.findByLabelText("Use Month-end close");
  fireEvent.click(on);
  expect(save).toHaveBeenLastCalledWith(
    {
      method: "PUT",
      path: "/api/entities/entity/agent/skills/s1",
      body: {
        name: "Month-end close",
        description: "When I close the month",
        instructions: "1. Sync every source.",
        enabled: false,
        expected_revision: 4,
      },
    },
    expect.any(Function),
  );
  // Delete asks once, naming the skill.
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete Month-end close" }));
  expect(save).toHaveBeenLastCalledWith(
    {
      method: "DELETE",
      path: "/api/entities/entity/agent/skills/s1",
      body: { expected_revision: 4 },
    },
    expect.any(Function),
  );
  // A new skill cannot be saved until it has a name, a when-to-use line and instructions.
  fireEvent.click(screen.getByRole("button", { name: "New skill" }));
  const dialog = screen.getByRole("dialog", { name: "New skill" });
  const submit = within(dialog).getByRole("button", { name: "Save skill" });
  fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Receipts" } });
  fireEvent.change(within(dialog).getByLabelText("When to use"), {
    target: { value: "When I attach a receipt" },
  });
  expect(submit).toBeDisabled();
  fireEvent.change(within(dialog).getByLabelText("Instructions (Markdown)"), {
    target: { value: "- One entry per purchase." },
  });
  fireEvent.click(submit);
  expect(save).toHaveBeenLastCalledWith(
    {
      method: "POST",
      path: "/api/entities/entity/agent/skills",
      body: {
        name: "Receipts",
        description: "When I attach a receipt",
        instructions: "- One entry per purchase.",
        enabled: true,
      },
    },
    expect.any(Function),
  );
});

it("drafts a skill with Vicino: one question, then fills the fields for review", async () => {
  const drafted = {
    name: "Month-end close",
    description: "When I ask to close the month",
    instructions: "1. Sync, then review.\n2. Tell me what needs me.",
  };
  const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    if (url.endsWith("/skills/draft")) {
      const body = JSON.parse(String(init?.body));
      return json(
        body.answers.length === 0
          ? { question: { question: "Which steps?", why: "", options: ["Sync, then review"] } }
          : { draft: drafted },
      );
    }
    if (url.endsWith("/skills")) return json([]);
    return json({ enabled: true, mode: "ask_first", instructions: "", revision: 1 });
  });
  const save = vi.fn();
  render(
    <AgentSettings
      entity={entity}
      concealed={false}
      busy={false}
      refresh={0}
      guard={() => true}
      dirty={vi.fn()}
      save={save}
      credentials={async () => session}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "New skill" }));
  const dialog = screen.getByRole("dialog", { name: "New skill" });
  fireEvent.change(within(dialog).getByLabelText("Ask Vicino"), {
    target: { value: "Help me write a month-end close skill" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Ask" }));
  fireEvent.click(await within(dialog).findByRole("button", { name: "Sync, then review" }));
  await waitFor(() => expect(within(dialog).getByLabelText("Name")).toHaveValue(drafted.name));
  expect(within(dialog).getByLabelText("When to use")).toHaveValue(drafted.description);
  expect(within(dialog).getByLabelText("Instructions (Markdown)")).toHaveValue(
    drafted.instructions,
  );
  // The second round carried the first answer; the draft is not saved until Save.
  const rounds = fetch.mock.calls.filter(([url]) => String(url).endsWith("/skills/draft"));
  expect(JSON.parse(String(rounds[1][1]?.body))).toEqual({
    request: "Help me write a month-end close skill",
    answers: [{ question: "Which steps?", answer: "Sync, then review" }],
    draft_now: false,
  });
  expect(new Headers(rounds[0][1]?.headers).get("X-CSRF-Token")).toBe("synthetic");
  expect(save).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Save skill" }));
  expect(save).toHaveBeenLastCalledWith(
    {
      method: "POST",
      path: "/api/entities/entity/agent/skills",
      body: { ...drafted, enabled: true },
    },
    expect.any(Function),
  );
});

it("shows a drafted skill on its pending card as Markdown", () => {
  render(
    <PendingCard
      change={{
        id: "p1",
        tool: "save_skill",
        summary: "Add skill Weekly check-in",
        status: "pending",
        created_by_interface: "mcp",
        input: {
          name: "Weekly check-in",
          description: "When I ask for my weekly check-in",
          instructions: "1. Read the inbox.",
        },
        created_at: "2026-11-28T12:00:00Z",
        revision: 1,
      }}
      canApply
      entityName="Synthetic"
      disabled={false}
      edited={null}
      edit={vi.fn()}
      problem=""
      apply={vi.fn()}
      dismiss={vi.fn()}
    />,
  );
  expect(screen.getByText("Weekly check-in")).toBeVisible();
  expect(screen.getByText("When I ask for my weekly check-in")).toBeVisible();
  expect(screen.getByRole("listitem")).toHaveTextContent("Read the inbox.");
});
