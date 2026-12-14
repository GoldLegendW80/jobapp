import type { Meta, StoryObj } from "@storybook/react-vite";

import { PostingContent } from "@/components/shared/jobs/posting/posting-content";
import {
  LONG_TITLE_POSTING,
  postingDetail,
} from "@/design-system/fixtures/posting-details";
import { WORKED_ON_POSTING } from "@/design-system/fixtures/posting-parts";
import { POSTING_DETAIL } from "@/design-system/fixtures/postings";

const LINK = "https://careers.example.org/1";

const STRUCTURED_TEXT = [
  "## About the role",
  "Example Robotics builds robots that paint the walls of example cities. You join a team of eight engineers in Lyon.",
  "",
  "**Responsibilities**",
  "- Own the robots' path planning, from the site plan to the arm's moves",
  "- Ship a release every two weeks with the field team",
  "- Review the code of two **junior** engineers",
  "",
  "Requirements:",
  "1. Five years of Python",
  "2. Some C++ on embedded targets",
  "3. A taste for robots that paint",
  "",
  "What we offer",
  "• A team of eight, remote two days a week",
  "• A budget for books and conferences",
  "",
  "---",
  "",
  "Read more at [our careers page](https://careers.example.org/robots).",
].join("\n");

const FLAT_TEXT =
  "Example Robotics is looking for a robot painter to join its team in Lyon. You will plan the robots' paths, ship a release every two weeks with the field team and review the code of two junior engineers. Requirements: five years of Python, some C++ on embedded targets and a taste for robots that paint. We offer a team of eight, remote two days a week, and a budget for books and conferences. Send us your CV and a few words on the last robot you built, we answer within a week.";

const FRENCH_TEXT = [
  "Peintre de robots H/F",
  "",
  "Exemple Robotique conçoit des robots qui peignent les murs des villes.",
  "Vos missions",
  "Planifier les trajets des robots, du plan du chantier aux gestes du bras.",
  "Livrer une version toutes les deux semaines avec l'équipe terrain.",
  "Profil recherché :",
  "Cinq ans d'expérience en Python.",
  "Un peu de C++ embarqué.",
  "Ce que nous offrons",
  "Stack : • Python • ROS • Docker",
  "Une équipe de huit personnes à Lyon, deux jours de télétravail par semaine.",
].join("\n");

const meta = {
  title: "Shared/Jobs/Posting content",
  component: PostingContent,
  tags: ["autodocs"],
  parameters: {
    docs: {
      description: {
        component:
          "The posting itself: its status, fit, contract and work mode, its text in short lines, the competencies and gaps behind the fit, and the link to the original. The first section of a posting's main column.",
      },
    },
  },
  args: { job: postingDetail(POSTING_DETAIL), link: LINK },
} satisfies Meta<typeof PostingContent>;

export default meta;
type Story = StoryObj<typeof meta>;

/** A posting found by a search, with its text. */
export const Typical: Story = { name: "A posting with its text" };

/** A text written with headings and lists: they read as the page it came from. */
export const HeadingsAndLists: Story = {
  name: "Headings and lists",
  args: { job: { ...POSTING_DETAIL, posting_text: STRUCTURED_TEXT } },
};

/** A text stored on one line: one paragraph, whole, in a measure of about 70 characters. */
export const OneFlatParagraph: Story = {
  name: "One flat paragraph",
  args: { job: { ...POSTING_DETAIL, posting_text: FLAT_TEXT } },
};

/** A French page's text, one line per block, the title put first by the search. */
export const French: Story = {
  name: "A French posting, one line per block",
  args: { job: { ...POSTING_DETAIL, posting_text: FRENCH_TEXT } },
};

/** A fit set by hand and a staged posting. */
export const WorkedOn: Story = {
  name: "Staged, fit set by hand",
  args: { job: WORKED_ON_POSTING },
};

/** No text saved: the summary stands in, and the page says so. */
export const NoText: Story = {
  name: "No posting text, a summary",
  args: {
    job: {
      ...POSTING_DETAIL,
      posting_text: null,
      description:
        "Own the pricing team's pipelines, from tracking events to the planners' tables.",
    },
  },
};

/** Nothing to read at all, no competency, no gap. */
export const Bare: Story = {
  name: "No text and no terms",
  args: {
    job: {
      ...POSTING_DETAIL,
      posting_text: "",
      description: null,
      competencies: [],
      gaps: [],
      work_mode: null,
      fit: null,
    },
  },
};

/** An address that is not a web page is shown as text, never as a link. */
export const UnsafeLink: Story = {
  name: "A link that is not a web address",
  args: {
    job: { ...POSTING_DETAIL, url: "javascript:alert('example')" },
    link: null,
  },
};

/** A long text keeps short lines; long terms wrap. */
export const Long: Story = {
  name: "A long posting",
  args: { job: postingDetail(LONG_TITLE_POSTING) },
};

/** On a phone. */
export const OnAPhone: Story = {
  name: "On a phone",
  decorators: [
    (Story) => (
      <div className="max-w-sm">
        <Story />
      </div>
    ),
  ],
};
