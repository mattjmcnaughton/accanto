import { useState } from "react";
import type { LoadState, UUID } from "../../lib/api";
import { fmtDate } from "../../lib/format";
import {
  type LinkedRoutine,
  type MoneySystem as System,
  type Version,
  type VersionSummary,
  diffLines,
  moneySystem,
} from "../../lib/moneySystem";
import { routines } from "../../lib/routines";
import { Empty, Head, Wait } from "../../ui";
import { Markdown } from "../agent/Markdown";
import { hrefFor } from "../workspace/Workspace";
import { type ScreenProps, useLoad } from "../workspace/shared";
import "./moneySystem.css";

type View =
  | { kind: "current" }
  | { kind: "history" }
  | { kind: "version"; number: number }
  | { kind: "compare"; from: number; to: number }
  | { kind: "edit" };

const MAX_BODY = 20000;

/** The Entity's Money system: the latest version, its history, a compare and the editor. */
export function MoneySystem(p: ScreenProps & { view?: View }) {
  const [view, setView] = useState<View>(p.view ?? { kind: "current" });
  const [reload, setReload] = useState(0);
  const state = useLoad(() => moneySystem.read(p.entity.id), [p.entity.id, p.refresh, reload]);
  if (p.concealed) return null;
  const go = (next: View) => {
    if (!p.guard()) return;
    p.dirty(false);
    setView(next);
  };

  if (state.kind === "loading")
    return (
      <section className="screen ms-screen" aria-label="Money system">
        <Head title="Money system" />
        <output className="card pad sk-card" aria-label="Loading money system">
          <div className="sk" style={{ width: "40%", height: 20 }} />
          <div className="sk" style={{ height: 80 }} />
        </output>
      </section>
    );
  if ("error" in state)
    return (
      <section className="screen ms-screen" aria-label="Money system">
        <Head title="Money system" />
        <div className="banner bad" role="alert">
          <span>Could not load your money system. {state.error.message}</span>
          <button type="button" className="btn sm" onClick={() => setReload((n) => n + 1)}>
            Try again
          </button>
        </div>
      </section>
    );
  const system: System =
    state.kind === "ready" ? state.data : { latest: null, versions: [], count: 0 };
  const latest = system.latest;

  if (view.kind === "edit")
    return (
      <Editor
        {...p}
        latest={latest}
        cancel={() => go({ kind: "current" })}
        saved={() => {
          p.dirty(false);
          setView({ kind: "current" });
          setReload((n) => n + 1);
        }}
      />
    );
  if (!latest)
    return (
      <section className="screen ms-screen" aria-label="Money system">
        <Head title="Money system" />
        <Empty
          title="Write down how your money works"
          action={
            <button type="button" className="btn pri" onClick={() => go({ kind: "edit" })}>
              Start writing
            </button>
          }
        >
          How accounts flow, your rules of thumb, how you give and why you budget this way. Save a
          new version whenever it changes.
        </Empty>
      </section>
    );
  if (view.kind === "history")
    return <History {...p} versions={system.versions} count={system.count} go={go} />;
  if (view.kind === "version") return <Past {...p} number={view.number} go={go} />;
  if (view.kind === "compare")
    return <Compare {...p} versions={system.versions} from={view.from} to={view.to} go={go} />;
  return (
    <section className="screen ms-screen" aria-label="Money system">
      <Head
        title="Money system"
        sub={<Byline v={latest} />}
        tip="How your money works and why, in your words. Each save keeps the old version. Vicino reads it for context; your Instructions tell Vicino how to behave."
      >
        <button type="button" className="btn" onClick={() => go({ kind: "history" })}>
          History
        </button>
        <button
          type="button"
          className="btn pri"
          disabled={p.busy}
          onClick={() => go({ kind: "edit" })}
        >
          Edit
        </button>
      </Head>
      <Body v={latest} />
    </section>
  );
}

const VIA: Partial<Record<VersionSummary["interface"], string>> = {
  agent: "via Vicino",
  mcp: "via MCP",
};
/** " · email via Vicino", or as much of it as is known. */
const who = (v: VersionSummary) => {
  const parts = [v.saved_by, VIA[v.interface]].filter(Boolean).join(" ");
  return parts ? ` · ${parts}` : "";
};

function Byline({ v }: { v: VersionSummary }) {
  return (
    <>
      Version {v.number} · {fmtDate(v.saved_at.slice(0, 10))}
      {who(v)}
    </>
  );
}

function Body({ v }: { v: Version }) {
  return (
    <>
      <article className="card pad ms-body">
        <Markdown text={v.body} />
      </article>
      <Routines list={v.routines} />
    </>
  );
}

function Routines({ list }: { list: LinkedRoutine[] }) {
  if (list.length === 0) return null;
  return (
    <div className="ms-routines">
      <span className="cap">Routines</span>
      {list.map((r) => (
        <a key={r.uuid} className="chip" href={hrefFor("routines")}>
          {r.name}
          {!r.active && " (archived)"}
        </a>
      ))}
    </div>
  );
}

type Go = (view: View) => void;

function Back({
  go,
  to = { kind: "current" },
  label = "Money system",
}: { go: Go; to?: View; label?: string }) {
  return (
    <button type="button" className="btn sm quiet ms-back" onClick={() => go(to)}>
      ← {label}
    </button>
  );
}

function History(p: ScreenProps & { versions: VersionSummary[]; count: number; go: Go }) {
  return (
    <section className="screen ms-screen" aria-label="Money system history">
      <Back go={p.go} />
      <Head title="History" sub={`${p.count} versions, newest first`} />
      <ol className="card ms-list" aria-label="Versions, newest first">
        {p.versions.map((v, index) => (
          <li key={v.number} className="ms-row">
            <div className="ms-row-main">
              <span className="ms-row-title">
                Version {v.number}
                {index === 0 && <span className="chip good">Current</span>}
              </span>
              <small>
                {fmtDate(v.saved_at.slice(0, 10))}
                {who(v)}
                {v.note && ` · ${v.note}`}
              </small>
            </div>
            <div className="ms-row-acts">
              {v.number > 1 && (
                <button
                  type="button"
                  className="btn sm quiet"
                  onClick={() => p.go({ kind: "compare", from: v.number - 1, to: v.number })}
                >
                  Changes
                </button>
              )}
              <button
                type="button"
                className="btn sm"
                onClick={() => p.go({ kind: "version", number: v.number })}
              >
                View
              </button>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Past(p: ScreenProps & { number: number; go: Go }) {
  const state = useLoad(() => moneySystem.version(p.entity.id, p.number), [p.entity.id, p.number]);
  return (
    <section className="screen ms-screen" aria-label={`Money system version ${p.number}`}>
      <Back go={p.go} to={{ kind: "history" }} label="History" />
      {state.kind === "ready" ? (
        <>
          <Head title={`Version ${p.number}`} sub={<Byline v={state.data} />} />
          {state.data.note && <p className="note">{state.data.note}</p>}
          <Body v={state.data} />
        </>
      ) : (
        <Loaded state={state} />
      )}
    </section>
  );
}

function Loaded({ state }: { state: LoadState<unknown> }) {
  if ("error" in state)
    return (
      <div className="banner bad" role="alert">
        Could not load this version. {state.error.message}
      </div>
    );
  return <Wait>Loading version</Wait>;
}

function Compare(
  p: ScreenProps & { versions: VersionSummary[]; from: number; to: number; go: Go },
) {
  const a = useLoad(() => moneySystem.version(p.entity.id, p.from), [p.entity.id, p.from]);
  const b = useLoad(() => moneySystem.version(p.entity.id, p.to), [p.entity.id, p.to]);
  const pick = (value: number, set: (n: number) => View, label: string) => (
    <select
      className="input sm"
      aria-label={label}
      value={value}
      onChange={(event) => p.go(set(Number(event.target.value)))}
    >
      {p.versions.map((v) => (
        <option key={v.number} value={v.number}>
          Version {v.number}
        </option>
      ))}
    </select>
  );
  return (
    <section className="screen ms-screen" aria-label="Compare versions">
      <Back go={p.go} to={{ kind: "history" }} label="History" />
      <Head title="Compare">
        <div className="ms-pick">
          {pick(p.from, (n) => ({ kind: "compare", from: n, to: p.to }), "Older version")}
          <span aria-hidden="true">→</span>
          {pick(p.to, (n) => ({ kind: "compare", from: p.from, to: n }), "Newer version")}
        </div>
      </Head>
      {a.kind === "ready" && b.kind === "ready" ? (
        <Changes before={a.data} after={b.data} />
      ) : (
        <Loaded state={a.kind !== "ready" ? a : b} />
      )}
    </section>
  );
}

function Changes({ before, after }: { before: Version; after: Version }) {
  const lines = diffLines(before.body, after.body);
  const had = new Set(before.routines.map((r) => r.uuid));
  const has = new Set(after.routines.map((r) => r.uuid));
  const linked = after.routines.filter((r) => !had.has(r.uuid));
  const unlinked = before.routines.filter((r) => !has.has(r.uuid));
  const changed = lines.some((l) => l.kind !== "same");
  return (
    <>
      {after.note && <p className="note">{after.note}</p>}
      {changed ? (
        <ol className="card ms-diff" aria-label="Changed lines">
          {lines.map((l, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: lines have no identity beyond position.
            <li key={index} className={`ms-line ${l.kind}`}>
              <span
                className="ms-mark"
                aria-label={l.kind === "add" ? "Added" : l.kind === "del" ? "Removed" : undefined}
              >
                {l.kind === "add" ? "+" : l.kind === "del" ? "−" : ""}
              </span>
              <span>{l.text || " "}</span>
            </li>
          ))}
        </ol>
      ) : (
        <p className="note">The text is the same.</p>
      )}
      {(linked.length > 0 || unlinked.length > 0) && (
        <p className="ms-routines">
          <span className="cap">Routines</span>
          {linked.map((r) => (
            <span key={r.uuid} className="chip good">
              + {r.name}
            </span>
          ))}
          {unlinked.map((r) => (
            <span key={r.uuid} className="chip bad">
              − {r.name}
            </span>
          ))}
        </p>
      )}
    </>
  );
}

function Editor(
  p: ScreenProps & { latest: Version | null; cancel: () => void; saved: () => void },
) {
  const [body, setBody] = useState(p.latest?.body ?? "");
  const [note, setNote] = useState("");
  const [linked, setLinked] = useState<Set<UUID>>(
    () => new Set(p.latest?.routines.map((r) => r.uuid) ?? []),
  );
  const list = useLoad(() => routines.list(p.entity.id), [p.entity.id], { share: "routines" });
  const choices = list.kind === "ready" ? list.data.filter((r) => r.active) : [];
  const next = (p.latest?.number ?? 0) + 1;
  const touch = () => p.dirty(true);
  return (
    <section className="screen ms-screen" aria-label="Edit money system">
      <form
        className="ms-edit"
        onSubmit={(event) => {
          event.preventDefault();
          p.save(
            moneySystem.save(p.entity.id, {
              body,
              note,
              routine_ids: [...linked],
              expected_number: p.latest?.number ?? 0,
            }),
            p.saved,
          );
        }}
      >
        <Head
          title={p.latest ? "Edit money system" : "Money system"}
          sub={`Saves as version ${next}`}
        >
          <button type="button" className="btn quiet" onClick={p.cancel}>
            Cancel
          </button>
          <button type="submit" className="btn pri" disabled={p.busy || !body.trim()}>
            Save version {next}
          </button>
        </Head>
        <fieldset className="card pad ms-fields" disabled={p.busy}>
          <textarea
            className="input ms-text"
            aria-label="Money system, in Markdown"
            rows={18}
            maxLength={MAX_BODY}
            placeholder={
              "## How money flows\n\n## Rules of thumb\n\n## Giving\n\n## Why we budget this way"
            }
            value={body}
            onChange={(event) => {
              setBody(event.target.value);
              touch();
            }}
          />
          {body.trim() && (
            <details className="agent-md-preview">
              <summary>Preview</summary>
              <Markdown text={body} />
            </details>
          )}
          <label className="field">
            <span>What changed</span>
            <input
              className="input"
              maxLength={200}
              placeholder="Optional"
              value={note}
              onChange={(event) => {
                setNote(event.target.value);
                touch();
              }}
            />
          </label>
          {choices.length > 0 && (
            <fieldset className="ms-link">
              <legend>Routines</legend>
              {choices.map((r) => (
                <label key={r.uuid} className="ms-check">
                  <input
                    type="checkbox"
                    checked={linked.has(r.uuid)}
                    onChange={(event) => {
                      const set = new Set(linked);
                      if (event.target.checked) set.add(r.uuid);
                      else set.delete(r.uuid);
                      setLinked(set);
                      touch();
                    }}
                  />
                  {r.name}
                </label>
              ))}
            </fieldset>
          )}
        </fieldset>
      </form>
    </section>
  );
}
