import { afterEach, expect, it, vi } from "vitest";
import { queueSave, routines } from "./routines";

afterEach(() => vi.restoreAllMocks());

it("reads routines only after every tick still saving has settled, saved or not", async () => {
  const fetched = vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async () => new Response(JSON.stringify([{ uuid: "r1" }])));
  let finish = () => {};
  let fail = () => {};
  const first = queueSave(
    () =>
      new Promise<void>((resolve) => {
        finish = resolve;
      }),
  );
  const second = queueSave(
    () =>
      new Promise<void>((_, reject) => {
        fail = () => reject(new Error("offline"));
      }),
  );
  const read = routines.list("e");
  await new Promise((r) => setTimeout(r, 10));
  // Home opened mid-save must not read the routine as it was before the tick.
  expect(fetched).not.toHaveBeenCalled();
  finish();
  await first;
  await new Promise((r) => setTimeout(r, 10));
  expect(fetched).not.toHaveBeenCalled();
  fail();
  await expect(second).rejects.toThrow("offline");
  expect((await read).kind).toBe("ready");
  expect(fetched).toHaveBeenCalledTimes(1);
});
