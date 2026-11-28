import { useEffect, useRef, useState } from "react";
import { decimalToCents, formatMoney } from "../../lib/format";
import type { GrowthChartRequest, GrowthChartResult } from "../../lib/projections";
import { Chart, Dialog, Icon, type Series } from "../../ui";
import {
  type ChartControl,
  type ChartControls,
  type ChartSpec,
  parseChartSpec,
  tokenColor,
} from "./chartSpec";
import "./agent.css";

type Row = number;

/** Asks the server to rebuild a growth chart from changed controls. */
export type Rebuild = (body: GrowthChartRequest, signal: AbortSignal) => Promise<GrowthChartResult>;

/**
 * A chart Vicino attached to a reply. It draws with the app's own Chart, so hover, tap, drag and
 * arrow keys read every series on one point, and it follows the theme. Each legend chip hides or
 * shows its series, Table shows the same figures as rows, and Expand opens it full size. A growth
 * chart with controls also offers "Try other assumptions" when `rebuild` is given.
 */
export function ReplyChart({ spec: raw, rebuild }: { spec: unknown; rebuild?: Rebuild }) {
  const original = parseChartSpec(raw);
  const [current, setCurrent] = useState<ChartSpec | null>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [table, setTable] = useState(false);
  const [big, setBig] = useState(false);
  const [open, setOpen] = useState(false);
  const assumptions = useAssumptions(original, rebuild, open, setCurrent);
  if (!original) return <p className="agent-chart-bad note">This chart could not be shown.</p>;
  const spec = current ?? original;

  const toggle = (key: string) =>
    setHidden((now) => {
      const next = new Set(now);
      if (!next.delete(key)) next.add(key);
      // Never hide every series: an empty plot reads as a broken one.
      return next.size === spec.series.length ? now : next;
    });
  const body = <ChartBody spec={spec} hidden={hidden} toggle={toggle} table={table} tall={big} />;
  const controls = assumptions && <AssumptionControls {...assumptions} />;
  return (
    <section className="agent-chart card" aria-label={spec.title}>
      <header>
        <b>{spec.title}</b>
        <span className="spacer" />
        <button
          type="button"
          className="btn sm quiet"
          aria-pressed={table}
          onClick={() => setTable((t) => !t)}
        >
          Table
        </button>
        <button
          type="button"
          className="icon-btn"
          aria-label="Expand chart"
          onClick={() => setBig(true)}
        >
          <Icon name="expand" />
        </button>
      </header>
      {body}
      {controls &&
        (open ? (
          controls
        ) : (
          <button
            type="button"
            className="btn sm quiet agent-chart-try"
            onClick={() => setOpen(true)}
          >
            Try other assumptions
          </button>
        ))}
      {big && (
        // Escape closes this dialog (its cancel event), and must not also reach Vicino's panel,
        // which closes on Escape.
        <div onKeyDown={(e) => e.key === "Escape" && e.stopPropagation()}>
          <Dialog title={spec.title} onClose={() => setBig(false)} className="agent-chart-big">
            {/* On a wide screen the controls sit beside the chart, so both stay in view. */}
            <div className="agent-chart-big-grid">
              {body}
              {open && controls}
            </div>
          </Dialog>
        </div>
      )}
    </section>
  );
}

function ChartBody({
  spec,
  hidden,
  toggle,
  table,
  tall,
}: {
  spec: ChartSpec;
  hidden: Set<string>;
  toggle: (key: string) => void;
  table: boolean;
  tall: boolean;
}) {
  const visible = spec.series.filter((s) => !hidden.has(s.key));
  const series: Series<Row>[] = visible.map((s) => ({
    key: s.key,
    name: s.name,
    color: tokenColor(s.color),
    line: s.line === "solid" ? undefined : s.line,
    pick: (i) => {
      const v = s.values[i];
      return v === null ? null : decimalToCents(v);
    },
  }));
  // With every shown figure unknown there is no scale to draw; never plot unknown as zero.
  const known = visible.some((s) => s.values.some((v) => v !== null));
  const rows = spec.points.map((_, i) => i);
  const last = rows.length - 1;
  const every = Math.max(1, Math.ceil(rows.length / (tall ? 10 : 5)));
  return (
    <div className={`agent-chart-body${tall ? " tall" : ""}`}>
      {table ? (
        <section
          className="md-table agent-chart-table"
          aria-label={`${spec.title} as a table`}
          // biome-ignore lint/a11y/noNoninteractiveTabindex: Keyboard users scroll the table.
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th />
                {visible.map((s) => (
                  <th key={s.key} className="num">
                    {s.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {spec.points.map((p, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: one row per point.
                <tr key={i}>
                  <th scope="row">{p}</th>
                  {visible.map((s) => (
                    <td key={s.key} className="num">
                      {formatMoney(s.values[i])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : !known ? (
        <p className="note agent-chart-empty">
          Every figure shown here is unknown, so there is nothing to draw.
        </p>
      ) : (
        <Chart
          rows={rows}
          series={series}
          bars={spec.kind === "bars"}
          title={spec.unit}
          label={`${spec.title}, by point`}
          when={(i) => spec.points[i]}
          // Counted back from the latest point, which always shows, so the last two never collide.
          tick={(i) => ((last - i) % every === 0 ? spec.points[i] : null)}
          marker={spec.marker}
        />
      )}
      <div className="agent-chart-keys">
        {spec.series.map((s) => (
          <button
            key={s.key}
            type="button"
            className="agent-chart-chip"
            aria-pressed={!hidden.has(s.key)}
            style={{ "--c": tokenColor(s.color) } as React.CSSProperties}
            onClick={() => toggle(s.key)}
          >
            {s.name}
          </button>
        ))}
      </div>
      <small className="note">From {spec.source}</small>
    </div>
  );
}

type Values = Record<string, string | null>;
// What the server accepts for a control; it keeps the value within range itself.
const TYPED = /^-?\d{1,13}(\.\d{1,4})?$/;
const valuesOf = (c: ChartControls): Values =>
  Object.fromEntries(c.numbers.map((n) => [n.key, n.value]));

/**
 * The state of a growth chart's controls, shared by the inline card and the expanded dialog.
 * Nothing loads until the owner opens them; each change waits for a pause, cancels the request
 * before it, and shows the chart the server built with the values it used. Nothing is saved.
 */
function useAssumptions(
  original: ChartSpec | null,
  rebuild: Rebuild | undefined,
  open: boolean,
  show: (spec: ChartSpec | null) => void,
) {
  const initial = original?.controls ?? null;
  const [values, setValues] = useState<Values>(() => (initial ? valuesOf(initial) : {}));
  const [picked, setPicked] = useState<string[]>(initial?.investment_ids ?? []);
  const [investments, setInvestments] = useState<GrowthChartResult["investments"] | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  // Bumped by each change the owner makes; 0 loads the options when the controls first open.
  const [ask, setAsk] = useState(0);
  const latest = useRef({ values, picked });
  latest.current = { values, picked };

  // The request reads the latest values; ask and open alone say when to send it.
  // biome-ignore lint/correctness/useExhaustiveDependencies: see above.
  useEffect(() => {
    if (!open || !rebuild || !initial || !original) return;
    const abort = new AbortController();
    setBusy(true);
    const wait = setTimeout(async () => {
      const { values: v, picked: ids } = latest.current;
      try {
        const result = await rebuild(
          {
            title: original.title,
            basis: initial.basis,
            start: v.start ?? "0",
            monthly_contribution: v.monthly_contribution ?? "0",
            annual_return_percent: v.annual_return_percent ?? "0",
            years: v.years ?? "1",
            ...(initial.basis === "nominal"
              ? { inflation_percent: v.inflation_percent ?? "0" }
              : {}),
            target: v.target ?? null,
            investment_ids: ids,
          },
          abort.signal,
        );
        const chart = parseChartSpec(result.chart);
        if (!chart?.controls) throw new Error("bad chart");
        setInvestments(result.investments);
        setValues(valuesOf(chart.controls));
        setNotes(
          Object.fromEntries(
            chart.controls.numbers
              .filter((n) => result.adjusted.includes(n.key))
              .map((n) => [n.key, `Kept within ${n.min} to ${n.max}`]),
          ),
        );
        setProblem("");
        // The first load only fetches the options; the chart is still Vicino's.
        if (ask) show(chart);
      } catch (error) {
        if (abort.signal.aborted) return;
        setProblem(
          error instanceof Error && error.message !== "bad chart"
            ? error.message
            : "This chart could not be updated.",
        );
      } finally {
        if (!abort.signal.aborted) setBusy(false);
      }
    }, 150);
    return () => {
      clearTimeout(wait);
      abort.abort();
    };
  }, [ask, open]);

  if (!initial || !rebuild || !original) return null;
  const changed = () => setAsk((n) => n + 1);
  return {
    numbers: initial.numbers,
    values,
    notes,
    problem,
    busy,
    investments,
    picked,
    edited:
      ask > 0 && current(values, picked) !== current(valuesOf(initial), initial.investment_ids),
    set: (key: string, value: string | null) => {
      setValues((now) => ({ ...now, [key]: value }));
      setNotes((now) => ({ ...now, [key]: "" }));
      changed();
    },
    toggle: (id: string) => {
      setPicked((now) => (now.includes(id) ? now.filter((p) => p !== id) : [...now, id]));
      changed();
    },
    reset: () => {
      setValues(valuesOf(initial));
      setPicked(initial.investment_ids);
      setNotes({});
      setProblem("");
      setAsk(0);
      show(null);
    },
  };
}
const current = (values: Values, picked: string[]) => JSON.stringify([values, [...picked].sort()]);

type Assumptions = NonNullable<ReturnType<typeof useAssumptions>>;

function AssumptionControls(a: Assumptions) {
  const chosen = a.picked.length > 0;
  const withBalance = a.investments?.filter((i) => i.balance !== null) ?? [];
  return (
    <fieldset className="agent-chart-controls" aria-busy={a.busy}>
      <legend className="note">Try other assumptions</legend>
      {withBalance.length > 0 && (
        <fieldset className="agent-chart-pick">
          <legend>Start from investments</legend>
          <div className="agent-chart-keys">
            {withBalance.map((i) => (
              <button
                key={i.id}
                type="button"
                className="agent-chart-chip"
                aria-pressed={a.picked.includes(i.id)}
                style={{ "--c": tokenColor("invest") } as React.CSSProperties}
                onClick={() => a.toggle(i.id)}
              >
                {i.name} · {formatMoney(i.balance)}
              </button>
            ))}
          </div>
        </fieldset>
      )}
      {a.numbers.map((c) => (
        <NumberControl
          key={c.key}
          control={c}
          value={a.values[c.key] ?? null}
          note={a.notes[c.key] ?? ""}
          locked={c.key === "start" && chosen}
          set={(v) => a.set(c.key, v)}
        />
      ))}
      {a.problem && (
        <p className="note agent-chart-problem" role="alert">
          {a.problem}
        </p>
      )}
      <div className="agent-chart-foot">
        <button type="button" className="btn sm quiet" disabled={!a.edited} onClick={a.reset}>
          Reset to Vicino's
        </button>
        <span className="spacer" />
        <small className="note">Illustrative, not saved</small>
      </div>
    </fieldset>
  );
}

/** A slider and a typed field for one number; a target has only the field, and may be empty. */
function NumberControl({
  control: c,
  value,
  note,
  locked,
  set,
}: {
  control: ChartControl;
  value: string | null;
  note: string;
  locked: boolean;
  set: (value: string | null) => void;
}) {
  const [draft, setDraft] = useState(value ?? "");
  const [bad, setBad] = useState(false);
  useEffect(() => setDraft(value ?? ""), [value]);
  const id = `ctl-${c.key}-${useRef(Math.random().toString(36).slice(2)).current}`;
  const commit = () => {
    const typed = draft.replace(/[$,\s%]/g, "");
    if (typed === (value ?? "")) return setBad(false);
    if (typed === "" && c.key === "target") return set(null);
    if (!TYPED.test(typed)) {
      setBad(true);
      return setDraft(value ?? "");
    }
    setBad(false);
    set(typed);
  };
  const said = bad ? "Enter a number." : locked ? "The chosen investments' balances." : note;
  return (
    <div className="agent-chart-number">
      <label htmlFor={id}>{c.label}</label>
      <input
        id={id}
        inputMode="decimal"
        value={draft}
        disabled={locked}
        placeholder={c.key === "target" ? "None" : undefined}
        aria-describedby={said ? `${id}-note` : undefined}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && commit()}
      />
      {c.slider_max !== null && (
        <input
          type="range"
          aria-label={`${c.label} slider`}
          min={c.min}
          max={c.slider_max}
          step={c.step}
          value={value ?? c.min}
          disabled={locked}
          onChange={(e) => set(e.target.value)}
        />
      )}
      {said && (
        <output id={`${id}-note`} className="note">
          {said}
        </output>
      )}
    </div>
  );
}
