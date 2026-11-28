import type { Meta, StoryObj } from "@storybook/react-vite";
import { MoneySystem } from "../../features/system/MoneySystem";
import { mockApi, screenArgs, stateStory } from "../mocks/api";
import { moneySystemApi } from "../mocks/moneySystem";

/** The Money system over four synthetic versions; saving adds a version until the story reloads. */
const api = moneySystemApi();
const meta = {
  title: "Screens/Money system",
  component: MoneySystem,
  args: {
    ...screenArgs(),
    // Sends the write to the mocked API, as the workspace does, then confirms it.
    save: async (spec, confirmed) => {
      const response = await fetch(spec.path, {
        method: spec.method,
        headers: { "content-type": "application/json" },
        body: JSON.stringify(spec.body),
      });
      confirmed(await response.json());
    },
  },
  parameters: { layout: "padded", msw: [...api.handlers, ...mockApi()] },
  beforeEach: () => api.reset(),
} satisfies Meta<typeof MoneySystem>;
export default meta;
type Story = StoryObj<typeof meta>;

const phone = { globals: { viewport: { value: "phone", isRotated: false } } };

/** The current version and its linked routines. */
export const Current: Story = {};
export const CurrentPhone: Story = { ...phone };
/** Every version, newest first. */
export const History: Story = { args: { view: { kind: "history" } } };
export const HistoryPhone: Story = { ...phone, args: { view: { kind: "history" } } };
/** What changed from version 3 to version 4. */
export const Compare: Story = { args: { view: { kind: "compare", from: 3, to: 4 } } };
export const ComparePhone: Story = {
  ...phone,
  args: { view: { kind: "compare", from: 3, to: 4 } },
};
/** An older version, read only. */
export const PastVersion: Story = { args: { view: { kind: "version", number: 2 } } };
/** Editing saves the next version. */
export const Edit: Story = { args: { view: { kind: "edit" } } };
export const EditPhone: Story = { ...phone, args: { view: { kind: "edit" } } };
export const Empty: Story = {
  parameters: { msw: [...moneySystemApi({ empty: true }).handlers, ...mockApi()] },
};
export const Loading: Story = stateStory("loading");
