import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter } from "react-router";
import { expect } from "storybook/test";

import { Brand } from "@/components/blocks/brand";
import { PanelFrame } from "@/components/blocks/panel-frame";
import { PageHeader } from "@/components/blocks/page-header";
import { Button } from "@/components/ui/button";

const meta = {
  title: "Components/Panel frame",
  component: PanelFrame,
  tags: ["autodocs"],
  parameters: {
    layout: "fullscreen",
    docs: {
      description: {
        component:
          "The frame of the pages before sign in: the dark frame filling the window exactly around one white panel, which scrolls the page inside it, like the signed in shell without its sidebar. A phone shows the panel alone, and the window scrolls it.",
      },
    },
  },
  decorators: [
    (Story) => (
      <MemoryRouter>
        <Story />
      </MemoryRouter>
    ),
  ],
  args: {
    children: (
      <div className="flex flex-col gap-8 p-6 sm:p-8">
        <Brand to="/" className="bg-transparent pl-0" />
        <PageHeader
          title="Example Robotics careers"
          description="A page outside the signed in app, in the same look."
          actions={<Button>Sign in</Button>}
        />
      </div>
    ),
  },
} satisfies Meta<typeof PanelFrame>;

export default meta;
type Story = StoryObj<typeof meta>;

/** The frame on a wide screen: the dark frame edge to edge, the white panel. */
export const Wide: Story = {};

/** A page longer than the window: the panel scrolls it, the window stays still, and at the bottom
 * the dark frame shows under the panel as above it. */
export const ALongPage: Story = {
  args: {
    children: (
      <div className="flex flex-col gap-8 p-6 sm:p-8">
        <Brand to="/" className="bg-transparent pl-0" />
        <PageHeader
          title="Example Robotics careers"
          description="A page longer than the window."
        />
        {Array.from({ length: 30 }, (_, index) => (
          <p key={index} className="max-w-prose text-[15px]">
            Paragraph {index + 1}: the panel scrolls this text inside the dark
            frame, which keeps 12 px around it on every side.
            <span className="sr-only">
              Text for a screen reader, laid out absolutely.
            </span>
          </p>
        ))}
      </div>
    ),
  },
  play: async ({ canvasElement }) => {
    const panel = canvasElement.querySelector<HTMLElement>(
      "[data-scroll-panel]",
    );
    if (!panel) return;
    panel.scrollTo({ top: panel.scrollHeight });
    await expect(window.scrollY).toBe(0);
    await expect(document.documentElement.scrollHeight).toBe(
      window.innerHeight,
    );
    await expect(
      window.innerHeight - panel.getBoundingClientRect().bottom,
    ).toBe(12);
  },
};

/** On a phone the panel alone, edge to edge: nothing scrolls sideways. */
export const OnAPhone: Story = {
  globals: { viewport: { value: "mobile2", isRotated: false } },
};
