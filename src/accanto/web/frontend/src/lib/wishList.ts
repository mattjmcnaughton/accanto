/**
 * Wish list (TDD 31): ranked wants, not money. Open items share one Overall rank; a group's
 * order is that rank filtered to its items. Promotion turns an item into a finite saving goal.
 */
import { type LoadState, type UUID, loadResource } from "./api";
import type { WriteSpec } from "./monthly";

export interface WishListGroup {
  uuid: UUID;
  name: string;
  revision: number;
}
export interface PromotedGoal {
  uuid: UUID;
  name: string;
  saving_account_id: UUID;
  saving_account_name: string;
  target: string | null;
  target_date: string | null;
  remaining_saved: string;
  active: boolean;
  completed: boolean;
}
export interface WishListItem {
  uuid: UUID;
  name: string;
  /** An estimate, never money set aside. */
  cost: string;
  wish_list_group_id: UUID | null;
  note: string | null;
  /** Null once promoted. */
  overall_rank: number | null;
  /** Among its group's open items; Ungrouped items rank among themselves. */
  group_rank: number | null;
  saving_goal: PromotedGoal | null;
  promoted_at: string | null;
  /** Set once bought; a purchased item leaves the rank and the promoted list. */
  purchased_on: string | null;
  /** Free-form notes, oldest first; only purchased items have them. */
  reflections: WishListReflection[];
  revision: number;
}
export interface WishListReflection {
  uuid: UUID;
  body: string;
  created_at: string;
  revision: number;
}
export interface WishList {
  groups: WishListGroup[];
  /** Open items, most wanted first. */
  items: WishListItem[];
  /** Promoted and not yet bought, newest promotion first. */
  promoted: WishListItem[];
  /** Newest purchase first. */
  purchased: WishListItem[];
  /** Open items' costs, counted nowhere else. */
  total: string;
}
export interface ItemBody {
  name: string;
  cost: string;
  wish_list_group_id: UUID | null;
  note: string | null;
}
export interface PromotionBody {
  saving_account_id: UUID;
  name: string;
  target: string;
  target_date: string | null;
}

const root = (entityId: UUID) => `/api/entities/${encodeURIComponent(entityId)}/wish-list`;
const item = (entityId: UUID, id: UUID) => `${root(entityId)}/items/${encodeURIComponent(id)}`;
const reflection = (entityId: UUID, id: UUID) =>
  `${root(entityId)}/reflections/${encodeURIComponent(id)}`;
const group = (entityId: UUID, id: UUID) => `${root(entityId)}/groups/${encodeURIComponent(id)}`;

export const wishList = {
  read: (entityId: UUID): Promise<LoadState<WishList>> => loadResource(root(entityId), () => false),
  createGroup: (entityId: UUID, name: string): WriteSpec<WishListGroup> => ({
    method: "POST",
    path: `${root(entityId)}/groups`,
    body: { name },
  }),
  renameGroup: (entityId: UUID, g: WishListGroup, name: string): WriteSpec<WishListGroup> => ({
    method: "PUT",
    path: group(entityId, g.uuid),
    body: { name, expected_revision: g.revision },
  }),
  deleteGroup: (entityId: UUID, g: WishListGroup): WriteSpec<unknown> => ({
    method: "DELETE",
    path: group(entityId, g.uuid),
    body: { expected_revision: g.revision },
  }),
  createItem: (entityId: UUID, body: ItemBody): WriteSpec<WishListItem> => ({
    method: "POST",
    path: `${root(entityId)}/items`,
    body,
  }),
  editItem: (entityId: UUID, i: WishListItem, body: ItemBody): WriteSpec<WishListItem> => ({
    method: "PUT",
    path: item(entityId, i.uuid),
    body: { ...body, expected_revision: i.revision },
  }),
  removeItem: (entityId: UUID, i: WishListItem): WriteSpec<unknown> => ({
    method: "DELETE",
    path: item(entityId, i.uuid),
    body: { expected_revision: i.revision },
  }),
  /** Exactly one of overall_rank and group_rank. */
  rank: (
    entityId: UUID,
    i: WishListItem,
    to: { overall_rank: number } | { group_rank: number },
  ): WriteSpec<WishListItem> => ({
    method: "POST",
    path: `${item(entityId, i.uuid)}/rank`,
    body: { ...to, expected_revision: i.revision },
  }),
  promote: (entityId: UUID, i: WishListItem, body: PromotionBody): WriteSpec<WishListItem> => ({
    method: "POST",
    path: `${item(entityId, i.uuid)}/promotion`,
    body: { ...body, expected_revision: i.revision },
  }),
  /** A date marks it bought or moves the date; null undoes the mark. */
  purchase: (
    entityId: UUID,
    i: WishListItem,
    purchasedOn: string | null,
  ): WriteSpec<WishListItem> => ({
    method: "POST",
    path: `${item(entityId, i.uuid)}/purchase`,
    body: { purchased_on: purchasedOn, expected_revision: i.revision },
  }),
  addReflection: (
    entityId: UUID,
    i: WishListItem,
    body: string,
  ): WriteSpec<WishListReflection> => ({
    method: "POST",
    path: `${item(entityId, i.uuid)}/reflections`,
    body: { body },
  }),
  editReflection: (
    entityId: UUID,
    r: WishListReflection,
    body: string,
  ): WriteSpec<WishListReflection> => ({
    method: "PUT",
    path: reflection(entityId, r.uuid),
    body: { body, expected_revision: r.revision },
  }),
  deleteReflection: (entityId: UUID, r: WishListReflection): WriteSpec<unknown> => ({
    method: "DELETE",
    path: reflection(entityId, r.uuid),
    body: { expected_revision: r.revision },
  }),
};
