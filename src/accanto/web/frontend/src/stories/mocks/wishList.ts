/**
 * A synthetic Wish list: Watches and Kitchen groups, seven open items, one item promoted to a
 * goal in the fixture "Fixture reserve" account and two purchased items, one with reflections.
 * Every name and amount is invented.
 */
import type { WishList, WishListItem } from "../../lib/wishList";

const WATCHES = "5d1f6c1e-1b8a-4c3e-9a51-0d7f3c2b9e01";
const KITCHEN = "5d1f6c1e-1b8a-4c3e-9a51-0d7f3c2b9e02";
const open: [string, string, string | null, string | null][] = [
  ["Field watch", "450.00", WATCHES, "38 mm, green dial"],
  ["Road bike", "1200.00", null, null],
  ["Espresso machine", "650.00", KITCHEN, null],
  ["Dive watch", "800.00", WATCHES, null],
  ["Chef's knife", "180.00", KITCHEN, null],
  ["Chronograph", "2400.00", WATCHES, "Someday"],
  ["Noise-cancelling headphones", "350.00", null, null],
];

export function wishListRead(): WishList {
  const seen = new Map<string | null, number>();
  const items: WishListItem[] = open.map(([name, cost, group, note], n) => {
    seen.set(group, (seen.get(group) ?? 0) + 1);
    return {
      uuid: `7a2e4b10-3c5d-4e6f-8a9b-${String(n + 1).padStart(12, "0")}`,
      name,
      cost,
      wish_list_group_id: group,
      note,
      overall_rank: n + 1,
      group_rank: seen.get(group) ?? 1,
      saving_goal: null,
      promoted_at: null,
      purchased_on: null,
      reflections: [],
      revision: 1,
    };
  });
  return {
    groups: [
      { uuid: KITCHEN, name: "Kitchen", revision: 1 },
      { uuid: WATCHES, name: "Watches", revision: 1 },
    ],
    items,
    promoted: [
      {
        uuid: "7a2e4b10-3c5d-4e6f-8a9b-000000000099",
        name: "Rain jacket",
        cost: "220.00",
        wish_list_group_id: null,
        note: null,
        overall_rank: null,
        group_rank: null,
        saving_goal: {
          uuid: "86a0ed21-6634-4dd1-b687-a9f654c80499",
          name: "Rain jacket",
          saving_account_id: "6fe2035b-917c-4d2b-9d45-358ca8e6c68d",
          saving_account_name: "Fixture reserve",
          target: "220.00",
          target_date: "2027-03-31",
          remaining_saved: "140.00",
          active: true,
          completed: false,
        },
        promoted_at: "2026-11-02T15:00:00+00:00",
        purchased_on: null,
        reflections: [],
        revision: 2,
      },
    ],
    purchased: [
      {
        uuid: "7a2e4b10-3c5d-4e6f-8a9b-000000000098",
        name: "Cast iron pan",
        cost: "95.00",
        wish_list_group_id: KITCHEN,
        note: null,
        overall_rank: null,
        group_rank: null,
        saving_goal: null,
        promoted_at: null,
        purchased_on: "2026-11-06",
        reflections: [],
        revision: 2,
      },
      {
        uuid: "7a2e4b10-3c5d-4e6f-8a9b-000000000097",
        name: "Pilot watch",
        cost: "520.00",
        wish_list_group_id: WATCHES,
        note: null,
        overall_rank: null,
        group_rank: null,
        saving_goal: null,
        promoted_at: null,
        purchased_on: "2026-08-14",
        reflections: [
          {
            uuid: "c3d9a7e2-58b1-4f0a-9e6d-000000000001",
            body: "Wear it most days. The strap was worth upgrading.",
            created_at: "2026-09-20T18:00:00+00:00",
            revision: 1,
          },
          {
            uuid: "c3d9a7e2-58b1-4f0a-9e6d-000000000002",
            body: "Still glad I waited for this one instead of the cheaper model.",
            created_at: "2026-11-15T18:00:00+00:00",
            revision: 1,
          },
        ],
        revision: 4,
      },
    ],
    total: "6030.00",
  };
}
