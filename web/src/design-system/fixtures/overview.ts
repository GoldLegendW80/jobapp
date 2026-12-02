/** Invented data for the Overview's stories and tests: believable, never a real company or person. */
import { delay, http, HttpResponse } from "msw";

import type { WorkflowRun } from "@/features/agents/api/activity-api";
import type { Application, Question } from "@/features/apply/api/apply-api";
import { chatWith, SIGNIN_ASK } from "@/design-system/fixtures/agent-wait";
import type { QueueItem } from "@/features/apply/api/queue-api";
import type { JobListItem } from "@/features/jobs/api/jobs-api";
import type { SavedSearch } from "@/features/jobs/api/searches-api";
import type { Sweep } from "@/features/jobs/api/sweeps-api";
import { fakeApplication } from "@/test/apply";
import { queueItem } from "@/test/apply-queue";
import { emptyJobsPage, emptySweeps } from "@/test/handlers";
import { makeJob } from "@/test/jobs";
import { makeSearch } from "@/test/searches";
import { server } from "@/test/server";

const HOUR = 60 * 60 * 1000;
/** 08:30 UTC, `days` after the day of `now`: a scheduled run's time. */
const morning = (now: number, days: number) => {
  const day = new Date(now + days * 24 * HOUR);
  day.setUTCHours(8, 30, 0, 0);
  return day.toISOString();
};
const at = (now: number, hours: number) =>
  new Date(now + hours * HOUR).toISOString();

/** The open postings with the best fit, as the Jobs list's first page holds them. */
export function overviewMatches(): JobListItem[] {
  const rows: Partial<JobListItem>[] = [
    {
      title: "Robotics software engineer",
      company: "Example Robotics",
      location: "Lyon, France",
      fit: 94,
      blend: 89,
    },
    {
      title: "Controls engineer, mobile robots",
      company: "Atelier Brume",
      location: "Grenoble, France",
      fit: 91,
      blend: 84,
    },
    {
      title: "Embedded software engineer",
      company: "Lumen Freight",
      location: "Remote, France",
      fit: 90,
      blend: 78,
    },
    {
      title: "Perception engineer",
      company: "Orpheo Maps",
      location: "Paris, France",
      fit: 88,
      blend: 86,
    },
    {
      title: "Motion planning engineer",
      company: "Kestrel Health",
      location: "Lyon, France",
      fit: 85,
      blend: null,
    },
    {
      title: "Field robotics technician",
      company: "Verre et Cie",
      location: "Nantes, France",
      fit: 80,
      blend: 70,
    },
  ];
  return rows.map((row, index) =>
    makeJob(index + 1, {
      status: "found",
      url: `https://careers.example.org/${String(index + 1)}`,
      ...row,
    }),
  );
}

/** The person's last searches, newest first, each with what its websites found. */
export function overviewSweeps(now: number): Sweep[] {
  const runs: [number, number, string | null][] = [
    [-2, 41, "main"],
    [-26, 18, null],
    [-50, 63, "main"],
    [-74, 9, "main"],
    [-98, 27, null],
    [-122, 35, "main"],
    [-146, 12, "main"],
  ];
  const found = [96, 44, 138, 51, 70, 88, 40];
  return runs.map(([hours, fresh, search], index) => ({
    id: `00000000-0000-4000-b000-${String(index + 1).padStart(12, "0")}`,
    trigger: "schedule",
    status: "done",
    started_at: at(now, hours),
    finished_at: at(now, hours + 0.2),
    error: null,
    boards_total: 0,
    boards_done: 0,
    boards_ok: 0,
    boards_failed: [],
    current_board: null,
    seen: 0,
    matched: 0,
    new: fresh,
    duplicates: 0,
    skipped_by_rule: 0,
    duration: 700,
    sources: [
      {
        kind: "website",
        query: "",
        location: null,
        host: "jobs.example.org",
        result_pages: 3,
        found: found[index] ?? fresh,
        new: fresh,
        skipped_by_rule: 0,
        items_skipped: 0,
        error: null,
      },
    ],
    search:
      search === "main"
        ? { id: "main", name: "Main search" }
        : { id: REMOTE.id, name: REMOTE.name },
  }));
}

const REMOTE = makeSearch(
  "00000000-0000-4000-8000-000000000011",
  "Remote roles in Europe",
);

/** The main search on weekday mornings, and a saved one on Mondays, each with its next run. */
export function overviewSearches(now: number): SavedSearch[] {
  const schedule = {
    enabled: true,
    times: ["09:30"],
    timezone: "Europe/Paris",
    active: true,
  };
  return [
    makeSearch(
      "main",
      "Main search",
      {},
      {
        schedule: {
          ...schedule,
          days: ["monday", "tuesday", "wednesday", "thursday", "friday"],
          next_run: morning(now, 1),
        },
      },
    ),
    {
      ...REMOTE,
      schedule: { ...schedule, days: ["monday"], next_run: morning(now, 3) },
    },
  ];
}

/** Three applications waiting for the person, then four the app works on. */
export function overviewQueue(now: number): QueueItem[] {
  return [
    queueItem(1, "ready", {
      title: "Robotics software engineer",
      company: "Pollen Robotics Lab",
      created_at: at(now, -1),
    }),
    queueItem(2, "needs_person", {
      title: "Controls engineer",
      company: "Ferrovia Nord",
      needs: "signin",
      mode: "direct",
      created_at: at(now, -30),
    }),
    queueItem(3, "submit_unknown", {
      title: "Embedded engineer",
      company: "Maison Tilleul",
      created_at: at(now, -50),
    }),
    queueItem(4, "queued", {
      title: "Perception engineer",
      company: "Orpheo Maps",
      needs: "documents:cv",
      mode: "direct",
    }),
    queueItem(5, "filling", {
      title: "Firmware engineer",
      company: "Lumen Freight",
      mode: "direct",
    }),
    queueItem(6, "held", {
      title: "Robot fleet engineer",
      company: "Atelier Brume",
      mode: "full_auto",
      hold_until: at(now, 0.1),
    }),
    queueItem(7, "queued", {
      title: "Simulation engineer",
      company: "Kestrel Health",
      mode: "review",
      place: 2,
      needs: "browser_line",
    }),
  ];
}

/** Two applications the sites took today, one yesterday. */
export function overviewApplications(now: number): Application[] {
  return [0, 1, 2].map((index) =>
    fakeApplication("submitted", {
      id: `00000000-0000-4000-c000-${String(index + 1).padStart(12, "0")}`,
      posting_id: `00000000-0000-4000-9000-${String(index + 40).padStart(12, "0")}`,
      submitted_at: at(now, index === 2 ? -30 : -index - 0.5),
    }),
  );
}

/** A job search that failed this morning, and one that went well the day before. */
export function overviewRuns(now: number): WorkflowRun[] {
  const run = (
    id: string,
    status: WorkflowRun["status"],
    hours: number,
  ): WorkflowRun => ({
    id,
    workflow: "job_search",
    workflow_title: "Job search",
    trigger: { kind: "recorded", words: "Its schedule", node: null },
    subject: { words: "Remote roles in Europe", job_id: null },
    status,
    created_at: at(now, hours),
    started_at: at(now, hours),
    finished_at: at(now, hours + 0.1),
    duration_s: 360,
    agent_runs: 3,
  });
  return [
    run("00000000-0000-4000-d000-000000000001", "failure", -3),
    run("00000000-0000-4000-d000-000000000002", "success", -27),
  ];
}

/** The Overview's figures: every posting, those open to apply, those sent, and today's share. */
export const OVERVIEW_COUNTS = {
  postings: 486,
  postingsToday: 23,
  open: 212,
  openToday: 9,
  sent: 14,
};

/** Which of the counts a GET /api/jobs asks for. */
function countOf(params: URLSearchParams): number {
  const today = params.has("found_from");
  if (params.getAll("application").includes("sent"))
    return OVERVIEW_COUNTS.sent;
  if (params.getAll("application").includes("none"))
    return today ? OVERVIEW_COUNTS.openToday : OVERVIEW_COUNTS.open;
  return today ? OVERVIEW_COUNTS.postingsToday : OVERVIEW_COUNTS.postings;
}

/**
 * A36: two applications that stopped because nobody came to a sign in or an account page, one
 * before any send button and one after, with the detail the Overview reads for each.
 */
export function overviewStopped(now: number) {
  const before = queueItem(11, "needs_person", {
    title: "Hardware engineer",
    company: "Chantier Ouest",
    needs: "agent_asked",
    mode: "direct",
    created_at: at(now, -20),
  });
  const after = queueItem(12, "submit_unknown", {
    title: "Systems engineer",
    company: "Atelier Brume",
    error_code: "person_late",
    send_case: "may_have_sent",
    mode: "direct",
    created_at: at(now, -40),
  });
  const items = [before, after];
  const ask = (kind: string, afterSend: boolean): Question => ({
    ...SIGNIN_ASK,
    kind,
    live: false,
    after_send: afterSend,
  });
  const details = {
    [before.id]: {
      question: ask("account", false),
      chat: chatWith(ask("account", false), "person_late"),
    },
    [after.id]: {
      agent: true,
      question: ask("signin", true),
      chat: chatWith(ask("signin", true), "person_late"),
    },
  };
  return { items, details };
}

/**
 * Everything the Overview reads, as a person a few weeks into the search sees it; with `stopped`,
 * the applications that stopped at a sign in come first, and the detail each one is read from;
 * `extra` items come last (A37).
 */
export function fakeOverview(
  now = Date.now(),
  stopped = false,
  extra: QueueItem[] = [],
) {
  const wall = overviewStopped(now);
  const queue = [
    ...(stopped
      ? [...wall.items, ...overviewQueue(now).slice(0, 2)]
      : overviewQueue(now)),
    ...extra,
  ];
  server.use(
    http.get("*/api/applications/:id", ({ params }) => {
      const id = String(params.id);
      const item = queue.find((one) => one.id === id);
      return item
        ? HttpResponse.json({
            ...item,
            events: [],
            now: new Date(now).toISOString(),
            ...(wall.details as Record<string, object>)[id],
          })
        : HttpResponse.json(
            { detail: "No such application." },
            { status: 404 },
          );
    }),
    http.get("*/api/jobs", ({ request }) => {
      const params = new URL(request.url).searchParams;
      const total = countOf(params);
      const items = params.get("limit") === "1" ? [] : overviewMatches();
      return HttpResponse.json({ ...emptyJobsPage, items, total });
    }),
    http.get("*/api/jobs/sweeps", () =>
      HttpResponse.json({
        items: overviewSweeps(now),
        schedule: {
          ...emptySweeps.schedule,
          ...overviewSearches(now)[0]?.schedule,
        },
      }),
    ),
    http.get("*/api/jobs/searches", () =>
      HttpResponse.json({
        items: overviewSearches(now),
        running_sweep_id: null,
      }),
    ),
    http.get("*/api/apply/queue", () =>
      HttpResponse.json({
        items: queue,
        waiting_on_you: 3 + extra.length,
        now: new Date(now).toISOString(),
      }),
    ),
    http.get("*/api/apply/queue/count", () =>
      HttpResponse.json({ waiting_on_you: 3, needs_you: 1 }),
    ),
    http.get("*/api/applications", () =>
      HttpResponse.json({ items: overviewApplications(now) }),
    ),
    http.get("*/api/activity/runs", () =>
      HttpResponse.json({ items: overviewRuns(now) }),
    ),
  );
}

/** A new account: nothing found, nothing scheduled, no application, no run (the default fakes). */
export function fakeEmptyOverview() {
  server.use(
    http.get("*/api/apply/queue", () =>
      HttpResponse.json({ items: [], waiting_on_you: 0 }),
    ),
  );
}

/** Every read the Overview makes waits, as on a slow network. */
export function fakeSlowOverview() {
  const wait = async () => {
    await delay("infinite");
    return HttpResponse.json({});
  };
  server.use(
    ...[
      "jobs",
      "jobs/sweeps",
      "jobs/searches",
      "apply/queue",
      "apply/queue/count",
      "applications",
      "activity/runs",
    ].map((path) => http.get(`*/api/${path}`, wait)),
  );
}

/** Every read the Overview makes fails, as when the api is down. */
export function fakeOverviewDown() {
  const down = () =>
    HttpResponse.json(
      { detail: "The service is unavailable." },
      { status: 503 },
    );
  server.use(
    ...[
      "jobs",
      "jobs/sweeps",
      "jobs/searches",
      "apply/queue",
      "apply/queue/count",
      "applications",
      "activity/runs",
    ].map((path) => http.get(`*/api/${path}`, down)),
  );
}
