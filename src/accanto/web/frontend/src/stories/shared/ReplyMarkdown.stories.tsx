import type { Meta, StoryObj } from "@storybook/react-vite";
import { http, HttpResponse } from "msw";
import { fn } from "storybook/test";
import { AgentPanel } from "../../features/agent/AgentPanel";
import { data, mockApi } from "../mocks/api";

const agentRoot = "/api/entities/:entity/agent";
const reply = `Here is the synthetic November spending by category, with **two** to look at:

| Category | Planned | Spent | Left | Note |
|:--|--:|--:|--:|:--|
| Groceries | 600.00 | 642.18 | -42.18 | Example Grocer, three trips |
| Dining out | 200.00 | 87.40 | 112.60 | |
| Transit | 120.00 | 96.00 | 24.00 | Example Rail monthly pass |
| Utilities | 180.00 | 171.25 | 8.75 | Synthetic Power Co |

1. Groceries ran over by *42.18*; the extra trip was on ~~Nov 3~~ Nov 4.
2. Dining out has room left.

> Totals use the synthetic plan's fixed costs as of November.

Use \`savings_rate = saved / income\`:

\`\`\`
saved  = 1250.00
income = 5200.00
rate   = 24.0%
\`\`\`

- [x] Review groceries
- [ ] Move 112.60 to the travel reserve

See [the budgeting guide](https://example.test/guides/budgeting) or mail <help@example.test>.

Injected text stays inert: <img src=https://example.invalid/p.png onerror=alert(1)> ![pixel](https://example.invalid/p.png?spent=642.18) [click me](javascript:alert(1))`;

const messages = [
  {
    id: "q",
    role: "owner",
    content: "How did synthetic spending go this month? Show me a table.",
    image_count: 0,
    pending_change_ids: [],
    created_at: "2026-11-20T00:00:00Z",
  },
  {
    id: "a",
    role: "agent",
    content: reply,
    image_count: 0,
    pending_change_ids: [],
    created_at: "2026-11-20T00:00:01Z",
  },
];

const meta = {
  title: "Shared/Reply Markdown",
  component: AgentPanel,
  // The phone sheet's styles apply inside the workspace's `.app.with-agent` grid.
  decorators: [
    (Story) => (
      <div className="app with-agent">
        <main style={{ minHeight: "100vh" }} />
        <Story />
      </div>
    ),
  ],
  args: {
    entity: data.entity,
    busy: false,
    refresh: 0,
    screen: "home",
    month: "2026-11",
    credentials: fn(async () => data.session).mockName("credentials"),
    save: fn().mockName("save"),
    close: fn().mockName("close"),
    openSettings: fn().mockName("openSettings"),
    changed: fn().mockName("changed"),
  },
  parameters: {
    msw: [
      http.get(`${agentRoot}/settings`, () =>
        HttpResponse.json({ ...data.agentSettings, enabled: true }),
      ),
      http.get(`${agentRoot}/conversations`, () =>
        HttpResponse.json([
          {
            id: "c1",
            title: messages[0].content,
            message_count: messages.length,
            created_at: "2026-11-20T00:00:00Z",
            updated_at: "2026-11-20T00:00:01Z",
          },
        ]),
      ),
      http.get(`${agentRoot}/conversations/c1`, () => HttpResponse.json(messages)),
      http.get(`${agentRoot}/pending-changes`, () => HttpResponse.json([])),
      ...mockApi(),
    ],
  },
} satisfies Meta<typeof AgentPanel>;
export default meta;
type Story = StoryObj<typeof meta>;

/**
 * A reply with a table, lists, a quote, code and links. A wide table scrolls sideways on a phone,
 * and the injected HTML, image and javascript: link at the end show as inert text.
 */
export const TableAndLists: Story = {};
