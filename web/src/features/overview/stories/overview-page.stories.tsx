import type { Meta, StoryObj } from "@storybook/react-vite";

import { AppAt } from "@/design-system/app-at";
import {
  fakeEmptyOverview,
  fakeOverview,
  fakeOverviewDown,
  fakeSlowOverview,
} from "@/design-system/fixtures/overview";
import { phoneScreen } from "@/design-system/fixtures/phone-screen";
import { queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";

const meta = {
  title: "Pages/Overview/Overview",
  parameters: {
    layout: "fullscreen",
    page: true,
    docs: {
      description: {
        component:
          "The signed in home, where the brand, sign in and / lead. Its jobs: see what needs you and act on it, then see how the search goes and what to apply to next. First What needs you (applications waiting for an answer, a review or a sign in, runs that failed), then the key figures with today's change, then the searches and the best matches beside the next search and the applications under way. Each card has its one action, and its own loading, empty and error states. Route /overview.",
      },
    },
  },
  render: () => <AppAt path="/overview" />,
} satisfies Meta;

export default meta;
type Story = StoryObj<typeof meta>;

/** As a job seeker, I want to see first what waits for me, each with its button, so that nothing stalls on me. */
export const SeeWhatNeedsYou: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeOverview();
  },
};

/** As a job seeker, I want an offer the app could not fill to carry "Let the assistant apply" in What needs you, so that I start it from the home page. */
export const LetTheAssistantApply: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeOverview(Date.now(), false, [
      queueItem(9, "needs_person", {
        title: "VIE software engineer",
        company: "Business France",
        mode: "review",
        needs: "submit_not_designated",
        offers_assistant: true,
      }),
    ]);
  },
};

/** As a job seeker whose application stopped because nobody came to a sign in, I want a Resume on its row, so that I know I can go on. */
export const ResumeAStoppedApplication: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeOverview(Date.now(), true);
  },
};

/** As a job seeker on my phone, I want the same page in one column, so that I can act from anywhere. */
export const OnAPhone: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeOverview();
    return phoneScreen();
  },
};

/** As a new member, I want the Overview to say how to begin, so that an empty page still leads somewhere. */
export const OnTheFirstDay: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeEmptyOverview();
  },
};

/** As a job seeker on a slow network, I want each card to show it is loading, so that I know more is coming. */
export const WhileItLoads: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeSlowOverview();
  },
};

/** As a job seeker, I want each card to say what could not be read, with Retry, so that one failure hides nothing else. */
export const WhenTheApiIsDown: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeOverviewDown();
  },
};
