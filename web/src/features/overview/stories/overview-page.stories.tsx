import type { Meta, StoryObj } from "@storybook/react-vite";

import { AppAt } from "@/design-system/app-at";
import { fakeSession, member } from "@/test/auth";

const meta = {
  title: "Pages/Overview/Overview",
  parameters: {
    layout: "fullscreen",
    page: true,
    docs: {
      description: {
        component:
          "The first entry of the sidebar. Until the Overview is built (#931, UI2) it says what it will hold and leads to Jobs, the home after sign in. Route /overview.",
      },
    },
  },
  render: () => <AppAt path="/overview" />,
} satisfies Meta;

export default meta;
type Story = StoryObj<typeof meta>;

/** As a job seeker, I want the Overview to say what it will show me, so that I know where to go until then. */
export const SeeWhatTheOverviewWillHold: Story = {
  beforeEach: () => {
    fakeSession(member);
  },
};
