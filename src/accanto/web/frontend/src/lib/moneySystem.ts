/**
 * The Money system: the owner's written account of how their money works and why, kept as
 * numbered, immutable versions per Entity. Not a financial record and not agent instructions.
 */
import { type LoadState, type UUID, loadResource } from "./api";
import type { WriteSpec } from "./monthly";

export interface LinkedRoutine {
  uuid: UUID;
  name: string;
  active: boolean;
}
export interface VersionSummary {
  number: number;
  note: string;
  saved_at: string;
  /** The saving User's email, when known. */
  saved_by: string | null;
  /** Where it was saved; "agent" is Vicino, "mcp" an MCP client. */
  interface: "browser" | "direct_api" | "mcp" | "agent" | "schedule";
}
export interface Version extends VersionSummary {
  body: string;
  routines: LinkedRoutine[];
}
export interface MoneySystem {
  latest: Version | null;
  /** Newest first, at most 100. */
  versions: VersionSummary[];
  count: number;
}
export interface VersionInput {
  body: string;
  note: string;
  routine_ids: UUID[];
  /** The latest version this edit started from; 0 for the first. */
  expected_number: number;
}

const root = (entityId: UUID) => `/api/entities/${encodeURIComponent(entityId)}/money-system`;
export const moneySystem = {
  read: (entityId: UUID): Promise<LoadState<MoneySystem>> =>
    loadResource(root(entityId), (s: MoneySystem) => s.latest === null),
  version: (entityId: UUID, number: number): Promise<LoadState<Version>> =>
    loadResource(`${root(entityId)}/versions/${number}`, () => false),
  save: (entityId: UUID, body: VersionInput): WriteSpec<Version> => ({
    method: "POST",
    path: `${root(entityId)}/versions`,
    body,
  }),
};

export type DiffLine = { kind: "same" | "add" | "del"; text: string };
/** A line diff (longest common subsequence), old to new. */
export function diffLines(before: string, after: string): DiffLine[] {
  const a = before.split("\n");
  const b = after.split("\n");
  const n = a.length;
  const m = b.length;
  const lcs: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--)
      lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) {
      out.push({ kind: "same", text: a[i] });
      i++;
      j++;
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) out.push({ kind: "del", text: a[i++] });
    else out.push({ kind: "add", text: b[j++] });
  }
  while (i < n) out.push({ kind: "del", text: a[i++] });
  while (j < m) out.push({ kind: "add", text: b[j++] });
  return out;
}
