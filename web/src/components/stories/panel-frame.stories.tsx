import type { Meta, StoryObj } from "@storybook/react-vite";
import { MemoryRouter } from "react-router";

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
          "The frame of the pages before sign in: the dark frame filling the whole window around one white panel, like the signed in shell without its sidebar. A phone shows the panel alone.",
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

/** On a phone the panel alone, edge to edge: nothing scrolls sideways. */
export const OnAPhone: Story = {
  globals: { viewport: { value: "mobile2", isRotated: false } },
};
