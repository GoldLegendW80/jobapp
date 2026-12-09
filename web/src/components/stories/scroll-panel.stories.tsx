import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter } from "react-router";
import { expect } from "storybook/test";

import { ScrollPanel } from "@/components/blocks/scroll-panel";
import { cn } from "@/lib/utils";

const meta = {
  title: "Components/Scroll panel",
  component: ScrollPanel,
  tags: ["autodocs"],
  parameters: {
    layout: "fullscreen",
    docs: {
      description: {
        component:
          "The white panel of a frame (the shell, the wizard, the pages before sign in). On a wide screen it scrolls the page inside the dark frame, which fills the window exactly: a new page opens at its top, Back returns to where a page was left, and sticky bars stick to its edges. On a phone the window scrolls the page instead. `useScrollPanel` gives a page the panel, or nothing when the window scrolls.",
      },
    },
  },
  decorators: [
    (Story, { args }) => (
      <MemoryRouter>
        <div
          className={cn(
            "flex bg-frame p-3",
            args.scrolls ? "h-dvh" : "min-h-dvh",
          )}
        >
          <Story />
        </div>
      </MemoryRouter>
    ),
  ],
  args: {
    scrolls: true,
    className: "flex min-w-0 flex-1 flex-col bg-background rounded-[1.375rem]",
    children: (
      <div className="flex flex-col gap-4 p-6">
        {Array.from({ length: 40 }, (_, index) => (
          <p key={index} className="max-w-prose text-[15px]">
            Row {index + 1} of a page longer than the window.
          </p>
        ))}
        <div className="sticky bottom-4 rounded-lg border bg-popover p-3 shadow-lg">
          A bar that sticks to the panel&apos;s bottom edge.
        </div>
      </div>
    ),
  },
} satisfies Meta<typeof ScrollPanel>;

export default meta;
type Story = StoryObj<typeof meta>;

/** A wide screen: the panel scrolls, the window stays still, and the sticky bar rides the panel's
 * bottom edge. */
export const Scrolls: Story = {
  play: async ({ canvasElement }) => {
    const panel = canvasElement.querySelector<HTMLElement>(
      "[data-scroll-panel]",
    );
    await expect(panel).not.toBeNull();
    if (!panel) return;
    panel.scrollTo({ top: panel.scrollHeight });
    await expect(window.scrollY).toBe(0);
    await expect(document.documentElement.scrollHeight).toBe(
      window.innerHeight,
    );
    await expect(panel.scrollTop).toBeGreaterThan(0);
  },
};

/** A phone: the panel leaves the scrolling to the window. */
export const LeavesItToTheWindow: Story = {
  args: { scrolls: false },
};
