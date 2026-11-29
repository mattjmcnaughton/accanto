import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Chart } from "./Chart";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

// jsdom has no layout, so lay the x axis out as ui.css does: 7px per character, labels centred
// on their row except the first (left-aligned) and last (right-aligned).
function layOut(axisWidth: number) {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(axisWidth);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    const at = (Number.parseFloat(this.style.left) / 100) * axisWidth;
    const w = (this.textContent ?? "").length * 7;
    const parent = this.parentElement;
    const left =
      parent?.firstElementChild === this
        ? at
        : parent?.lastElementChild === this
          ? at - w
          : at - w / 2;
    return { left, right: left + w, top: 0, bottom: 0, width: w, height: 0 } as DOMRect;
  });
}

// Synthetic 20-year projection, labelled every fourth year back from the last, as reply charts do.
const rows = Array.from({ length: 20 }, (_, i) => i);
function draw() {
  const { container } = render(
    <Chart
      rows={rows}
      series={[{ key: "a", name: "Balance", color: "red", pick: (i) => (i + 1) * 100_000 }]}
      title="Projected balance"
      label="Balance by year"
      when={(i) => `Year ${i + 1}`}
      tick={(i) => ((19 - i) % 4 === 0 ? `Year ${i + 1}` : null)}
    />,
  );
  const spans = [...container.querySelectorAll<HTMLElement>(".chart-x span")];
  const shown = spans.filter((s) => s.style.visibility !== "hidden");
  return { shown, text: shown.map((s) => s.textContent) };
}

describe("chart x axis", () => {
  it("thins labels so neighbours never overlap at a narrow width, keeping the last", () => {
    layOut(300);
    const { shown, text } = draw();
    expect(text).toEqual(["Year 4", "Year 12", "Year 20"]);
    const boxes = shown.map((s) => s.getBoundingClientRect());
    for (let k = 1; k < boxes.length; k++) expect(boxes[k - 1].right).toBeLessThan(boxes[k].left);
  });

  it("keeps every label when they fit", () => {
    layOut(1000);
    expect(draw().text).toEqual(["Year 4", "Year 8", "Year 12", "Year 16", "Year 20"]);
  });
});
