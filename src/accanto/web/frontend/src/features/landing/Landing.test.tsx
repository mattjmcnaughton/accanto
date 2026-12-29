import { existsSync } from "node:fs";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Landing } from "./Landing";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function ask(email: string) {
  const form = screen.getAllByRole("button", { name: "Request access" })[0].closest("form");
  if (!form) throw new Error("no form");
  fireEvent.change(within(form).getByLabelText("Email"), { target: { value: email } });
  fireEvent.submit(form);
  return form;
}

it("sends the email and the empty hidden field, then confirms without the form", async () => {
  const fetch = vi
    .spyOn(globalThis, "fetch")
    .mockResolvedValue(Response.json({ requested: true }, { status: 202 }));
  render(<Landing signInHref="/api/auth/login" />);
  expect(
    screen.getByRole("heading", { level: 1, name: "Budgeting, done for you. Decided by you." }),
  ).toBeDefined();
  ask("jordan@example.test");
  expect(await screen.findByText("You're on the list.")).toBeDefined();
  const [path, init] = fetch.mock.calls[0];
  expect(path).toBe("/api/access-requests");
  expect(init?.method).toBe("POST");
  expect(JSON.parse(String(init?.body))).toEqual({ email: "jordan@example.test", website: "" });
  // The closing form is separate and still there.
  expect(screen.getAllByRole("button", { name: "Request access" })).toHaveLength(1);
});

it("keeps the form and says why when the request is refused", async () => {
  vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(Response.json({ detail: [{ msg: "bad" }] }, { status: 422 }))
    .mockResolvedValueOnce(
      Response.json(
        { detail: { code: "too_many_requests", message: "Too many requests right now." } },
        { status: 429 },
      ),
    );
  render(<Landing signInHref="/api/auth/login" />);
  const form = ask("jordan@example.test");
  expect((await within(form).findByRole("alert")).textContent).toBe("Enter a valid email.");
  fireEvent.submit(form);
  expect((await within(form).findByText("Too many requests right now.")).tagName).toBe("P");
  expect(screen.queryByText("You're on the list.")).toBeNull();
});

it("tells a refused person their email is not listed and offers another sign-in", () => {
  render(<Landing signInHref="/api/auth/login?tz=UTC" refused />);
  expect(
    screen.getByRole("heading", { level: 1, name: "That email isn't on the list yet." }),
  ).toBeDefined();
  expect(screen.getByRole("link", { name: "Use another email" }).getAttribute("href")).toBe(
    "/api/auth/login?tz=UTC",
  );
});

it("tours each screen in the visitor's theme, from images that ship in public/", () => {
  render(<Landing signInHref="/api/auth/login" />);
  const tour = screen.getByRole("region", { name: "See it in action" });
  for (const name of ["Inbox", "Review", "Home"]) {
    fireEvent.click(within(tour).getByRole("button", { name }));
    expect(within(tour).getByRole("button", { name }).getAttribute("aria-pressed")).toBe("true");
    const img = within(tour).getByRole("img", {
      name: `Accanto's ${name} screen with example data`,
    });
    const dark = tour.querySelector("source")?.getAttribute("srcset");
    const key = name.toLowerCase();
    expect([img.getAttribute("src"), dark]).toEqual([
      `/screenshots/${key}-light.webp`,
      `/screenshots/${key}-dark.webp`,
    ]);
    for (const path of [img.getAttribute("src"), dark])
      expect(existsSync(`public${path}`)).toBe(true);
  }
});
