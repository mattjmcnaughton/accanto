import { useState } from "react";
import { decimalToCents, formatMoney } from "../../lib/format";
import { Chart, Dialog, Icon, type Series } from "../../ui";
import { type ChartSpec, parseChartSpec, tokenColor } from "./chartSpec";
import "./agent.css";

type Row = number;

/**
 * A chart Vicino attached to a reply. It draws with the app's own Chart, so hover, tap, drag and
 * arrow keys read every series on one point, and it follows the theme. Each legend chip hides or
 * shows its series, Table shows the same figures as rows, and Expand opens it full size.
 */
export function ReplyChart({ spec: raw }: { spec: unknown }) {
  const spec = parseChartSpec(raw);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [table, setTable] = useState(false);
  const [big, setBig] = useState(false);
  if (!spec) return <p className="agent-chart-bad note">This chart could not be shown.</p>;

  const toggle = (key: string) =>
    setHidden((now) => {
      const next = new Set(now);
      if (!next.delete(key)) next.add(key);
      // Never hide every series: an empty plot reads as a broken one.
      return next.size === spec.series.length ? now : next;
    });
  const body = <ChartBody spec={spec} hidden={hidden} toggle={toggle} table={table} tall={big} />;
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
      {big && (
        // Escape closes this dialog (its cancel event), and must not also reach Vicino's panel,
        // which closes on Escape.
        <div onKeyDown={(e) => e.key === "Escape" && e.stopPropagation()}>
          <Dialog title={spec.title} onClose={() => setBig(false)} className="agent-chart-big">
            {body}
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
