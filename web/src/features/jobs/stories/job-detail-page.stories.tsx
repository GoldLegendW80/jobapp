import type { Meta, StoryObj } from "@storybook/react-vite";

import { AppAt } from "@/design-system/app-at";
import { FILLED, fakeFormShots } from "@/design-system/fixtures/applications";
import {
  fakePostingDocuments,
  postingDocument,
} from "@/design-system/fixtures/documents";
import {
  delayPostingDetail,
  failPostingDetail,
  fakePostingDetails,
  LONG_TITLE_POSTING,
  NO_PAY_NO_FIT_POSTING,
  postingDetail,
} from "@/design-system/fixtures/posting-details";
import { fakeAssessment } from "@/design-system/fixtures/posting-assessment";
import { MAY_BE_CLOSED_CHECK } from "@/design-system/fixtures/liveness";
import { MATCH } from "@/design-system/fixtures/posting-match";
import { LANGUAGE_NOTICES } from "@/design-system/fixtures/posting-notices";
import { POSTING_DETAIL, POSTINGS } from "@/design-system/fixtures/postings";
import type { JobDetail } from "@/features/jobs/api/jobs-api";
import { fakeApplication, fakeApply } from "@/test/apply";
import { member, fakeSession } from "@/test/auth";
import { fakeVersion } from "@/test/documents";

/** The first invented posting, Senior data engineer at Lumen Freight. */
const first = POSTING_DETAIL;

/** The same posting a few days on: notes, two files, a longer history and an imported field. */
const WORKED_ON: JobDetail = {
  ...postingDetail(first),
  status: "staged",
  notes:
    "Called Camille on Tuesday: the team works in English, two days a week at the office. Send the letter before Friday.",
  files: [
    {
      id: "00000000-0000-4000-a000-000000000001",
      name: "cv.pdf",
      mime: "application/pdf",
      size: 48_213,
      sha256: "ab".repeat(32),
      origin: "generated",
      created_at: "2026-11-02T09:14:00Z",
    },
    {
      id: "00000000-0000-4000-a000-000000000002",
      name: "answers.json",
      mime: "application/json",
      size: 2_048,
      sha256: "cd".repeat(32),
      origin: "upload",
      created_at: "2026-11-03T16:40:00Z",
    },
  ],
  file_count: 2,
  events: [
    {
      id: 3,
      at: "2026-11-03T16:41:00Z",
      kind: "status",
      data: { from: "cv_ready", to: "staged" },
    },
    {
      id: 2,
      at: "2026-11-02T09:15:00Z",
      kind: "fit",
      data: { from: 84, to: 91 },
    },
    {
      id: 1,
      at: `${first.found_on}T07:12:00Z`,
      kind: "created",
      data: { slug: first.slug, via: "sweep" },
    },
  ],
  events_total: 3,
  legacy: { sheet_row: "jobs.csv, row 12" },
};

const meta = {
  title: "Pages/Jobs/Posting",
  parameters: {
    layout: "fullscreen",
    page: true,
    docs: {
      description: {
        component:
          "One posting, route /jobs/:id, in the order of weight. The header names it, with the company, the place and the pay on one line, Like, Pass, Chat and Edit details; its notices (a visa, a language) follow, then Why it fits: the blend first, the keyword fit, career and culture as figures. The posting itself (its status, fit, contract and work mode, its text, the competencies and gaps, the link to the original), the notes and the files fill the main column, the history and imported fields folded under them; the side rail holds what the person acts with: Your application with Apply first, the CV and the letter, status and fit, the interview, the assessments, then the dates and sources. From 640 px wide the main column and the side rail scroll each on their own under the header, so the page fits a laptop's screen; a window too short for 16rem of columns scrolls. The Jobs list's detail pane shows the same content, stacked when the pane is narrow.",
      },
    },
  },
  beforeEach: () => {
    fakeSession(member);
    fakePostingDetails([
      ...POSTINGS,
      LONG_TITLE_POSTING,
      NO_PAY_NO_FIT_POSTING,
    ]);
  },
  render: () => <AppAt path={`/jobs/${first.id}`} />,
} satisfies Meta;

export default meta;
type Story = StoryObj<typeof meta>;

/** As a job seeker, I want a posting's pay, fit, skills and text on one page with Apply at hand, so that I can decide and apply without hunting. */
export const ReadAPosting: Story = {};

/** The posting once read by the assistant: a blend, career and culture, and a language it asks for. */
const FITTING: JobDetail = {
  ...postingDetail(first),
  blend: 81,
  match: MATCH,
  notices: LANGUAGE_NOTICES,
};

/** As a job seeker, I want to see first why a posting fits me or not, its fit, blend, career and culture and what it asks that I lack, so that I decide before I read it all. */
export const SeeWhyAPostingFits: Story = {
  beforeEach: () => {
    fakePostingDetails([FITTING]);
  },
};

/** As a job seeker, I want the posting's documents, status, notes, files and history on the same page, so that I find what I did and what comes next. */
export const SeeEverythingAboutAPosting: Story = {
  beforeEach: () => {
    fakePostingDocuments(WORKED_ON, [
      postingDocument("cv", first.id, {
        latest: fakeVersion({ number: 2 }),
        generation: { status: "done", wait_reason: null },
      }),
      postingDocument("letter", first.id, {
        id: "letter-doc",
        latest: fakeVersion(),
        generation: { status: "done", wait_reason: null },
      }),
    ]);
  },
};

/** The worked on posting read by the assistant, with a text five times the usual length. */
const LONG: JobDetail = {
  ...WORKED_ON,
  blend: 81,
  match: MATCH,
  notices: LANGUAGE_NOTICES,
  description: Array.from(
    { length: 5 },
    () => postingDetail(first).description ?? "",
  ).join("\n\n"),
};

/** As a job seeker on a laptop, I want a long posting to scroll inside its column, with its title, Like, Pass and Apply in view, so that the page never scrolls away from them. */
export const ReadALongPosting: Story = {
  beforeEach: () => {
    fakePostingDetails([LONG]);
    fakePostingDocuments(LONG, [
      postingDocument("cv", first.id, {
        latest: fakeVersion({ number: 2 }),
        generation: { status: "done", wait_reason: null },
      }),
    ]);
  },
};

/** As a job seeker who ticked Review first, I want the filled form under Your application, so that I approve only what I agree with. */
export const CheckTheFilledForm: Story = {
  beforeEach: () => {
    fakeApply({
      application: fakeApplication("ready", { posting_id: first.id }),
      answers: FILLED,
      reviewBeforeSend: true,
    });
    fakeFormShots();
  },
};

/** As a job seeker, I want a long title and company to wrap in full, so that I know exactly which role this is. */
export const ReadALongTitle: Story = {
  render: () => <AppAt path={`/jobs/${LONG_TITLE_POSTING.id}`} />,
};

/** As a job seeker, I want a posting without pay or score to say so plainly, so that I never mistake a gap for a figure. */
export const SeeAPostingWithoutPayOrFit: Story = {
  render: () => <AppAt path={`/jobs/${NO_PAY_NO_FIT_POSTING.id}`} />,
};

/** As a job seeker, I want to see the posting is on its way, so that a slow answer never looks like an empty page. */
export const WaitForThePosting: Story = {
  beforeEach: () => {
    delayPostingDetail(first.id, 10_000);
  },
};

/** As a job seeker, I want to know when a posting could not be loaded, so that I can try again. */
export const PostingUnavailable: Story = {
  beforeEach: () => {
    failPostingDetail(first.id, 500);
  },
};

/** As a job seeker, I want an old link to a deleted posting to say the page is gone, so that I can go back to my list. */
export const PostingNoLongerExists: Story = {
  beforeEach: () => {
    failPostingDetail(first.id, 404);
  },
};

/** As a job seeker, I want the posting in one column on my phone with Apply near the top, so that I can apply on the go. */
export const ReadAPostingOnMyPhone: Story = {
  globals: { viewport: { value: "mobile2", isRotated: false } },
};

/** As a job seeker, I want to read which requirements a posting weighs, where I am strong or missing, what it leaves unsaid about the role and a one sentence verdict, so that I decide before writing documents. */
export const AssessAPosting: Story = {
  beforeEach: () => {
    fakeAssessment();
  },
};

/** As a job seeker, I want a posting the search kept outside my criteria to say what is outside, so that I know before I apply that it is no match of my search. */
export const SeeWhatIsOutsideMyCriteria: Story = {
  beforeEach: () => {
    fakePostingDetails([
      {
        ...first,
        contract_type: "Stage",
        outside_criteria: ["contract", "older"],
        published_on: "2026-10-01",
        found_on: "2026-11-26",
      },
    ]);
  },
};

/** As a job seeker, I want a posting seen only in a list to say so, why its CV and Apply wait, and let me paste its text, so that I can act on it without waiting for a search. */
export const PasteTheTextOfAPostingSeenInAList: Story = {
  beforeEach: () => {
    fakePostingDetails([
      {
        ...first,
        list_url: "https://aggregator.example.org/jobs?q=genai",
      },
    ]);
  },
};

/** As a job seeker, I want to see when a posting's own page may say it is closed, with its words, so that I close it in one click before writing anything. */
export const SeeThatAPostingMayBeClosed: Story = {
  beforeEach: () => {
    fakePostingDetails([{ ...first, liveness: MAY_BE_CLOSED_CHECK }]);
  },
};
