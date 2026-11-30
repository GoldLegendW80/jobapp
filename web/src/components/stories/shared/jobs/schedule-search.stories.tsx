import type { Meta, StoryObj } from "@storybook/react-vite";
import { screen, userEvent } from "storybook/test";

import { ScheduleSearch } from "@/components/shared/jobs/schedule-search";
import { Button } from "@/components/ui/button";
import { camilleProfile } from "@/design-system/fixtures/camille-profile";
import {
  MAIN_SEARCH,
  REMOTE_SEARCH,
} from "@/design-system/fixtures/saved-searches";
import {
  WEEKDAYS_SCHEDULE,
  fakeSchedule,
} from "@/design-system/fixtures/jobs-actions";
import { withApp } from "@/design-system/with-app";
import { fakeProfile } from "@/test/profile";
import { fakeSearches } from "@/test/searches";

const meta = {
  title: "Shared/Jobs/Schedule search",
  component: ScheduleSearch,
  tags: ["autodocs"],
  decorators: [withApp],
  parameters: {
    docs: {
      description: {
        component:
          "Opens the schedule of one search in place, from any control: the Overview's Scheduled searches card and the sidebar's foot card use it, with the search as the list of searches holds it.",
      },
      story: { inline: false, height: "720px" },
    },
  },
  args: {
    search: MAIN_SEARCH,
    children: (open: () => void) => (
      <Button type="button" aria-haspopup="dialog" onClick={open}>
        Schedule a search
      </Button>
    ),
  },
  beforeEach: () => {
    fakeProfile(camilleProfile());
    fakeSchedule(WEEKDAYS_SCHEDULE);
    fakeSearches({ saved: [REMOTE_SEARCH] });
  },
  play: async () => {
    await userEvent.click(
      await screen.findByRole("button", { name: "Schedule a search" }),
    );
  },
} satisfies Meta<typeof ScheduleSearch>;

export default meta;
type Story = StoryObj<typeof meta>;

/** The main search: its schedule holds the time zone of every search. */
export const MainSearch: Story = { name: "The main search" };

/** A saved search: its own schedule, saved with the rest of it. */
export const SavedSearch: Story = {
  name: "A saved search",
  args: { search: REMOTE_SEARCH },
};
