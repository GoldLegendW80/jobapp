import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";

import { fakeQueue, queueItem } from "@/test/apply-queue";
import { fakeSession, member } from "@/test/auth";
import { makeDetail } from "@/test/jobs";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";

import { RELAUNCH_LIMIT } from "../api/relaunch-api";
import {
  BATCH_SAYS,
  batchLine,
  defaultMode,
  isRelaunchable,
  LIMIT_LINE,
  MODES,
  selectAll,
  summaryLine,
  UNKNOWN_LINE,
} from "../helpers/relaunch-state";

const PATH = "/applications";
/** A separator dash: an em dash, an en dash, or a hyphen between spaces. */
const SEPARATOR = /[–—]| - /;

type Item = ReturnType<typeof queueItem>;

/** The person's newest applications as `GET /api/applications` answers, and their postings. */
function fakeRecent(items: Item[]) {
  server.use(
    http.get("*/api/applications", () => HttpResponse.json({ items })),
    http.get("*/api/jobs/:id", ({ params }) => {
      const found = items.find((one) => one.posting_id === params.id);
      if (!found) return undefined;
      return HttpResponse.json(
        makeDetail({
          id: found.posting_id,
          title: found.title,
          company: found.company,
        }),
      );
    }),
  );
}

/** An answer held until the test opens it. */
function held() {
  let open = () => {};
  const opened = new Promise<void>((resolve) => {
    open = resolve;
  });
  return { opened, open };
}

/**
 * POST /api/applications/relaunch: each call's body; the first id refused as under way; the
 * answer waits for `answer` when one is given.
 */
function fakeRelaunch(refuseFirst = false, answer?: Promise<void>) {
  const calls: { application_ids: string[]; mode: string }[] = [];
  server.use(
    http.post("*/api/applications/relaunch", async ({ request }) => {
      const body = (await request.json()) as (typeof calls)[number];
      calls.push(body);
      await answer;
      const results = body.application_ids.map((id, index) =>
        refuseFirst && index === 0
          ? {
              application_id: id,
              started: false,
              code: "in_flight",
              detail: "An application to this posting is already under way.",
            }
          : {
              application_id: id,
              started: true,
              how: "new",
              started_id: `new-${id}`,
              mode: body.mode,
              state: "queued",
            },
      );
      const started = results.filter((one) => one.started).length;
      return HttpResponse.json({
        results,
        started,
        refused: results.length - started,
      });
    }),
  );
  return calls;
}

const settingsWith = (ticked: boolean) => ({
  mode_after_like: "review",
  full_auto_available: true,
  paused: false,
  min_fit: 80,
  min_fit_chosen: true,
  safety_ceiling: 30,
  company_days: 30,
  show_postings_from: null,
  write_documents_from: null,
  full_auto_since: null,
  review_before_send: ticked,
});

function reviewBox(ticked: boolean) {
  server.use(
    http.get("*/api/apply/settings", () =>
      HttpResponse.json(settingsWith(ticked)),
    ),
  );
}

/** The Application settings, answered once `answer` opens: unread first, then `outcome`. */
function heldSettings(answer: Promise<void>, outcome: () => "fail" | boolean) {
  server.use(
    http.get("*/api/apply/settings", async () => {
      await answer;
      const now = outcome();
      return now === "fail"
        ? HttpResponse.json({ detail: "Busy." }, { status: 503 })
        : HttpResponse.json(settingsWith(now));
    }),
  );
}

/** Opens the confirmation for the failed application alone. */
async function confirmFailed() {
  await userEvent.click(await box("Data engineer"));
  await userEvent.click(
    screen.getByRole("button", { name: "Relaunch 1 application" }),
  );
  return screen.findByRole("alertdialog");
}

const failed = queueItem(11, "failed", {
  title: "Data engineer",
  company: "Lumen Freight",
  error_code: "agent_failed",
});
const blocked = queueItem(12, "blocked", {
  title: "Analytics engineer",
  company: "Kestrel Health",
  error_code: "documents_not_written",
});
const cancelled = queueItem(13, "cancelled", {
  title: "Platform engineer",
  company: "Orpheo Maps",
  error_code: "cancelled_by_person",
});
const sent = queueItem(14, "submitted", {
  title: "BI developer",
  submitted_at: "2026-12-04T15:00:00Z",
});
const closed = queueItem(15, "posting_closed", { title: "Product analyst" });
const unknown = queueItem(16, "submit_unknown", {
  title: "Machine learning engineer",
  company: "Atelier Brume",
  mode: "direct",
});

function page(review?: boolean) {
  fakeQueue([unknown]);
  fakeRecent([unknown, failed, blocked, cancelled, sent, closed]);
  // After the queue's own settings, which leave the box unticked.
  if (review !== undefined) reviewBox(review);
  renderApp(PATH);
}

const box = (title: string) =>
  screen.findByRole("checkbox", { name: `Select ${title} to relaunch` });

beforeEach(() => {
  fakeSession(member);
});

describe("the words and rules of a relaunch", () => {
  it("offers only the owner's states", () => {
    for (const state of ["failed", "blocked", "cancelled", "submit_unknown"])
      expect(isRelaunchable(state)).toBe(true);
    for (const state of [
      "submitted",
      "posting_closed",
      "rehearsed",
      "refused_by_site",
      "queued",
      "filling",
      "ready",
      "approved",
      "held",
      "needs_person",
      "submitting",
    ])
      expect(isRelaunchable(state)).toBe(false);
  });

  it("selects all up to the bound of one click and says it stopped", () => {
    const ids = Array.from(
      { length: RELAUNCH_LIMIT + 3 },
      (_, i) => `id-${String(i)}`,
    );
    const some = selectAll(new Set(["id-0"]), ids.slice(0, 4));
    expect([...some.next]).toEqual(["id-0", "id-1", "id-2", "id-3"]);
    expect(some.cut).toBe(false);
    const all = selectAll(new Set(), ids);
    expect(all.next.size).toBe(RELAUNCH_LIMIT);
    expect(all.cut).toBe(true);
  });

  it("offers no mode while the Application settings are unread", () => {
    expect(defaultMode(undefined)).toBeNull();
    expect(defaultMode(false)).toBe("direct");
    expect(defaultMode(true)).toBe("review");
  });

  it("says how long a large batch may take, and nothing for a small one", () => {
    expect(batchLine(BATCH_SAYS - 1)).toBeNull();
    expect(batchLine(BATCH_SAYS)).toMatch(
      /^These 5 may take about 25 minutes:/,
    );
    expect(batchLine(24)).toMatch(/^These 24 may take about 2 hours:/);
    const words = [
      batchLine(RELAUNCH_LIMIT) ?? "",
      LIMIT_LINE,
      UNKNOWN_LINE,
      MODES.direct.does,
      MODES.review.does,
      summaryLine({ results: [], started: 2, refused: 1 }),
    ];
    for (const line of words) expect(line).not.toMatch(SEPARATOR);
    expect(summaryLine({ results: [], started: 2, refused: 1 })).toBe(
      "Relaunched 2 applications. 1 was not:",
    );
  });
});

describe("the Applications page's relaunch", () => {
  it("puts a box only on what can be relaunched, and Failed shows failed and blocked", async () => {
    page();
    const ended = await screen.findByRole("region", { name: "Ended (5)" });
    await box("Data engineer");
    await box("Analytics engineer");
    await box("Platform engineer");
    await box("Machine learning engineer");
    expect(
      within(ended).queryByRole("checkbox", { name: /BI developer/ }),
    ).toBeNull();
    expect(
      within(ended).queryByRole("checkbox", { name: /Product analyst/ }),
    ).toBeNull();

    await userEvent.click(
      within(ended).getByRole("radio", { name: "Failed (2)" }),
    );
    const rows = within(ended).getByRole("list", {
      name: "Ended applications",
    });
    await waitFor(() => {
      expect(within(rows).getAllByRole("listitem")).toHaveLength(2);
    });
    expect(rows).toHaveTextContent("Data engineer");
    expect(rows).toHaveTextContent("Analytics engineer");
    expect(rows).not.toHaveTextContent("Platform engineer");
  });

  it("selects all of the visible view, counts it, and starts nothing before the confirmation", async () => {
    const calls = fakeRelaunch();
    page();
    const ended = await screen.findByRole("region", { name: "Ended (5)" });
    expect(
      screen.queryByRole("region", { name: "Selected applications" }),
    ).toBeNull();
    await userEvent.click(
      within(ended).getByRole("radio", { name: "Failed (2)" }),
    );
    await userEvent.click(
      within(ended).getByRole("button", { name: "Select all (2)" }),
    );

    const bar = screen.getByRole("region", { name: "Selected applications" });
    expect(bar).toHaveTextContent("2 applications selected");
    expect(await box("Data engineer")).toBeChecked();
    expect(await box("Analytics engineer")).toBeChecked();
    // Not in the Failed view, so not selected by its Select all.
    await userEvent.click(
      within(ended).getByRole("radio", { name: "All (5)" }),
    );
    expect(await box("Platform engineer")).not.toBeChecked();
    expect(bar).toHaveTextContent("2 applications selected");

    await userEvent.click(
      within(bar).getByRole("button", { name: "Relaunch 2 applications" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Cancel" }),
    );
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).toBeNull();
    });
    expect(calls).toEqual([]);
  });

  it("lists every application with its end, says the earlier send, and sends the ids and the mode chosen", async () => {
    const calls = fakeRelaunch(true);
    page();
    const ended = await screen.findByRole("region", { name: "Ended (5)" });
    await userEvent.click(
      within(ended).getByRole("button", { name: "Select all (3)" }),
    );
    await userEvent.click(await box("Machine learning engineer"));
    const bar = screen.getByRole("region", { name: "Selected applications" });
    expect(bar).toHaveTextContent("4 applications selected");
    await userEvent.click(
      within(bar).getByRole("button", { name: "Relaunch 4 applications" }),
    );

    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveAccessibleName("Relaunch 4 applications?");
    const listed = within(dialog).getByRole("list", {
      name: "Applications to relaunch",
    });
    const rows = within(listed).getAllByRole("listitem");
    expect(rows).toHaveLength(4);
    // The queue's one first, then the ended ones in the page's order, each with its end.
    expect(rows[0]).toHaveTextContent("Machine learning engineer");
    expect(rows[0]).toHaveTextContent("Atelier Brume");
    expect(rows[0]).toHaveTextContent("May have been sent");
    expect(rows[0]).toHaveTextContent(UNKNOWN_LINE);
    await waitFor(() => {
      expect(rows[1]).toHaveTextContent("Data engineer");
    });
    expect(rows[1]).toHaveTextContent("Lumen Freight");
    expect(rows[1]).toHaveTextContent("Failed");
    expect(rows[1]).not.toHaveTextContent(UNKNOWN_LINE);
    await waitFor(() => {
      expect(rows[2]).toHaveTextContent("Analytics engineer");
    });
    expect(rows[2]).toHaveTextContent("Not sent");
    await waitFor(() => {
      expect(rows[3]).toHaveTextContent("Platform engineer");
    });
    expect(rows[3]).toHaveTextContent("Cancelled");
    expect(dialog).not.toHaveTextContent(SEPARATOR);

    // The person's Application settings first: the review box unticked, One click Apply.
    const oneClick = within(dialog).getByRole("radio", {
      name: /One click Apply/,
    });
    expect(oneClick).toBeChecked();
    await userEvent.click(
      within(dialog).getByRole("radio", { name: /Review first/ }),
    );
    expect(calls).toEqual([]);
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Relaunch 4" }),
    );

    await waitFor(() => {
      expect(calls).toHaveLength(1);
    });
    expect(calls[0]).toEqual({
      application_ids: [unknown.id, failed.id, blocked.id, cancelled.id],
      mode: "review",
    });
    const status = await within(dialog).findByRole("status");
    expect(status).toHaveTextContent("Relaunched 3 applications. 1 was not:");
    expect(status).toHaveTextContent(
      "Machine learning engineer, Atelier Brume: An application to this posting is already under way.",
    );
    // The selection is cleared once the click is answered.
    expect(
      screen.queryByRole("region", { name: "Selected applications" }),
    ).toBeNull();
  });

  it("offers Review first first when the person's review box is ticked, and no mode for retries alone", async () => {
    fakeRelaunch();
    page(true);
    await userEvent.click(await box("Data engineer"));
    await userEvent.click(
      screen.getByRole("button", { name: "Relaunch 1 application" }),
    );
    let dialog = await screen.findByRole("alertdialog");
    await waitFor(() => {
      expect(
        within(dialog).getByRole("radio", { name: /Review first/ }),
      ).toBeChecked();
    });
    expect(within(dialog).queryByText(/may take about/)).toBeNull();
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Cancel" }),
    );
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).toBeNull();
    });

    await userEvent.click(await box("Data engineer"));
    await userEvent.click(await box("Machine learning engineer"));
    await userEvent.click(
      screen.getByRole("button", { name: "Relaunch 1 application" }),
    );
    dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).queryByRole("radio")).toBeNull();
    expect(dialog).toHaveTextContent(UNKNOWN_LINE);
  });

  it("waits to relaunch until every posting listed is named, and a failed read says so with Read it again", async () => {
    const calls = fakeRelaunch();
    fakeQueue([]);
    fakeRecent([failed, blocked]);
    const answer = held();
    let outcome: "fail" | "read" = "fail";
    server.use(
      http.get(`*/api/jobs/${failed.posting_id}`, async () => {
        await answer.opened;
        return outcome === "fail"
          ? HttpResponse.json({ detail: "Busy." }, { status: 503 })
          : HttpResponse.json(
              makeDetail({
                id: failed.posting_id,
                title: failed.title,
                company: failed.company,
              }),
            );
      }),
    );
    renderApp(PATH);
    const ended = await screen.findByRole("region", { name: "Ended (2)" });
    await userEvent.click(
      within(ended).getByRole("button", { name: "Select all (2)" }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Relaunch 2 applications" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    const rows = within(
      within(dialog).getByRole("list", { name: "Applications to relaunch" }),
    ).getAllByRole("listitem");
    const [first] = rows;
    if (!first) throw new Error("no row listed");
    const relaunch = within(dialog).getByRole("button", { name: "Relaunch 2" });

    // Its read pending: the button waits, though the other posting is named.
    expect(rows[0]).toHaveTextContent("Reading the posting");
    await waitFor(() => {
      expect(rows[1]).toHaveTextContent("Analytics engineer");
    });
    expect(
      within(dialog).getByRole("radio", { name: /One click Apply/ }),
    ).toBeChecked();
    expect(relaunch).toBeDisabled();
    expect(dialog).toHaveTextContent(
      "Relaunch 2 waits until every posting above is named.",
    );

    // Its read failed: said as such, never as a posting gone, and the button still waits.
    answer.open();
    await within(first).findByText("This posting could not be read");
    expect(dialog).not.toHaveTextContent(/no longer in your list/);
    expect(relaunch).toBeDisabled();
    await userEvent.click(relaunch);
    expect(calls).toEqual([]);

    outcome = "read";
    await userEvent.click(
      within(first).getByRole("button", { name: "Read it again" }),
    );
    await waitFor(() => {
      expect(rows[0]).toHaveTextContent("Data engineer");
    });
    expect(rows[0]).toHaveTextContent("Lumen Freight");
    expect(relaunch).toBeEnabled();
    await userEvent.click(relaunch);
    await waitFor(() => {
      expect(calls).toEqual([
        { application_ids: [failed.id, blocked.id], mode: "direct" },
      ]);
    });
  });

  it("names in the confirmation the postings Select all picked beyond Show more", async () => {
    const many = Array.from({ length: 12 }, (_, index) =>
      queueItem(40 + index, "failed", {
        title: `Robotics Engineer ${String(index)}`,
      }),
    );
    fakeRelaunch();
    fakeQueue([]);
    fakeRecent(many);
    renderApp(PATH);
    const ended = await screen.findByRole("region", { name: "Ended (12)" });
    // Ten rows shown: the two others are picked unseen and never read by their rows.
    expect(
      within(ended).getByRole("list", { name: "Ended applications" }),
    ).not.toHaveTextContent("Robotics Engineer 11");
    await userEvent.click(
      within(ended).getByRole("button", { name: "Select all (12)" }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Relaunch 12 applications" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    const rows = within(
      within(dialog).getByRole("list", { name: "Applications to relaunch" }),
    ).getAllByRole("listitem");
    expect(rows).toHaveLength(12);
    await waitFor(() => {
      expect(rows[11]).toHaveTextContent("Robotics Engineer 11");
    });
    expect(rows[11]).toHaveTextContent("Example Robotics");
    expect(
      within(dialog).getByRole("button", { name: "Relaunch 12" }),
    ).toBeEnabled();
  });

  it("chooses no mode while the Application settings are read, then the one they say", async () => {
    fakeRelaunch();
    fakeQueue([]);
    fakeRecent([failed]);
    const answer = held();
    heldSettings(answer.opened, () => true);
    renderApp(PATH);
    const dialog = await confirmFailed();
    await waitFor(() => {
      expect(dialog).toHaveTextContent("Data engineer");
    });
    expect(dialog).toHaveTextContent("Reading your Application settings.");
    for (const radio of within(dialog).getAllByRole("radio"))
      expect(radio).not.toBeChecked();
    expect(
      within(dialog).getByRole("button", { name: "Relaunch 1" }),
    ).toBeDisabled();

    answer.open();
    await waitFor(() => {
      expect(
        within(dialog).getByRole("radio", { name: /Review first/ }),
      ).toBeChecked();
    });
    expect(
      within(dialog).getByRole("radio", { name: /One click Apply/ }),
    ).not.toBeChecked();
    expect(
      within(dialog).getByRole("button", { name: "Relaunch 1" }),
    ).toBeEnabled();
  });

  it("chooses no mode when the Application settings could not be read, until they are read again", async () => {
    const calls = fakeRelaunch();
    fakeQueue([]);
    fakeRecent([failed]);
    let outcome: "fail" | boolean = "fail";
    heldSettings(Promise.resolve(), () => outcome);
    renderApp(PATH);
    const dialog = await confirmFailed();
    await within(dialog).findByText(
      /Your Application settings could not be read, so no mode is chosen./,
    );
    const relaunch = within(dialog).getByRole("button", { name: "Relaunch 1" });
    // The person's own choice does not stand in for settings the page does not know.
    await userEvent.click(
      within(dialog).getByRole("radio", { name: /One click Apply/ }),
    );
    expect(relaunch).toBeDisabled();
    await userEvent.click(relaunch);
    expect(calls).toEqual([]);

    outcome = false;
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Read them again" }),
    );
    await waitFor(() => {
      expect(relaunch).toBeEnabled();
    });
    expect(
      within(dialog).getByRole("radio", { name: /One click Apply/ }),
    ).toBeChecked();
  });

  it("stays open on Escape and an outside click while the relaunch is answered", async () => {
    const answer = held();
    const calls = fakeRelaunch(false, answer.opened);
    page();
    const dialog = await confirmFailed();
    const relaunch = within(dialog).getByRole("button", { name: "Relaunch 1" });
    await waitFor(() => {
      expect(relaunch).toBeEnabled();
    });
    await userEvent.click(relaunch);
    await waitFor(() => {
      expect(calls).toHaveLength(1);
    });

    await userEvent.keyboard("{Escape}");
    fireEvent.pointerDown(document.body);
    expect(screen.getByRole("alertdialog")).toBe(dialog);

    answer.open();
    const status = await within(dialog).findByRole("status");
    expect(status).toHaveTextContent("Relaunched 1 application.");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).toBeNull();
    });
  });
});
