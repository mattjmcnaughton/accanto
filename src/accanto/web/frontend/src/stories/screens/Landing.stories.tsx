import type { Meta, StoryObj } from "@storybook/react-vite";
import { http, HttpResponse } from "msw";
import { expect, userEvent, within } from "storybook/test";
import { Landing } from "../../features/landing/Landing";

const accepted = [
  http.post("/api/access-requests", () => HttpResponse.json({ requested: true }, { status: 202 })),
];

const meta = {
  title: "Screens/Landing",
  component: Landing,
  args: { signInHref: "/api/auth/login" },
  parameters: { msw: accepted },
} satisfies Meta<typeof Landing>;
export default meta;
type Story = StoryObj<typeof meta>;
const phone = { viewport: { value: "phone", isRotated: false } };

export const Desktop: Story = {};
export const Phone: Story = { globals: phone };
/** After Auth0, for a verified email that isn't on the list. */
export const NotInBeta: Story = { args: { refused: true }, globals: phone };
export const RequestSent: Story = {
  globals: phone,
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.type(page.getAllByLabelText("Email")[0], "jordan@example.test");
    await userEvent.click(page.getAllByRole("button", { name: "Request access" })[0]);
    await expect(await page.findByText("You're on the list.")).toBeVisible();
  },
};
export const TooManyRequests: Story = {
  parameters: {
    msw: [
      http.post("/api/access-requests", () =>
        HttpResponse.json(
          {
            detail: {
              code: "too_many_requests",
              message: "Too many requests right now. Try again later.",
            },
          },
          { status: 429 },
        ),
      ),
    ],
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.type(page.getAllByLabelText("Email")[0], "jordan@example.test");
    await userEvent.click(page.getAllByRole("button", { name: "Request access" })[0]);
    await expect(await page.findByRole("alert")).toBeVisible();
  },
};
