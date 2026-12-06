/** Which first steps an Entity has taken, for Home's setup checklist. */
import { type LoadState, type UUID, loadResource } from "./api";

export interface Setup {
  transactions_connected: boolean;
  balances_added: boolean;
  plan_created: boolean;
  inbox_waiting: number;
  /** Some import was ever recorded or skipped: the inbox step is learned. */
  inbox_sorted: boolean;
  assistant_enabled: boolean;
}

export const setup = {
  read: (entityId: UUID): Promise<LoadState<Setup>> =>
    loadResource(`/api/entities/${entityId}/setup`, () => false),
};

/** Hiding the checklist is remembered per Entity in this browser; it holds no financial data. */
const hiddenKey = (entityId: UUID) => `accanto.setup-hidden.${entityId}`;
export function setupHidden(entityId: UUID): boolean {
  try {
    return window.localStorage.getItem(hiddenKey(entityId)) === "1";
  } catch {
    return false;
  }
}
export function hideSetup(entityId: UUID) {
  try {
    window.localStorage.setItem(hiddenKey(entityId), "1");
  } catch {
    // Storage can be unavailable; the checklist then stays until setup is done.
  }
}
