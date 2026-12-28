import type { Meta, StoryObj } from "@storybook/react-vite";
import { fn, userEvent, within } from "storybook/test";
import { WishList } from "../../features/wishList/WishList";
import { mockApi, screenArgs, stateStory } from "../mocks/api";

/**
 * The Wish list with Watches and Kitchen groups, seven open items, Rain jacket promoted to a
 * goal and two purchased items with free-form reflections. Ranking, adding, promoting, marking
 * bought and reflecting save through the `save` prop (see Actions).
 */
const meta = {
  title: "Screens/Wish list",
  component: WishList,
  args: { ...screenArgs(), openSavings: fn().mockName("openSavings") },
  parameters: { layout: "padded", msw: mockApi() },
} satisfies Meta<typeof WishList>;
export default meta;
type Story = StoryObj<typeof meta>;

const phone = { globals: { viewport: { value: "phone", isRotated: false } } };
const click = (name: string | RegExp) =>
  (async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("button", { name }));
  }) satisfies Story["play"];

export const Overall: Story = {};
export const ByGroup: Story = { play: click("By group") };
export const ByGroupPhone: Story = { ...phone, play: click("By group") };
export const AddItem: Story = { play: click("Add item") };
export const Promote: Story = { play: click("Promote Dive watch") };
export const MarkBought: Story = { play: click("Bought it Dive watch") };
export const AddReflection: Story = { play: click("Add reflection on Cast iron pan") };
export const EditPurchase: Story = { play: click("Edit purchase of Pilot watch") };
export const Empty: Story = stateStory("empty");
export const Loading: Story = stateStory("loading");
export const Failed: Story = stateStory("failed");
