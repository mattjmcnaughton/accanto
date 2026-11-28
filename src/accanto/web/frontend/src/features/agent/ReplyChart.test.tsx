import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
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
