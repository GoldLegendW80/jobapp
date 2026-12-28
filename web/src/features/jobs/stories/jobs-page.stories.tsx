import type { Meta, StoryObj } from "@storybook/react-vite";
import { http, HttpResponse } from "msw";
import { expect, userEvent, within } from "storybook/test";

import { AppAt } from "@/design-system/app-at";
import { filledBefore } from "@/design-system/fixtures/onboarding";
import {
  fakePostingDetails,
  LONG_TITLE_POSTING,
  NO_PAY_NO_FIT_POSTING,
} from "@/design-system/fixtures/posting-details";
import { POSTINGS } from "@/design-system/fixtures/postings";
import {
  runningSweep,
  websiteOfSweep,
} from "@/design-system/fixtures/sweep-progress";
import { member, fakeSession } from "@/test/auth";
import { emptySweeps } from "@/test/handlers";
import { fakeJobsApi } from "@/test/jobs";
import { fakeSearches } from "@/test/searches";
import { server } from "@/test/server";
import {
  REMOTE_SEARCH,
  WAITING_SEARCH,
} from "@/design-system/fixtures/saved-searches";

const meta = {
  title: "Pages/Jobs/Jobs",
  parameters: {
    layout: "fullscreen",
    page: true,
    docs: {
      description: {
        component:
          "The postings found for the person, scored against their profile: the List view of Jobs. Route /jobs, the first page after signing in. Each row says first what decides: the blend beside the title when the posting is rated, its keyword fit under it (else the fit), then New, the status, may be closed, what is outside the criteria (a language among them) and seen only in a list, and acts in place with Like, Pass and Apply. One header for both views (Find jobs, Add a posting, and More actions: the automatic search, past searches, rescoring), the List and Map tabs, then a toolbar: search, Filters, and the status toggles with their counts. From 1024px wide the list and the selected posting sit side by side, each scrolling on its own; the selection is in the address (`/jobs?job=<id>`), the first posting when none. Below, the list alone, a tap opening the posting's page.",
      },
    },
  },
  render: () => <AppAt path="/jobs" />,
} satisfies Meta;

export default meta;
type Story = StoryObj<typeof meta>;

/** The postings of every story but the empty ones, and their pages. */
function postings(rows = POSTINGS) {
  fakeSession(member);
  fakeJobsApi(rows);
  fakePostingDetails(rows);
}

/** As a job seeker, I want to see every posting found for me with its fit, status and pay, so that I can pick which ones to act on. */
export const BrowsePostings: Story = {
  beforeEach: () => {
    postings();
  },
};

/** Today, as the story runs, so the first postings read New on any day. */
const TODAY = new Date().toISOString().slice(0, 10);

/** As a job seeker, I want each row to say first its blend, or its fit when it is not rated,, whether it is new, closed or asks a language I lack, with Like, Pass and Apply on it, so that I tell at a glance which postings deserve my time and act without leaving the list. */
export const SeeWhichPostingsAreWorthMyTime: Story = {
  beforeEach: () => {
    const [first, second, third, ...rest] = POSTINGS;
    postings([
      ...(first
        ? [{ ...first, status: "found", found_on: TODAY, blend: 84 }]
        : []),
      ...(second
        ? [
            {
              ...second,
              status: "found",
              found_on: TODAY,
              blend: 71,
              outside_criteria: [],
              languages_missing: ["German"],
            },
          ]
        : []),
      ...(third
        ? [
            {
              ...third,
              status: "shortlisted",
              liveness: {
                verdict: "may_be_closed",
                reason: "closed_words",
                checked_at: `${TODAY}T07:00:00Z`,
              },
            },
          ]
        : []),
      ...rest,
    ]);
  },
  play: async ({ canvasElement }) => {
    const list = within(
      await within(canvasElement).findByRole("list", { name: "Postings" }),
    );
    await expect((await list.findAllByText("New")).length).toBeGreaterThan(0);
    await expect(await list.findByText(/^Blend 84/)).toBeVisible();
  },
};

/** As a job seeker, I want the posting I pick in the list to open beside it, so that I can read it without losing my place. */
export const SelectAPosting: Story = {
  beforeEach: () => {
    postings();
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    const list = await page.findByRole("list", { name: "Postings" });
    const item = (await within(list).findByText("Atelier Brume")).closest("li");
    if (item) await userEvent.click(item);
    await expect(
      await page.findByRole("heading", {
        level: 2,
        name: POSTINGS[2]?.title,
      }),
    ).toBeVisible();
  },
};

/** A search half way through its websites, the second read in the person's browser. */
const SEARCH = runningSweep([
  websiteOfSweep("Welcome to the Jungle", "done"),
  websiteOfSweep("Free-Work", "running"),
]);

/** As a job seeker whose profile came before the setup steps, I want the list and the posting under the reminder to finish setting up while a search runs, so that I follow the search and read postings without scrolling. */
export const SeeTheListWhileASearchRuns: Story = {
  beforeEach: () => {
    postings();
    server.use(
      http.get("*/api/opportunities/onboarding", () =>
        HttpResponse.json(filledBefore),
      ),
      http.get("*/api/jobs/sweeps", () =>
        HttpResponse.json({ ...emptySweeps, items: [SEARCH] }),
      ),
      http.get("*/api/jobs/sweeps/:id", () =>
        HttpResponse.json({ ...SEARCH, new_jobs: [] }),
      ),
    );
  },
};

/** As a job seeker, I want the selected posting kept in the address, so that a reload, back or a shared link shows it again. */
export const OpenALinkToAPosting: Story = {
  render: () => <AppAt path={`/jobs?job=${POSTINGS[3]?.id ?? ""}`} />,
  beforeEach: () => {
    postings();
  },
};

/** As a job seeker, I want to narrow the list by status, type, company, fit and dates in one panel, so that the list holds only what I want to see. */
export const FilterThePostings: Story = {
  render: () => (
    <AppAt path="/jobs?status=found&status=shortlisted&fit_min=40" />
  ),
  beforeEach: () => {
    postings();
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("button", { name: /^Filters/ }),
    );
  },
};

/** As a job seeker, I want every posting a search kept, those outside my criteria marked with what is outside, and a filter for them, so that I see every job without taking one for a match. */
export const SeePostingsOutsideMyCriteria: Story = {
  beforeEach: () => {
    const [first, second, ...rest] = POSTINGS;
    postings([
      ...(first ? [first] : []),
      ...(second
        ? [
            {
              ...second,
              contract_type: "Freelance",
              work_mode: "remote",
              outside_criteria: ["contract", "work_mode"],
            },
          ]
        : []),
      ...rest,
    ]);
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    const list = await page.findByRole("list", { name: "Postings" });
    await expect(
      await within(list).findByText(
        "Outside your criteria: freelance mission, remote",
      ),
    ).toBeVisible();
    await userEvent.click(page.getByRole("button", { name: /^Filters/ }));
  },
};

/** As a job seeker, I want a posting a search saw only in a list to say so, with the list and its own page, and a filter for them, so that I know its text is the card's before I act on it. */
export const SeePostingsSeenOnlyInAList: Story = {
  beforeEach: () => {
    const [first, second, ...rest] = POSTINGS;
    postings([
      ...(first ? [first] : []),
      ...(second
        ? [
            {
              ...second,
              list_url: "https://aggregator.example.org/jobs?q=genai",
            },
          ]
        : []),
      ...rest,
    ]);
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    const list = await page.findByRole("list", { name: "Postings" });
    await expect(
      (await within(list).findAllByTestId("listed-mention"))[0],
    ).toBeVisible();
    await userEvent.click(page.getByRole("button", { name: /^Filters/ }));
  },
};

/** As a job seeker, I want to see the postings of one status with their count in one click, so that I can work through my pipeline a stage at a time. */
export const PickAStatus: Story = {
  beforeEach: () => {
    postings();
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("button", { name: /^Shortlisted: \d/ }),
    );
  },
};

/** As a job seeker, I want to see whether the app searches by itself and change it from the page's menu, so that I know when new postings come in. */
export const CheckTheAutomaticSearch: Story = {
  beforeEach: () => {
    postings();
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await page.findByRole("list", { name: "Postings" });
    await userEvent.click(
      await page.findByRole("button", { name: "More actions" }),
    );
  },
};

/** As a job seeker, I want to keep several searches and run the one I need in two clicks, so that each kind of role I look for has its own websites, titles and places. */
export const RunOneOfMySearches: Story = {
  beforeEach: () => {
    postings();
    fakeSearches({ saved: [REMOTE_SEARCH, WAITING_SEARCH] });
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await page.findByRole("list", { name: "Postings" });
    await userEvent.click(page.getByRole("button", { name: "Find jobs" }));
  },
};

/** As a job seeker, I want to run one of my searches by itself on the days and times I choose, so that each kind of role I look for comes in without my clicking. */
export const ScheduleOneOfMySearches: Story = {
  beforeEach: () => {
    postings();
    fakeSearches({ saved: [REMOTE_SEARCH, WAITING_SEARCH] });
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    const body = within(canvasElement.ownerDocument.body);
    await page.findByRole("list", { name: "Postings" });
    await userEvent.click(page.getByRole("button", { name: "Find jobs" }));
    await userEvent.click(
      await body.findByRole("button", {
        name: `More actions for ${WAITING_SEARCH.name}`,
      }),
    );
    await userEvent.click(
      await body.findByRole("menuitem", { name: "Schedule" }),
    );
    await expect(
      await body.findByRole("dialog", {
        name: `Automatic search of ${WAITING_SEARCH.name}`,
      }),
    ).toBeVisible();
  },
};

/** As a job seeker, I want to tick several postings and act on them at once, so that a morning of sorting takes a few clicks. */
export const ActOnASelection: Story = {
  beforeEach: () => {
    postings();
  },
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    for (const company of ["Lumen Freight", "Kestrel Health"])
      await userEvent.click(
        await page.findByRole("checkbox", {
          name: new RegExp(` at ${company}$`),
        }),
      );
  },
};

/** As a job seeker, I want a long title to stay readable in the list and in full beside it, so that two similar postings never look the same. */
export const ReadALongTitle: Story = {
  beforeEach: () => {
    postings([LONG_TITLE_POSTING, ...POSTINGS]);
  },
};

/** As a job seeker, I want a posting without pay or score to say so plainly, so that I never mistake a gap for a figure. */
export const SeeAPostingWithoutPayOrFit: Story = {
  beforeEach: () => {
    postings([NO_PAY_NO_FIT_POSTING, ...POSTINGS]);
  },
};

/** As a job seeker, I want to know when my filters hide every posting, so that I can clear them in one click. */
export const NoPostingMatches: Story = {
  render: () => <AppAt path="/jobs?q=astronaut" />,
  beforeEach: () => {
    postings();
  },
};

/** As a job seeker, I want the empty list to tell me how to find postings, so that I am never stuck on a blank page. */
export const NoPostingsYet: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeJobsApi([]);
  },
};

/** As a job seeker, I want placeholders while the postings load, so that I know the page is working. */
export const WaitForThePostings: Story = {
  beforeEach: () => {
    fakeSession(member);
    // The api gives up at 15 seconds: the postings come after 10.
    fakeJobsApi(POSTINGS, { latencyMs: 10_000 });
    fakePostingDetails();
  },
};

/** As a job seeker, I want to know when the list could not be loaded, so that I can try again instead of thinking I have no postings. */
export const ListUnavailable: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeJobsApi([], {
      respond: () =>
        HttpResponse.json({ detail: "Server error" }, { status: 500 }),
    });
  },
};

/** As a job seeker, I want the list alone on my phone, a tap opening the posting, so that each card is easy to read and to tap. */
export const BrowseOnMyPhone: Story = {
  globals: { viewport: { value: "mobile2", isRotated: false } },
  beforeEach: () => {
    postings();
  },
};
