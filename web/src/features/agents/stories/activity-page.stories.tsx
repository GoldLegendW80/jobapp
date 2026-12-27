import type { Meta, StoryObj } from "@storybook/react-vite";
import { http, HttpResponse } from "msw";
import { userEvent, within } from "storybook/test";

import { AppAt } from "@/design-system/app-at";
import {
  ASSESS_RUN_ID,
  FAILED_RUN_ID,
  LONG_LOG,
  LONG_RUN,
  LONG_RUN_ID,
  PARTIAL_RUN_ID,
  PRIVATE_RUN_ID,
  PRIVATE_STEPS,
  RUN_UNDER_WAY_ID,
  SEARCH_RUN_ID,
  TRIAGE_STEP_ID,
  WEBSITE_STEPS,
  WEBSITE_STEP_IDS,
  fakeActivityApi,
  manyWorkflowRuns,
} from "@/design-system/fixtures/activity";
import { FINISHED_STEPS, RUNNING_STEPS } from "@/design-system/fixtures/runs";
import { fakeSession, member } from "@/test/auth";
import { server } from "@/test/server";

const meta = {
  title: "Pages/Activity",
  parameters: {
    layout: "fullscreen",
    page: true,
    docs: {
      description: {
        component:
          "The person's workflow runs: what needs a look first (failed, done with a problem), then what is under way, then what ended, each group newest first with its count, and a key figure for each above them on a wide screen. The workflows are a filter in the side rail. Each run says how it was triggered, what it is about, its status, when and how long. A run's page shows its status by the title, why it failed or ended with a problem first with the posting to open, then on the side its summary and its steps, and beside them two tabs: the log of the agent step chosen, live while it runs, and the workflow's graph with each step's status and duration. On a wide screen each page fits the window: the runs, the steps and the log scroll in their own panels. Routes /activity, /activity/:workflow and /activity/runs/:id; /runs and /runs/:id lead there. Activity is in the main navigation.",
      },
    },
  },
  render: () => <AppAt path="/activity" />,
} satisfies Meta;

export default meta;
type Story = StoryObj<typeof meta>;

/** As a job seeker, I want to see first what failed or ended with a problem, then what runs, then what ended, so that I know at a glance what needs me and what the app did for me. */
export const AllWorkflows: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi();
  },
};

/** As a job seeker with weeks of activity, I want the page to fit my screen, the runs scrolling in their own panel beside the workflows, so that the filter and the figures stay in view. */
export const ManyRuns: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi({ runs: manyWorkflowRuns(60) });
  },
};

/** As a job seeker, I want one workflow's many runs to fit my screen too. */
export const ManyRunsOfOneWorkflow: Story = {
  ...ManyRuns,
  render: () => <AppAt path="/activity/job_search" />,
};

/** As a job seeker, I want the runs of one workflow only, so that I find the application I am looking for. */
export const OneWorkflow: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi();
  },
  render: () => <AppAt path="/activity/application" />,
};

/** As a new user, I want the empty activity to say what will appear here, so that an empty page does not look broken. */
export const NoActivityYet: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi({ runs: [] });
  },
};

/** As a job seeker, I want to see where a run is while it works: what is done, what is at work and what comes next, so that I am never waiting on something I cannot see. */
export const ARunUnderWay: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi({
      step: {
        changes: { input_tokens: null, output_tokens: null, cost_usd: null },
        steps: RUNNING_STEPS,
        open: true,
      },
    });
  },
  render: () => <AppAt path={`/activity/runs/${RUN_UNDER_WAY_ID}`} />,
};

/** As a job seeker, I want a failed run to show by its title that it failed, which step failed and why, so that I know what to do next. */
export const AFailedRun: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi({
      step: {
        changes: { error: "max_turns", credential_kind: "anthropic_api_key" },
        steps: [
          ...RUNNING_STEPS,
          {
            seq: 7,
            at: "2026-11-05T08:18:51Z",
            kind: "status",
            data: { status: "failed", error: "max_turns" },
          },
        ],
      },
    });
  },
  render: () => <AppAt path={`/activity/runs/${FAILED_RUN_ID}`} />,
};

/** As a job seeker, I want a run that did its work with a problem told from one that failed, with why on the run and on its steps, so that I know what is kept and what to do again. */
export const ARunDoneWithAProblem: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi();
  },
  render: () => <AppAt path={`/activity/runs/${PARTIAL_RUN_ID}`} />,
};

/** As a job seeker, I want to open a step's log, unfold a tool call and filter the lines, so that I see exactly what the agent read and did. */
export const AStepsLogOpen: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi({ step: { steps: FINISHED_STEPS } });
  },
  render: () => (
    <AppAt path={`/activity/runs/${ASSESS_RUN_ID}?step=${TRIAGE_STEP_ID}`} />
  ),
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("button", { name: /Tool call: get_job/ }),
    );
    await userEvent.type(
      await page.findByRole("searchbox", { name: "Filter the log" }),
      "Looker",
    );
  },
};

/** As a job seeker, I want a long run to fit my screen: its summary and 24 steps on the side, the log of the step chosen beside them, each scrolling on its own, and the graph one tab away. */
export const ALongRun: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi({ detail: LONG_RUN, step: { steps: LONG_LOG } });
  },
  render: () => <AppAt path={`/activity/runs/${LONG_RUN_ID}`} />,
};

/** As a job seeker, I want the workflow's graph of a run one click away from its log. */
export const ALongRunsGraph: Story = {
  ...ALongRun,
  name: "A long run's graph",
  play: async ({ canvasElement }) => {
    const page = within(canvasElement);
    await userEvent.click(
      await page.findByRole("tab", { name: "Workflow graph" }),
    );
  },
};

/** As a job seeker, I want a run's long failure reason to scroll in its own card, so that the steps and the log keep their room. */
export const ALongRunsLongReason: Story = {
  name: "A long run's long reason",
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi({
      detail: {
        ...LONG_RUN,
        status: "failure",
        reason: Array.from(
          { length: 12 },
          (_, index) =>
            `Example Board ${String(index + 1)}: the site showed a security check the assistant could not pass, so its search pages were not read.`,
        ).join(" "),
      },
      step: { steps: LONG_LOG },
    });
  },
  render: () => <AppAt path={`/activity/runs/${LONG_RUN_ID}`} />,
};

/** As a job seeker, I want a private run's log to name each step without its content, so that my documents never show in a log. */
export const APrivateRun: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi({ step: { steps: PRIVATE_STEPS } });
  },
  render: () => <AppAt path={`/activity/runs/${PRIVATE_RUN_ID}`} />,
};

/** As a job seeker, I want a search on two websites side by side to show both, and which one's log I read, so that I can tell them apart. */
export const TwoWebsitesSideBySide: Story = {
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi({ step: { steps: WEBSITE_STEPS } });
  },
  render: () => (
    <AppAt
      path={`/activity/runs/${SEARCH_RUN_ID}?step=${WEBSITE_STEP_IDS[1]}`}
    />
  ),
};

/** As a job seeker, I want the Activity tab to show how many of my workflow runs are under way, so that I see the app at work from any page. Nothing shows when none is. */
export const RunsUnderWayOnTheTab: Story = {
  name: "Runs under way, counted on the tab",
  beforeEach: () => {
    fakeSession(member);
    fakeActivityApi();
    server.use(
      http.get("*/api/activity/count", () =>
        HttpResponse.json({ under_way: 3 }),
      ),
    );
  },
};

/** As a job seeker on my phone, I want the count of runs under way on the Activity tab of the bottom bar too. */
export const RunsUnderWayOnAPhone: Story = {
  ...RunsUnderWayOnTheTab,
  name: "Runs under way, on a phone",
  globals: { viewport: { value: "mobile2", isRotated: false } },
};

/** As a job seeker on my phone, I want the activity readable at my screen's width, so that I can follow a run away from my desk. */
export const OnAPhone: Story = {
  ...AllWorkflows,
  globals: { viewport: { value: "mobile2", isRotated: false } },
};

/** As a job seeker on my phone, I want a run under way readable too, its graph panned in its frame. */
export const ARunOnAPhone: Story = {
  ...ARunUnderWay,
  globals: { viewport: { value: "mobile2", isRotated: false } },
};

/** As a job seeker who reads at night, I want the run page in the dark theme. */
export const ARunInTheDark: Story = {
  ...ARunUnderWay,
  globals: { theme: "Dark" },
};
