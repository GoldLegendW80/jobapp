import type { Meta, StoryObj } from "@storybook/react-vite";
import { http, HttpResponse } from "msw";

import { DECK, DECK_READINGS } from "@/design-system/fixtures/discover";
import { NOTICES } from "@/design-system/fixtures/posting-notices";
import { withApp } from "@/design-system/with-app";
import { fakeDeck, makeCard } from "@/test/deck";
import { server } from "@/test/server";

import { WhyItFits } from "../components/deck/why-it-fits";

const TOP = DECK[0] ?? makeCard(1);

const meta = {
  title: "Pages/Discover/Why it fits",
  component: WhyItFits,
  tags: ["autodocs"],
  decorators: [
    withApp,
    (Story) => (
      <div className="max-w-sm">
        <Story />
      </div>
    ),
  ],
  parameters: {
    docs: {
      description: {
        component:
          "Beside the deck of Discover, under Like on a phone: why the posting on top fits. Its blend when it is rated, then its keyword fit, the career and the culture of the assistant's reading with their strengths and gaps, then what to know before applying, in full.",
      },
    },
  },
  args: { card: TOP },
} satisfies Meta<typeof WhyItFits>;

export default meta;
type Story = StoryObj<typeof meta>;

/** Read by the assistant: the blend first, the fit, career and culture, strengths and gaps. */
export const Read: Story = {
  beforeEach: () => {
    fakeDeck([TOP], { postings: DECK_READINGS });
  },
};

/** With what to know before applying: a visa, a closing date, a language. */
export const WithNotices: Story = {
  args: { card: { ...TOP, notices: NOTICES } },
  beforeEach: () => {
    fakeDeck([TOP], { postings: DECK_READINGS });
  },
};

/** Not read yet: the fit alone, and a line on why there is no blend. */
export const NotReadYet: Story = {
  beforeEach: () => {
    fakeDeck([TOP]);
  },
};

/** The reading could not be loaded: said, with Retry. */
export const CouldNotLoad: Story = {
  beforeEach: () => {
    server.use(
      http.get("*/api/jobs/:id", () =>
        HttpResponse.json({ detail: "Server error" }, { status: 500 }),
      ),
    );
  },
};
