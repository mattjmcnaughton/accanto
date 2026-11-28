import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { NewGoal } from "./CreateForms";
import { type CreateRequest, createSpec, createdId } from "./create";

afterEach(cleanup);

it("opens a savings account with the goal in it when the Entity has none", () => {
  const onCreate = vi.fn<(request: CreateRequest) => void>();
  render(<NewGoal name="Trip" accounts={[]} busy={false} onCreate={onCreate} onCancel={vi.fn()} />);
  const create = screen.getByRole("button", { name: "Create goal" });
  expect(create).toHaveProperty("disabled", true);
  fireEvent.change(screen.getByLabelText("New savings account"), {
    target: { value: "Example savings" },
  });
  fireEvent.click(create);

  const request = onCreate.mock.calls[0][0];
  const spec = createSpec("entity", request);
  expect(spec).toMatchObject({
    method: "POST",
    path: "/api/entities/entity/savings-accounts",
    body: {
      name: "Example savings",
      opening_amount: "0.00",
      goals: [{ name: "Trip", kind: "ongoing", target: null, opening_amount: "0.00" }],
    },
  });
  const opened = {
    goals: [
      { uuid: "unallocated", name: "Unallocated" },
      { uuid: "trip", name: "Trip" },
    ],
  };
  expect(createdId(request, opened)).toBe("trip");
});
