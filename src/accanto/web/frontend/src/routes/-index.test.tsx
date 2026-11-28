import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { ProductionHome } from "./__root";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

test("shows a clear, accessible entry state without opening browser-local financial data", () => {
  const read = vi.spyOn(Storage.prototype, "getItem");
  const write = vi.spyOn(Storage.prototype, "setItem");
  const remove = vi.spyOn(Storage.prototype, "removeItem");
  const clear = vi.spyOn(Storage.prototype, "clear");

  render(<ProductionHome />);

  expect(screen.getByRole("banner")).toBeDefined();
  expect(screen.getByRole("main")).toBeDefined();
  expect(screen.getByRole("status")).toBeDefined();
  expect(screen.getByRole("heading", { level: 1, name: "Sign in to Accanto" })).toBeDefined();
  expect(screen.getByText(/checking sign-in/i)).toBeDefined();
  expect(read).not.toHaveBeenCalled();
  expect(write).not.toHaveBeenCalled();
  expect(remove).not.toHaveBeenCalled();
  expect(clear).not.toHaveBeenCalled();
});

test("a signed-out visitor gets the landing page with Sign in and Request access", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(
    Response.json({ detail: { code: "invalid_credential", message: "Sign in." } }, { status: 401 }),
  );
  render(<ProductionHome />);
  expect(
    await screen.findByRole("heading", {
      level: 1,
      name: "Budgeting, done for you. Decided by you.",
    }),
  ).toBeDefined();
  for (const link of screen.getAllByRole("link", { name: "Sign in" }))
    expect(link.getAttribute("href")).toMatch(/^\/api\/auth\/login/);
  expect(screen.getAllByRole("button", { name: "Request access" })).toHaveLength(2);
});
