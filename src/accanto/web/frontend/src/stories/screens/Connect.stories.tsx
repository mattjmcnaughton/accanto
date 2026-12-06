import type { Meta, StoryObj } from "@storybook/react-vite";
import { fn } from "storybook/test";
import { ConnectView } from "../../features/connect/Connect";

const details = {
  client_name: "Claude",
  redirect_host: "claude.ai",
  loopback: false,
  account_email: "jordan@example.test",
};

const meta = {
  title: "Screens/Connect",
  component: ConnectView,
  args: {
    state: { kind: "ready", details, csrf: "synthetic" },
    signInHref: "/api/auth/login?next=connect",
    answer: fn(),
    retry: fn(),
  },
} satisfies Meta<typeof ConnectView>;
export default meta;
type Story = StoryObj<typeof meta>;
const phone = { viewport: { value: "phone", isRotated: false } };

/** The consent request for a hosted client. */
export const Desktop: Story = {};
export const Phone: Story = { globals: phone };
/** A CLI client on this computer: its redirect is a loopback address. */
export const ThisDevice: Story = {
  args: {
    state: {
      kind: "ready",
      details: {
        ...details,
        client_name: "Claude Code",
        redirect_host: "127.0.0.1:43123",
        loopback: true,
      },
      csrf: "synthetic",
    },
  },
};
export const SignedOut: Story = { args: { state: { kind: "signedout" } } };
export const Expired: Story = {
  args: {
    state: {
      kind: "problem",
      title: "This request has expired",
      message:
        "Connection requests last ten minutes and work once. Start connecting again from the app.",
    },
  },
};
export const Returning: Story = { args: { state: { kind: "leaving", details, approve: true } } };
