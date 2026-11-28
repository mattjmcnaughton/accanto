import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReplyChart } from "./ReplyChart";
import { parseChartSpec } from "./chartSpec";

// Synthetic figures only.
const GOOD = {
  version: 1,
  kind: "line",
  title: "Synthetic plan vs recorded",
  unit: "Per month",
  source: "get_monthly_review",
  points: ["Sep 2026", "Oct 2026"],
  series: [
    { key: "planned", name: "Planned", color: "ink", line: "dashed", values: ["600.00", "600.00"] },
    { key: "recorded", name: "Recorded", color: "free", values: [null, "65.50"] },
  ],
};
const series = (change: object) => ({ ...GOOD, series: [{ ...GOOD.series[1], ...change }] });

afterEach(cleanup);

describe("reply chart specs", () => {
  it("accepts a well-formed spec", () => {
    expect(parseChartSpec(GOOD)?.series[1].values).toEqual([null, "65.50"]);
  });

  it.each([
    ["an extra field", { ...GOOD, onload: "alert(1)" }],
    ["a CSS color", series({ color: "red;background:url(https://example.invalid/p)" })],
    ["an extra series field", series({ style: "position:fixed" })],
    ["a numeric value", series({ values: [65.5, null] })],
    ["an exponent", series({ values: ["1e9", null] })],
    ["a script value", series({ values: ["javascript:alert(1)", null] })],
    ["misaligned values", series({ values: ["1.00"] })],
    ["a markup key", series({ key: "<b>x</b>" })],
    [
      "too many series",
      {
        ...GOOD,
        series: Array.from({ length: 9 }, (_, i) => ({ ...GOOD.series[1], key: `s${i}` })),
      },
    ],
    ["a marker past the end", { ...GOOD, marker: 2 }],
    ["another version", { ...GOOD, version: 2 }],
    ["not an object", "<img src=x onerror=alert(1)>"],
  ])("rejects %s", (_, spec) => {
    expect(parseChartSpec(spec)).toBeNull();
  });

  it("draws nothing from a hostile spec", () => {
    const { container } = render(
      <ReplyChart spec={{ ...GOOD, title: "<img src=x onerror=alert(1)>", onload: "x" }} />,
    );
    expect(screen.getByText("This chart could not be shown.")).toBeInTheDocument();
    expect(container.querySelector("svg, img, figure")).toBeNull();
  });

  it("shows model text as text, never markup", () => {
    const { container } = render(
      <ReplyChart spec={{ ...GOOD, title: "<img src=x onerror=alert(1)>" }} />,
    );
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });

  it("says when every shown figure is unknown instead of drawing zeros", () => {
    const { container } = render(<ReplyChart spec={series({ values: [null, null] })} />);
    expect(screen.getByText(/nothing to draw/)).toBeInTheDocument();
    expect(container.querySelector(".chart-plot")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getByRole("region", { name: /as a table/ })).toHaveTextContent("Unknown");
  });

  it("hides a series from its chip, but never the last one, and shows a table", () => {
    render(<ReplyChart spec={GOOD} />);
    const planned = screen.getByRole("button", { name: "Planned" });
    const recorded = screen.getByRole("button", { name: "Recorded" });
    fireEvent.click(planned);
    expect(planned).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(recorded);
    expect(recorded).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    const table = screen.getByRole("region", { name: /as a table/ });
    // An unknown month reads Unknown, never $0.00; the hidden series has no column.
    expect(table).toHaveTextContent("Unknown");
    expect(table).toHaveTextContent("$65.50");
    expect(table).not.toHaveTextContent("$600.00");
  });
});

// A growth chart with controls, as show_chart builds it. Synthetic figures only.
const control = (key: string, label: string, value: string | null, max = "100") => ({
  key,
  label,
  value,
  min: "0",
  max,
  step: "1",
  slider_max: key === "target" ? null : max,
});
const grown = (balance: string[], monthly: string, ids: string[] = []) => ({
  ...GOOD,
  title: "Synthetic growth",
  points: balance.map((_, i) => `Year ${i + 1}`),
  series: [{ key: "balance", name: "Balance", color: "invest", values: balance }],
  controls: {
    basis: "real",
    numbers: [
      control("monthly_contribution", "Monthly contribution", monthly, "5000"),
      control("years", "Years", String(balance.length)),
      control("target", "Target", null, "100000"),
    ],
    investment_ids: ids,
  },
});
const FUND = "0b0e5c4e-1f6f-4c55-9f0e-6a1b2c3d4e5f";
const options = [
  { id: FUND, name: "Synthetic fund", balance: "2000.00" },
  { id: "1b0e5c4e-1f6f-4c55-9f0e-6a1b2c3d4e5f", name: "Synthetic unvalued", balance: null },
];

describe("reply chart controls", () => {
  it("rejects controls the server did not define", () => {
    const spec = grown(["100.00"], "100");
    for (const bad of [
      { ...spec.controls, numbers: [{ ...spec.controls.numbers[0], key: "payee" }] },
      { ...spec.controls, numbers: [{ ...spec.controls.numbers[0], onchange: "alert(1)" }] },
      { ...spec.controls, investment_ids: ["javascript:alert(1)"] },
    ])
      expect(parseChartSpec({ ...spec, controls: bad })).toBeNull();
  });

  it("offers no controls without a way to rebuild", () => {
    render(<ReplyChart spec={grown(["100.00"], "100")} />);
    expect(screen.queryByRole("button", { name: "Try other assumptions" })).toBeNull();
  });

  it("rebuilds from a typed value, says what the server kept, and resets", async () => {
    const calls: Record<string, unknown>[] = [];
    const rebuild = vi.fn(async (body: Record<string, unknown>) => {
      calls.push(body);
      // The server keeps 9000 within 5000 and says so.
      const typed = body.monthly_contribution === "9000";
      return {
        chart: grown(
          typed ? ["5000.00", "10000.00"] : ["100.00", "200.00"],
          typed ? "5000" : "100",
        ),
        adjusted: typed ? ["monthly_contribution"] : [],
        investments: options,
      };
    });
    render(<ReplyChart spec={grown(["100.00", "200.00"], "100")} rebuild={rebuild as never} />);
    fireEvent.click(screen.getByRole("button", { name: "Try other assumptions" }));
    // Opening loads the options only; Vicino's chart stays, and only valued investments show.
    await screen.findByRole("button", { name: /Synthetic fund/ });
    expect(screen.queryByRole("button", { name: /Synthetic unvalued/ })).toBeNull();

    const field = screen.getByLabelText("Monthly contribution");
    fireEvent.change(field, { target: { value: "abc" } });
    fireEvent.blur(field);
    expect(screen.getByText("Enter a number.")).toBeInTheDocument();
    expect(field).toHaveValue("100");

    fireEvent.change(field, { target: { value: "$9,000" } });
    fireEvent.keyDown(field, { key: "Enter" });
    await waitFor(() => expect(field).toHaveValue("5000"));
    expect(calls[calls.length - 1]).toMatchObject({ monthly_contribution: "9000", basis: "real" });
    expect(screen.getByText("Kept within 0 to 5000")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getByRole("region", { name: /as a table/ })).toHaveTextContent("$10,000.00");

    fireEvent.click(screen.getByRole("button", { name: "Reset to Vicino's" }));
    expect(screen.getByRole("region", { name: /as a table/ })).toHaveTextContent("$200.00");
    expect(field).toHaveValue("100");
  });

  it("starts from chosen investments and shows a bad rebuilt chart as a notice", async () => {
    const rebuild = vi.fn(async (body: Record<string, unknown>) => ({
      chart: (body.investment_ids as string[]).length
        ? { ...grown(["1.00"], "1"), onload: "x" }
        : grown(["1.00"], "1"),
      adjusted: [],
      investments: options,
    }));
    render(<ReplyChart spec={grown(["100.00"], "100")} rebuild={rebuild as never} />);
    fireEvent.click(screen.getByRole("button", { name: "Try other assumptions" }));
    fireEvent.click(await screen.findByRole("button", { name: /Synthetic fund/ }));
    await screen.findByRole("alert");
    expect(screen.getByRole("alert")).toHaveTextContent("This chart could not be updated.");
    expect(rebuild).toHaveBeenLastCalledWith(
      expect.objectContaining({ investment_ids: [FUND] }),
      expect.any(AbortSignal),
    );
  });
});
