import type { Meta, StoryObj } from "@storybook/react-vite";
import { fn, userEvent, within } from "storybook/test";
import { Workspace } from "../../features/workspace/Workspace";
import { agentApi, longChat, shortChat } from "../mocks/agent";
import { data, mockApi } from "../mocks/api";

// The shell keeps its own screen and month here; the app keeps both, and the Entity, in the
// address. Switching Entities is recorded in the Actions panel.
const meta = {
  title: "Shell/Workspace",
  component: Workspace,
  args: {
    initial: data.session,
    entityId: data.entity.id,
    signedOut: fn(),
    switchEntity: fn().mockName("switchEntity"),
  },
} satisfies Meta<typeof Workspace>;
export default meta;
type Story = StoryObj<typeof meta>;

export const SignedIn: Story = {};
/**
 * Phones name the Entity in full across the top bar; tapping it lists the User's Entities,
 * marking the current one and those shared with them.
 */
export const PhoneEntitySwitch: Story = {
  args: {
    initial: {
      ...data.session,
      entities: [
        ...data.session.entities,
        {
          id: "7c1e2f3a-4b5d-4e6f-8a9b-0c1d2e3f4a5b",
          name: "Synthetic shared household budget",
          time_zone: "UTC",
          today: "2026-11-10",
          role: "member",
        },
      ],
    },
  },
  globals: { viewport: { value: "phone", isRotated: false } },
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name: /^Entity: / }));
  },
};
/** Add activity opens the entry dialog from any screen. */
export const AddActivity: Story = {
  play: async ({ canvasElement }) => {
    await userEvent.click(
      await within(canvasElement).findByRole("button", { name: "Add activity" }),
    );
  },
};

// The agent turned on, with a synthetic conversation that answers new messages slowly.
const assistant = (seed: typeof shortChat) => {
  const api = agentApi(seed);
  return {
    parameters: {
      msw: [
        ...api.handlers,
        ...mockApi("loaded", { agentSettings: { ...data.agentSettings, enabled: true } }),
      ],
    },
    reset: api.reset,
  };
};
const short = assistant(shortChat);
const long = assistant(longChat);
const agentOn = short.parameters;
const openAgent: Story["play"] = async ({ canvasElement }) => {
  await userEvent.click(await within(canvasElement).findByRole("button", { name: "Vicino" }));
};
/** The layout is remembered on the device; seeding it is the state the owner returns to. */
const LAYOUT = ["accanto.agent-width", "accanto.agent-full"];
const remembered = (values: Record<string, string>) => () => {
  for (const key of LAYOUT) localStorage.removeItem(key);
  for (const [key, value] of Object.entries(values)) localStorage.setItem(key, value);
  return () => {
    for (const key of LAYOUT) localStorage.removeItem(key);
  };
};

/** The docked panel; drag its left edge, or focus it and use the arrow keys, to resize. */
export const AgentOpen: Story = {
  parameters: agentOn,
  beforeEach: () => {
    short.reset();
    return remembered({})();
  },
  play: openAgent,
};
export const AgentWidened: Story = {
  parameters: agentOn,
  beforeEach: remembered({ "accanto.agent-width": "640" }),
  play: openAgent,
};
/** From 720px wide (a window of 1500px or more), History is a sidebar beside the chat. */
export const AgentWideSidebar: Story = {
  parameters: agentOn,
  beforeEach: () => {
    short.reset();
    return remembered({ "accanto.agent-width": "760" })();
  },
  play: openAgent,
};
/** The full-screen button fills the screen with the conversation and returns to the panel. */
export const AgentFullScreen: Story = {
  parameters: agentOn,
  beforeEach: remembered({ "accanto.agent-full": "true" }),
  play: openAgent,
};

/**
 * A long conversation: send a message, then scroll up while the reply streams. The log stops
 * following while you read, Esc or Stop keeps what arrived, and the question stays in view.
 */
export const AgentLongConversation: Story = {
  parameters: long.parameters,
  beforeEach: () => {
    long.reset();
    return remembered({})();
  },
  play: openAgent,
};

/** Ctrl K opens the Ask bar: suggested phrases, / commands, screens, and free text to ask. */
export const AskBar: Story = {
  parameters: agentOn,
  beforeEach: () => short.reset(),
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("button", { name: "Ask or jump" });
    await userEvent.keyboard("{Control>}k{/Control}");
  },
};
/** /left shows Home's own figure, read from the Review: no model turn. */
export const AskBarCard: Story = {
  parameters: agentOn,
  beforeEach: () => short.reset(),
  play: async ({ canvasElement }) => {
    await within(canvasElement).findByRole("button", { name: "Ask or jump" });
    await userEvent.keyboard("{Control>}k{/Control}");
    await userEvent.keyboard("/left{Enter}");
  },
};

/** Report bug (TDD 21): the bubble in the corner for a User the operator listed. */
const reporter = { ...data.session, report_bug: true };
export const ReportBug: Story = {
  args: { initial: reporter },
  parameters: { msw: mockApi("loaded", { session: reporter }) },
};
/** The form, opened with the bubble (Ctrl + . opens it too). */
export const ReportBugOpen: Story = {
  ...ReportBug,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Report bug" }));
    await userEvent.type(
      await canvas.findByLabelText("What happened, or what should change?"),
      "Needs you card should link straight to the over-allocated line",
    );
    await userEvent.click(canvas.getByRole("button", { name: "Idea" }));
  },
};
