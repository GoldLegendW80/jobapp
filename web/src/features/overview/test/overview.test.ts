import { describe, expect, it } from "vitest";

import type { WorkflowRun } from "@/features/agents/api/activity-api";
import {
  overviewApplications,
  overviewQueue,
  overviewRuns,
  overviewSweeps,
} from "@/design-system/fixtures/overview";
import { queueItem } from "@/test/apply-queue";
import { makeJob } from "@/test/jobs";
import { makeSearch } from "@/test/searches";

import { nextSearch, scheduledRuns } from "../helpers/next-search";
import {
  answerWord,
  bestByBlend,
  failedRuns,
  FAILED_WITHIN_MS,
  jobsLink,
  needsPerson,
  ofToday,
  OPEN_FILTERS,
  peak,
  searchBars,
  sentToday,
  stateWords,
  underWay,
  waitingSinceToday,
} from "../helpers/overview";

// Noon where the tests run: the fixtures' hours of "today" stay on the same day in any time zone.
const NOW = new Date(2026, 10, 30, 12).getTime();

describe("the Overview's lists", () => {
  it("opens the open postings, best match first, and keeps the other filters out", () => {
    expect(jobsLink(OPEN_FILTERS)).toBe(
      "/jobs?status=found&status=shortlisted&status=cv_ready&status=staged&application=none&sort=fit",
    );
    const today = ofToday(OPEN_FILTERS, new Date(NOW));
    expect(today.foundFrom).toBe(today.foundTo);
    expect(today.statuses).toEqual(OPEN_FILTERS.statuses);
  });
});

describe("the searches' bars", () => {
  it("shows the six newest searches that ended, oldest first, found and of which new", () => {
    const running = {
      ...overviewSweeps(NOW)[0]!,
      id: "running",
      finished_at: null,
    };
    const bars = searchBars([running, ...overviewSweeps(NOW)]);
    expect(bars).toHaveLength(6);
    expect(bars.map((bar) => bar.id)).not.toContain("running");
    expect(bars.at(-1)).toMatchObject({ value: 96, part: 41 });
    expect(bars[0]).toMatchObject({ value: 88, part: 35 });
    expect(peak(bars)).toBe(3);
    expect(peak([])).toBeUndefined();
  });

  it("never draws fewer found than new, for a row whose websites counted nothing", () => {
    const sweep = { ...overviewSweeps(NOW)[0]!, sources: [], seen: 2, new: 5 };
    expect(searchBars([sweep])[0]).toMatchObject({ value: 5, part: 5 });
  });
});

describe("the best matches", () => {
  it("ranks by the score shown, the blend or else the fit, and drops the unscored", () => {
    const best = bestByBlend([
      makeJob(1, { fit: 95, blend: null }),
      makeJob(2, { fit: 80, blend: 90 }),
      makeJob(3, { fit: null, blend: null }),
      makeJob(4, { fit: 85, blend: 70 }),
      makeJob(5, { fit: 99, blend: null }),
    ]);
    expect(best.map((job) => job.fit)).toEqual([99, 95, 80, 85]);
  });

  it("shows five at most", () => {
    const many = Array.from({ length: 9 }, (_, i) =>
      makeJob(i + 1, { fit: 60 + i, blend: 50 + i }),
    );
    expect(bestByBlend(many)).toHaveLength(5);
  });
});

describe("where an application stands", () => {
  it("names the person's turn and its button", () => {
    const [review, signIn, unknown] = overviewQueue(NOW);
    expect(stateWords(review!)).toEqual({
      label: "Ready to approve",
      tone: "warning",
    });
    expect(answerWord(review!)).toBe("Review");
    expect(stateWords(signIn!).label).toBe("Sign in");
    expect(answerWord(signIn!)).toBe("Sign in");
    expect(stateWords(unknown!).label).toBe("May have been sent");
    expect(answerWord(unknown!)).toBe("Check");
    // A36: a stop at a sign in nobody came to reads Resume, whatever the state.
    expect(answerWord(unknown!, true)).toBe("Resume");
    expect(answerWord(signIn!, true)).toBe("Resume");
    const rehearsal = queueItem(8, "ready", {
      rehearsal: true,
      mode: "full_auto",
    });
    expect(stateWords(rehearsal).label).toBe("Needs your answer");
    expect(answerWord(rehearsal)).toBe("Answer");
  });

  it("keeps Full auto's own decision and a wait for a sign in apart from what is under way", () => {
    const deciding = queueItem(9, "ready", { mode: "full_auto" });
    expect(needsPerson(deciding)).toBe(false);
    expect(stateWords(deciding).label).toBe("Checking");
    const line = queueItem(10, "queued", { needs: "browser_signin" });
    expect(needsPerson(line)).toBe(true);
    expect(
      underWay(overviewQueue(NOW)).map((item) => stateWords(item).label),
    ).toEqual([
      "Writing documents",
      "Filling the form",
      "Sending",
      "Place 2 in line",
    ]);
  });

  it("reads a state it does not know as under way, never as the person's turn", () => {
    expect(stateWords(queueItem(11, "brand_new_state"))).toEqual({
      label: "Under way",
      tone: "info",
    });
  });
});

describe("today's changes", () => {
  it("counts what was sent today and what started waiting today, on the given clock", () => {
    const now = new Date(NOW);
    expect(sentToday(overviewApplications(NOW), now)).toBe(2);
    expect(waitingSinceToday(overviewQueue(NOW), now)).toBe(1);
    expect(
      sentToday(overviewApplications(NOW), new Date(NOW + 3 * 86_400_000)),
    ).toBe(0);
  });
});

describe("the Applications sent figure's change", () => {
  const now = new Date(NOW);
  const [first, second] = overviewApplications(NOW);

  it("counts postings, as the figure's total does: two sends to one posting are one", () => {
    const again = { ...second!, posting_id: first!.posting_id };
    expect(sentToday([first!, again], now)).toBe(1);
  });

  it("counts a posting by its newest application only", () => {
    const retry = { ...first!, id: "retry", state: "failed" };
    const older = { ...second!, posting_id: first!.posting_id };
    expect(sentToday([retry, older], now)).toBe(0);
  });
});

describe("the failed runs", () => {
  const run = (
    id: string,
    status: WorkflowRun["status"],
    hours: number,
    words = "Main search",
  ) => ({
    ...overviewRuns(NOW)[0]!,
    id,
    status,
    subject: { words, job_id: null },
    finished_at: new Date(NOW + hours * 3_600_000).toISOString(),
  });

  it("lists a recent failure, newest first", () => {
    expect(failedRuns(overviewRuns(NOW), NOW).map((r) => r.id)).toEqual([
      overviewRuns(NOW)[0]!.id,
    ]);
  });

  it("drops a failure a later run of the same work made good, and one too old", () => {
    const runs = [
      run("later-ok", "success", -1),
      run("fixed", "failure", -2),
      run("other", "failure", -3, "Remote roles"),
      run(
        "old",
        "failure",
        -(FAILED_WITHIN_MS / 3_600_000) - 1,
        "Remote roles",
      ),
    ];
    expect(failedRuns(runs, NOW).map((r) => r.id)).toEqual(["other"]);
  });

  it("keeps a failure when only an older run of the same work succeeded", () => {
    const runs = [run("failed", "failure", -1), run("before", "success", -5)];
    expect(failedRuns(runs, NOW).map((r) => r.id)).toEqual(["failed"]);
  });
});

describe("the next search", () => {
  it("is the earliest next run of the searches that run, a paused one left out", () => {
    const at = (hours: number) =>
      new Date(NOW + hours * 3_600_000).toISOString();
    const on = {
      enabled: true,
      active: true,
      days: ["monday"],
      times: ["09:30"],
      timezone: "Europe/Paris",
    };
    const searches = [
      makeSearch(
        "main",
        "Main search",
        {},
        { schedule: { ...on, next_run: at(30) } },
      ),
      makeSearch("a", "Soon", {}, { schedule: { ...on, next_run: at(2) } }),
      makeSearch(
        "b",
        "Paused",
        {},
        { schedule: { ...on, active: false, next_run: at(1) } },
      ),
    ];
    expect(scheduledRuns(searches).map((r) => r.search.name)).toEqual([
      "Soon",
      "Main search",
    ]);
    expect(nextSearch(searches)?.name).toBe("Soon");
    expect(nextSearch([])).toBeNull();
  });
});
