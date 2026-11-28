import type { Meta, StoryObj } from "@storybook/react-vite";
import { fn } from "storybook/test";
import { Settings } from "../../features/settings/Settings";
import { data, mockApi, screenArgs, stateStory } from "../mocks/api";

const meta = {
  title: "Screens/Settings",
  component: Settings,
  args: {
    ...screenArgs(),
    credentials: fn(async () => data.session).mockName("credentials"),
    userId: data.session.user.id,
    saved: fn().mockName("saved"),
  },
} satisfies Meta<typeof Settings>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Loaded: Story = {};
/** Settings always exist; empty means no API keys. */
export const Empty: Story = stateStory("empty");
export const Loading: Story = stateStory("loading");
export const Failed: Story = stateStory("failed");
/** A User the operator listed for Report bug sees their reports below API keys. */
export const WithBugReports: Story = { args: { reportBug: true } };
/** Settings › Agent with Vicino on and two skills, one turned off. */
export const AgentSection: Story = {
  args: { at: "agent-settings-heading" },
  parameters: {
    msw: mockApi("loaded", {
      agentSettings: {
        ...data.agentSettings,
        enabled: true,
        revision: 3,
        instructions: "- Sample Warehouse Club is groceries unless over $300.",
      },
    }),
  },
};
