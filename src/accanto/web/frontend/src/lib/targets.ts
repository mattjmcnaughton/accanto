import { fmtMonth, formatMoney, plural } from "./format";

/** The server's on-track check for a dated target (TDD 29); never computed here. */
export interface TargetCheck {
  status: "reached" | "on_track" | "behind" | "in_progress" | "missed" | "unknown";
  target: string;
  target_date: string;
  months: number;
  start: string | null;
  monthly_contribution: string | null;
  return_percent: string | null;
  return_source?: "investment" | "default" | null;
  projected: string | null;
  gap: string | null;
  needed_monthly: string | null;
  reached_on: string | null;
  target_today: string | null;
}

const CHIP: Record<TargetCheck["status"], [string, string] | null> = {
  reached: ["Reached", "good"],
  on_track: ["On track", "good"],
  behind: ["Behind", "warn"],
  missed: ["Missed", "bad"],
  unknown: ["Unknown", ""],
  in_progress: null,
};
const month = (iso: string) => fmtMonth(iso.slice(0, 7));
const negative = (amount: string) => amount.startsWith("-");
const abs = (amount: string) => (negative(amount) ? amount.slice(1) : amount);

/** The heading, status chip and lines a card shows for a check. */
export function targetSummary(check: TargetCheck) {
  const lines: string[] = [];
  const s = check;
  if (s.status === "unknown") lines.push("Record a value to check this target.");
  if (s.status === "reached" && s.start)
    lines.push(`At ${formatMoney(s.start)}, already at the target.`);
  if (s.status === "missed" && s.gap)
    lines.push(`The date passed ${formatMoney(s.gap)} short. Edit to set a new date.`);
  if (s.status === "in_progress" && s.gap && s.needed_monthly)
    lines.push(
      `${formatMoney(s.needed_monthly)} a month for ${plural(s.months, "month", "months")} reaches it`,
      `${formatMoney(s.gap)} to go`,
    );
  if ((s.status === "on_track" || s.status === "behind") && s.projected && s.gap) {
    const rate = `${s.return_percent}% a year${s.return_source === "default" ? " (default)" : ""}`;
    const pace =
      s.monthly_contribution && Number(s.monthly_contribution) > 0
        ? `${formatMoney(s.monthly_contribution)} a month`
        : "no contributions";
    lines.push(
      `Projected ${formatMoney(s.projected)} at ${rate} and ${pace}`,
      negative(s.gap)
        ? `${formatMoney(abs(s.gap))} ahead`
        : `${formatMoney(s.gap)} short · ${formatMoney(s.needed_monthly)} a month would reach it`,
    );
    if (s.status === "behind")
      lines.push(
        s.reached_on
          ? `At this pace it's reached around ${month(s.reached_on)}`
          : "At this pace it's not reached within 100 years",
      );
  }
  if (s.target_today && s.status !== "reached")
    lines.push(`≈ ${formatMoney(s.target_today)} in today's dollars`);
  return {
    heading: `Target ${formatMoney(s.target)} by ${month(s.target_date)}`,
    chip: CHIP[s.status],
    lines,
  };
}
