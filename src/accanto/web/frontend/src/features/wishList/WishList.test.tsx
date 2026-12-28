import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { savingsAccounts } from "../../stories/mocks/fixtures";
import { wishListRead } from "../../stories/mocks/wishList";
import { WishList } from "./WishList";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const entity = { id: "e", name: "Synthetic Entity", today: "2026-11-10", time_zone: "UTC" };
const dive = wishListRead().items.find((i) => i.name === "Dive watch");

function renderList() {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    const body = url.endsWith("/wish-list") ? wishListRead() : savingsAccounts;
    return new Response(JSON.stringify(body));
  });
  const save = vi.fn();
  render(
    <WishList
      entity={entity}
      concealed={false}
      busy={false}
      refresh={0}
      guard={() => true}
      dirty={() => {}}
      save={save}
      openSavings={() => {}}
    />,
  );
  return save;
}

it("ranks overall from the Overall view and within the group from By group", async () => {
  const save = renderList();
  fireEvent.click(await screen.findByRole("button", { name: "Move Dive watch up" }));
  expect(save.mock.calls[0][0]).toMatchObject({
    method: "POST",
    path: `/api/entities/e/wish-list/items/${dive?.uuid}/rank`,
    body: { overall_rank: 3, expected_revision: 1 },
  });
  fireEvent.click(screen.getByRole("button", { name: "By group" }));
  const watches = screen.getByRole("region", { name: "Watches" });
  // Dive watch is second among the watches (#4 overall); up makes it first in the group.
  expect(within(watches).getByText("#4 overall")).toBeTruthy();
  fireEvent.click(within(watches).getByRole("button", { name: "Move Dive watch up" }));
  expect(save.mock.calls[1][0].body).toEqual({ group_rank: 1, expected_revision: 1 });
});

it("promotes an item with its cost as the Saving target in a chosen account", async () => {
  const save = renderList();
  fireEvent.click(await screen.findByRole("button", { name: "Promote Dive watch" }));
  const dialog = await screen.findByRole("dialog", { name: "Promote Dive watch" });
  expect((within(dialog).getByLabelText(/Saving target/) as HTMLInputElement).value).toBe("800.00");
  fireEvent.change(within(dialog).getByLabelText(/Target date/), {
    target: { value: "2027-06-30" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "Promote to saving goal" }));
  expect(save.mock.calls[0][0]).toMatchObject({
    path: `/api/entities/e/wish-list/items/${dive?.uuid}/promotion`,
    body: {
      saving_account_id: savingsAccounts[0].uuid,
      name: "Dive watch",
      target: "800.00",
      target_date: "2027-06-30",
      expected_revision: 1,
    },
  });
});
