import type { Meta, StoryObj } from "@storybook/react-vite";
import { Markdown } from "../../features/agent/Markdown";
import { type Rebuild, ReplyChart } from "../../features/agent/ReplyChart";
import type { GrowthChartResult } from "../../lib/projections";

// Synthetic figures only, invented for this preview.
const months = ["Jun", "Jul", "Aug", "Sep", "Oct", "Nov"].map((m) => `${m} 2026`);

const spending = {
  version: 1,
  kind: "bars",
  title: "Spending by category, Jun to Nov 2026",
  unit: "Recorded per month",
  source: "summarize_activity, 2026-06-01 to 2026-11-30",
  points: months,
  series: [
    {
      key: "fixed",
      name: "Fixed costs",
      color: "fixed",
      values: ["2410.00", "2410.00", "2465.30", "2410.00", "2498.12", "2410.00"],
    },
    {
      key: "free",
      name: "Guilt-free",
      color: "free",
      values: ["812.40", "1140.75", "690.10", "905.00", "760.55", "642.18"],
    },
    {
      key: "save",
      name: "Saving",
      color: "save",
      values: ["600.00", "600.00", "600.00", "450.00", "600.00", null],
    },
  ],
};

const planVsActual = {
  version: 1,
  kind: "line",
  title: "Guilt-free spending: plan vs recorded",
  unit: "Per month",
  source: "get_monthly_review, Jun to Nov 2026",
  points: months,
  series: [
    {
      key: "plan",
      name: "Planned",
      color: "ink",
      line: "dashed",
      values: ["900.00", "900.00", "900.00", "950.00", "950.00", "950.00"],
    },
    {
      key: "actual",
      name: "Recorded",
      color: "free",
      values: ["812.40", "1140.75", "690.10", "905.00", "760.55", "642.18"],
    },
  ],
};

const years = Array.from({ length: 21 }, (_, i) => (i === 0 ? "Today" : String(2026 + i)));
const grow = (start: number, add: number, rate: number) =>
  years.map((_, i) => {
    let v = start;
    for (let y = 0; y < i; y++) v = v * (1 + rate) + add;
    return v.toFixed(2);
  });
const fire = {
  version: 1,
  kind: "line",
  title: "FIRE projection, today's dollars",
  unit: "Today's dollars",
  source: "project (growth), 5% real return, 24,000.00 a year",
  points: years,
  series: [
    { key: "inv", name: "Investments", color: "invest", values: grow(85000, 24000, 0.05) },
    {
      key: "target",
      name: "FIRE target",
      color: "income",
      line: "dotted",
      values: years.map(() => "800000.00"),
    },
  ],
  marker: 17,
};

const hostile = {
  version: 1,
  kind: "line",
  title: "<img src=x onerror=alert(1)>",
  unit: "x",
  source: "x",
  points: ["a"],
  series: [
    { key: "a", name: "a", color: "red; background:url(https://example.invalid/p)", values: ["1"] },
  ],
  onload: "alert(1)",
};

// Two what-ifs on one chart, as show_chart builds them from stated growth scenarios.
const scenarios = {
  version: 1,
  kind: "line",
  title: "Investing 500 or 1,000 a month",
  unit: "Projected balance",
  source: "project (growth) for each scenario's assumptions",
  points: [
    "Year 1",
    "Year 2",
    "Year 3",
    "Year 4",
    "Year 5",
    "Year 6",
    "Year 7",
    "Year 8",
    "Year 9",
    "Year 10",
    "Year 11",
    "Year 12",
    "Year 13",
    "Year 14",
    "Year 15",
    "Year 16",
    "Year 17",
    "Year 18",
    "Year 19",
    "Year 20",
  ],
  series: [
    {
      key: "scenario_1",
      name: "500 a month",
      color: "invest",
      line: "solid",
      values: [
        "11386.29",
        "18091.89",
        "25132.78",
        "32525.70",
        "40288.28",
        "48438.98",
        "56997.22",
        "65983.37",
        "75418.82",
        "85326.05",
        "95728.65",
        "106651.37",
        "118120.22",
        "130162.52",
        "142806.94",
        "156083.57",
        "170024.04",
        "184661.53",
        "200030.90",
        "216168.73",
      ],
    },
    {
      key: "scenario_2",
      name: "1,000 a month",
      color: "save",
      line: "dashed",
      values: [
        "17522.58",
        "30671.28",
        "44477.43",
        "58973.87",
        "74195.15",
        "90177.48",
        "106958.93",
        "124579.46",
        "143081.01",
        "162507.63",
        "182905.59",
        "204323.45",
        "226812.20",
        "250425.39",
        "275219.24",
        "301252.77",
        "328587.99",
        "357289.97",
        "387427.04",
        "419070.97",
      ],
    },
  ],
  marker: null,
};

// A growth chart with controls; the story's rebuild stands in for the server, which keeps each
// value within its control and computes in Decimal.
const FUNDS = [
  { id: "0b0e5c4e-1f6f-4c55-9f0e-6a1b2c3d4e51", name: "Index fund", balance: "24000.00" },
  { id: "0b0e5c4e-1f6f-4c55-9f0e-6a1b2c3d4e52", name: "Retirement account", balance: "31000.00" },
  { id: "0b0e5c4e-1f6f-4c55-9f0e-6a1b2c3d4e53", name: "No balance yet", balance: null },
];
const LIMITS: Record<string, [string, string, string, string, string | null]> = {
  start: ["Starting balance", "0", "10000000", "0.01", "100000"],
  monthly_contribution: ["Monthly contribution", "0", "1000000", "0.01", "5000"],
  annual_return_percent: ["Annual return (%)", "-50", "50", "0.01", "15"],
  years: ["Years", "1", "100", "1", "50"],
  inflation_percent: ["Inflation (%)", "0", "15", "0.01", "10"],
  target: ["Target", "0.01", "100000000", "0.01", null],
};
function storyChart(v: Record<string, string | null>, ids: string[]) {
  const keep = (k: string, x: string) => {
    const [, lo, hi, step] = LIMITS[k];
    const n = Math.min(Number(hi), Math.max(Number(lo), Number(x)));
    return (Math.round((n - Number(lo)) / Number(step)) * Number(step) + Number(lo)).toFixed(
      step === "1" ? 0 : 2,
    );
  };
  const used: Record<string, string | null> = {};
  const adjusted: string[] = [];
  for (const k of Object.keys(LIMITS)) {
    const x = v[k];
    used[k] = x === null || x === undefined ? null : keep(k, x);
    if (x != null && Number(used[k]) !== Number(x)) adjusted.push(k);
  }
  if (ids.length)
    used.start = FUNDS.filter((f) => ids.includes(f.id))
      .reduce((s, f) => s + Number(f.balance), 0)
      .toFixed(2);
  const years = Number(used.years);
  const rate = (1 + Number(used.annual_return_percent) / 100) ** (1 / 12) - 1;
  const add = Number(used.monthly_contribution);
  const infl = Number(used.inflation_percent ?? 0);
  let b = Number(used.start);
  const balance: string[] = [];
  const paid: string[] = [];
  let marker: number | null = null;
  for (let m = 1; m <= years * 12; m++) {
    b = b * (1 + rate) + add;
    if (m % 12) continue;
    const f = (1 + infl / 100) ** (m / 12);
    if (marker === null && used.target !== null && b / f >= Number(used.target))
      marker = m / 12 - 1;
    balance.push((b / f).toFixed(2));
    paid.push(((add * m) / f).toFixed(2));
  }
  const series = [
    { key: "balance", name: "Balance", color: "invest", values: balance },
    { key: "contributed", name: "Contributed", color: "ink", line: "dashed", values: paid },
    ...(used.target
      ? [
          {
            key: "target",
            name: "Target",
            color: "income",
            line: "dotted",
            values: balance.map(() => used.target),
          },
        ]
      : []),
  ];
  return {
    chart: {
      version: 1,
      kind: "line",
      title: "Investing 500 a month",
      unit: infl ? "Today's dollars" : "Projected balance",
      source: `project (growth) at ${Number(used.annual_return_percent)}% a year${infl ? `, ${infl}% inflation` : ""}`,
      points: balance.map((_, i) => `Year ${i + 1}`),
      series,
      marker,
      controls: {
        basis: "nominal",
        numbers: Object.entries(LIMITS).map(([key, [label, min, max, step, top]]) => ({
          key,
          label,
          value: used[key],
          min,
          max,
          step,
          slider_max: top,
        })),
        investment_ids: ids,
      },
    },
    adjusted,
    investments: FUNDS,
  };
}
const controlled = storyChart(
  {
    start: "40000.00",
    monthly_contribution: "500.00",
    annual_return_percent: "6.00",
    years: "20",
    inflation_percent: "0.00",
    target: null,
  },
  [],
).chart;
const rebuild: Rebuild = async (body) => {
  await new Promise((r) => setTimeout(r, 150));
  return storyChart(
    body as unknown as Record<string, string | null>,
    body.investment_ids,
  ) as GrowthChartResult;
};

function Reply({ intro, spec }: { intro: string; spec: unknown }) {
  return (
    <div className="agent-msg reply" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <Markdown text={intro} />
      <ReplyChart spec={spec} rebuild={rebuild} />
    </div>
  );
}

const meta = {
  title: "Shared/Reply Chart",
  component: Reply,
  // About the agent sidebar's width, so the inline size is the one people see first.
  decorators: [
    (Story) => (
      <div style={{ maxWidth: 400, padding: 16 }}>
        <Story />
      </div>
    ),
  ],
} satisfies Meta<typeof Reply>;
export default meta;
type Story = StoryObj<typeof meta>;

/** Stacked bars; November's saving is unknown, so it is not drawn as zero. */
export const SpendingByCategory: Story = {
  args: {
    intro: "Here is recorded spending by category for the last six months.",
    spec: spending,
  },
};

/** Two lines, the plan dashed. Tap a chip to hide a series. */
export const PlanVsActual: Story = {
  args: {
    intro: "Guilt-free spending came in under plan in five of six months.",
    spec: planVsActual,
  },
};

/** A projection with the year the target is reached marked. This is a projection, not a record. */
export const FireProjection: Story = {
  args: {
    intro: "At the stated assumptions, investments reach the FIRE target in about 17 years.",
    spec: fire,
  },
};

/** A spec with markup, a CSS color and an unknown field: rejected, nothing is drawn. */
export const HostileSpecRejected: Story = {
  args: { intro: "A reply whose chart spec is hostile.", spec: hostile },
};

/** Two what-ifs compared on one chart: a line and a key for each scenario. */
export const ScenariosCompared: Story = {
  args: {
    intro: "Doubling the monthly amount roughly doubles the balance after 20 years.",
    spec: scenarios,
  },
};

/**
 * A growth chart with controls: open "Try other assumptions", drag or type a number (25000 a
 * month is kept to the range), add a target, or start from chosen investments.
 */
export const GrowthWithControls: Story = {
  args: {
    intro: "At 500 a month and 6% a year, 40,000 grows to about 330,000 by year 20.",
    spec: controlled,
  },
};
