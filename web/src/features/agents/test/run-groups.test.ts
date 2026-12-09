import { describe, expect, it } from "vitest";

import { flowStatuses } from "../api/activity-api";
import { groupRuns, RUN_GROUP_OF } from "../helpers/activity";

describe("groupRuns", () => {
  it("puts a failure and a problem first, work going on next, the rest under Ended", () => {
    const runs = [
      { id: "a", status: "success" },
      { id: "b", status: "failure" },
      { id: "c", status: "running" },
      { id: "d", status: "partial" },
      { id: "e", status: "cancelled" },
      { id: "f", status: "waiting" },
      { id: "g", status: "skipped" },
      { id: "h", status: "queued" },
    ] as const;
    const groups = groupRuns(runs);
    expect(groups.attention.map((run) => run.id)).toEqual(["b", "d"]);
    expect(groups.active.map((run) => run.id)).toEqual(["c", "f", "h"]);
    expect(groups.ended.map((run) => run.id)).toEqual(["a", "e", "g"]);
  });

  it("places every status the api may send", () => {
    for (const status of flowStatuses) {
      expect(RUN_GROUP_OF[status]).toBeDefined();
    }
  });
});
