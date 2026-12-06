import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Connect } from "./Connect";

const session = { user: { id: "u1" }, entities: [], csrf_token: "synthetic-csrf" };
const details = {
  client_name: "Synthetic AI",
  redirect_host: "client.example.test",
  loopback: false,
  account_email: "jordan@example.test",
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

function serve(answer: (init?: RequestInit) => Response) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (path, init) => {
    if (String(path) === "/api/auth/session") return Response.json(session);
    if (init?.method === "POST") return answer(init);
    return Response.json(details);
  });
}

it("names the app, the account and where it returns, then sends only the answer", async () => {
  const fetch = serve(() =>
    Response.json({ redirect_to: "https://client.example.test/cb?code=c&state=s" }),
  );
  const leave = vi.fn();
  window.history.replaceState(null, "", "/connect");
  render(<Connect leave={leave} />);
  expect(
    await screen.findByRole("heading", { name: "Allow Synthetic AI to use Accanto?" }),
  ).toBeDefined();
  expect(screen.getByText("jordan@example.test")).toBeDefined();
  expect(screen.getByText("client.example.test")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Allow" }));
  expect(await screen.findByText("Connected")).toBeDefined();
  expect(leave).toHaveBeenCalledWith("https://client.example.test/cb?code=c&state=s");
  const [, init] = fetch.mock.calls.find(([, i]) => i?.method === "POST") ?? [];
  expect(JSON.parse(String(init?.body))).toEqual({ approve: true });
  expect(new Headers(init?.headers).get("X-CSRF-Token")).toBe("synthetic-csrf");
});

it("asks a signed-out person to sign in and come back here", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue(
    Response.json({ detail: { code: "invalid_credential", message: "No" } }, { status: 401 }),
  );
  render(<Connect leave={vi.fn()} />);
  const link = await screen.findByRole("link", { name: "Sign in" });
  expect(link.getAttribute("href")).toMatch(/^\/api\/auth\/login\?next=connect/);
});

it("explains an expired request and never redirects", async () => {
  const leave = vi.fn();
  serve(() =>
    Response.json(
      { detail: { code: "authorization_not_found", message: "Gone" } },
      { status: 404 },
    ),
  );
  render(<Connect leave={leave} />);
  fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
  expect(await screen.findByText("This request has expired")).toBeDefined();
  expect(leave).not.toHaveBeenCalled();
});

it("shows a link the server refused without asking anything", () => {
  const fetch = vi.spyOn(globalThis, "fetch");
  window.history.replaceState(null, "", "/connect?error=invalid_redirect_uri");
  render(<Connect leave={vi.fn()} />);
  expect(screen.getByText("This connection link isn't valid")).toBeDefined();
  expect(screen.queryByRole("button", { name: "Allow" })).toBeNull();
  expect(fetch).not.toHaveBeenCalled();
});
