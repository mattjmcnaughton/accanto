import { z } from "zod";

/**
 * A chart in a Vicino reply (design preview). The server builds it from a read tool's result;
 * the model only chooses which read and which series. The client still treats it as untrusted:
 * every field is closed, colors are token names rather than CSS, text is plain and length capped,
 * and amounts are decimal strings. A spec that fails to parse renders as a short notice instead.
 */
const TOKENS = ["income", "fixed", "free", "save", "invest", "give", "none", "ink"] as const;
const text = (max: number) => z.string().min(1).max(max);
const money = z
  .string()
  .regex(/^-?\d{1,12}(\.\d{1,2})?$/)
  .nullable();

const decimal = z.string().regex(/^-?\d{1,12}(\.\d{1,2})?$/);
export const CONTROL_KEYS = [
  "start",
  "monthly_contribution",
  "annual_return_percent",
  "years",
  "inflation_percent",
  "target",
] as const;

/**
 * A growth chart's assumptions the owner may change on the chart. The server defines every
 * control (label, range and step) and rebuilds the chart from changed values; the model and any
 * text from payees or notes never reach them.
 */
const ControlsSchema = z
  .object({
    basis: z.enum(["real", "nominal"]),
    numbers: z
      .array(
        z
          .object({
            key: z.enum(CONTROL_KEYS),
            label: text(40),
            /** Null only for a target that is not set. */
            value: decimal.nullable(),
            min: decimal,
            max: decimal,
            step: decimal,
            /** Null: a field without a slider. */
            slider_max: decimal.nullable(),
          })
          .strict(),
      )
      .min(1)
      .max(6)
      .refine((all) => new Set(all.map((c) => c.key)).size === all.length, "duplicate key"),
    investment_ids: z.array(z.string().uuid()).max(50).default([]),
  })
  .strict();

export const ChartSpecSchema = z
  .object({
    version: z.literal(1),
    kind: z.enum(["line", "bars"]),
    title: text(80),
    /** The y axis title, such as "Spent per month". */
    unit: text(40),
    /** What the figures were read from, shown under the chart. */
    source: text(120),
    /** One label per point, such as "Nov 2026". */
    points: z.array(text(24)).min(1).max(240),
    series: z
      .array(
        z
          .object({
            key: z.string().regex(/^[a-z0-9_-]{1,32}$/),
            name: text(40),
            color: z.enum(TOKENS),
            line: z.enum(["solid", "dashed", "dotted"]).default("solid"),
            values: z.array(money),
          })
          .strict(),
      )
      .min(1)
      .max(8),
    /** A point index to mark with a dashed line, such as the FIRE year. */
    marker: z.number().int().nonnegative().nullable().default(null),
    controls: ControlsSchema.nullable().default(null),
  })
  .strict()
  .superRefine((spec, ctx) => {
    for (const [i, s] of spec.series.entries())
      if (s.values.length !== spec.points.length)
        ctx.addIssue({ code: "custom", path: ["series", i], message: "length mismatch" });
    if (new Set(spec.series.map((s) => s.key)).size !== spec.series.length)
      ctx.addIssue({ code: "custom", path: ["series"], message: "duplicate key" });
    if (spec.marker !== null && spec.marker >= spec.points.length)
      ctx.addIssue({ code: "custom", path: ["marker"], message: "out of range" });
  });

export type ChartSpec = z.infer<typeof ChartSpecSchema>;

/** The spec, or null when it is not one this client can draw safely. */
export function parseChartSpec(value: unknown): ChartSpec | null {
  const result = ChartSpecSchema.safeParse(value);
  return result.success ? result.data : null;
}

export const tokenColor = (token: ChartSpec["series"][number]["color"]) =>
  token === "ink" ? "var(--ink2)" : `var(--c-${token})`;

export type ChartControls = NonNullable<ChartSpec["controls"]>;
export type ChartControl = ChartControls["numbers"][number];
