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
