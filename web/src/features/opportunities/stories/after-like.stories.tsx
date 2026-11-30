import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter } from "react-router";

import { AfterLike } from "../components/deck/after-like";

const meta = {
  title: "Pages/Discover/After a Like",
  component: AfterLike,
  tags: ["autodocs"],
  parameters: {
    docs: {
      description: {
        component:
          "Right under Pass and Like on Discover: what a Like does in the mode in force, in words, before the click, with Change the mode. Full auto is said in the accent: there a Like applies. No confirmation step follows a Like.",
      },
    },
  },
  args: { mode: "review" },
  decorators: [
    (Story) => (
      <MemoryRouter>
        <div className="max-w-md">
          <Story />
        </div>
      </MemoryRouter>
    ),
  ],
} satisfies Meta<typeof AfterLike>;

export default meta;
type Story = StoryObj<typeof meta>;

/** Review first: a Like prepares the application, which waits for the person's approval. */
export const ReviewFirst: Story = {};

/** Full auto: a Like applies. */
export const FullAuto: Story = { args: { mode: "full_auto" } };
