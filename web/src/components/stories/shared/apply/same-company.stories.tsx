import type { Meta, StoryObj } from "@storybook/react-vite";

import { SameCompany } from "@/components/shared/apply/same-company";

const meta = {
  title: "Shared/Apply/Same company",
  component: SameCompany,
  tags: ["autodocs"],
  parameters: {
    docs: {
      description: {
        component:
          "The person's other applications to the same company, in the api's sentences: under Your application after a click on Apply, under each posting of the Apply confirmation and on a card of Applications. A fact, never a stop: nothing waits for an answer.",
      },
    },
  },
  args: {
    sentences: [
      "You also apply to Example Robotics SA with Ingénieur Robotique.",
    ],
  },
} satisfies Meta<typeof SameCompany>;

export default meta;
type Story = StoryObj<typeof meta>;

/** The same posting found on two boards, one name with its legal form: the other is under way. */
export const OneUnderWay: Story = {
  name: "Another application under way",
};

/** One under way and one sent this month, then those past three counted. */
export const SeveralOthers: Story = {
  name: "Several other applications",
  args: {
    sentences: [
      "You also apply to Example Robotics SA with Ingénieur Robotique.",
      "You applied to Example Robotics on 4 October 2026: Data Engineer.",
      "You applied to Example Robotics on 30 August 2026: Platform Engineer.",
      "And 2 more applications to this company.",
    ],
  },
};

/** No other application at the company, or its name is not stated: nothing shows. */
export const NoneSaid: Story = {
  name: "Nothing to say, nothing shows",
  args: { sentences: [] },
};

/** On a phone, a long title wraps. */
export const OnAPhone: Story = {
  name: "On a phone",
  args: {
    sentences: [
      "You also apply to Example Robotics SA with Senior Robotics Software Engineer, Motion Planning and Controls for Warehouse Fleets.",
    ],
  },
  decorators: [
    (Story) => (
      <div className="max-w-xs">
        <Story />
      </div>
    ),
  ],
};
