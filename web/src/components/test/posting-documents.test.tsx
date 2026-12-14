import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { fakeSession, member } from "@/test/auth";
import {
  fakeCv,
  fakeDocumentOf,
  fakeDocuments,
  fakeVersion,
} from "@/test/documents";
import { fakeJobDetail, makeDetail } from "@/test/jobs";
import { fakeApplication, fakeApply } from "@/test/apply";
import { fakeProfile } from "@/test/profile";
import { waitForOnFakeClock } from "@/test/clock";
import { renderApp } from "@/test/render";
import { server } from "@/test/server";
import { crumb } from "@/test/breadcrumb";

import type { PostingDocument } from "@/features/documents/api/posting-documents-api";
import { POLL_MS } from "@/features/documents/helpers/labels";
import {
  cardState,
  isBusy,
  LETTER_FOLLOW_MS,
  postingPollInterval,
  shownWaitLinks,
} from "@/features/documents/helpers/posting-documents-state";

const JOB_ID = "00000000-0000-4000-9000-000000000001";
const PATH = `/jobs/${JOB_ID}`;

/** A separator dash: an em dash, an en dash, or a hyphen between spaces. */
const SEPARATOR = /[–—]| - /;

function postingDocument(
  kind: "cv" | "letter",
  overrides: Partial<PostingDocument> = {},
): PostingDocument {
  const base = fakeDocumentOf(fakeCv({ id: `${kind}-doc` }));
  return {
    ...base,
    scope: "posting",
    kind,
    posting_id: JOB_ID,
    base_document_id: kind === "cv" ? "cv-1" : null,
    name: null,
    sent: [],
    generation: null,
    ...overrides,
  };
}

interface Posted {
  path: string;
  body: unknown;
}

/** A fake of the posting's documents, the spend and the writes, in memory. */
function fakePosting(
  documents: PostingDocument[],
  options: { fit?: number; auto?: boolean; minFit?: number } = {},
) {
  fakeSession(member);
  fakeProfile();
  const api = fakeDocuments({ cvs: [fakeCv()] });
  // The job is served by reference, so a test can move its status between two reads.
  const job = makeDetail({
    id: JOB_ID,
    fit: options.fit ?? 80,
    status: "found",
  });
  const state = {
    documents,
    posted: [] as Posted[],
    reads: 0,
    api,
    job,
    detail: fakeJobDetail(job),
  };
  server.use(
    http.get("*/api/jobs/:id/documents", () => {
      state.reads += 1;
      return HttpResponse.json({ documents: state.documents });
    }),
    http.get("*/api/documents/spend", () =>
      HttpResponse.json({
        day: "2026-10-14",
        auto: options.auto ?? true,
        min_fit: options.minFit ?? 70,
        daily_ceiling: 100,
        written_today: 0,
        waiting: 0,
        postings_30_days: 0,
        to_write: 0,
        to_write_estimate: { tokens: { low: 0, high: 0 }, cost: null },
        priced: false,
        cost_note: "",
        today: { input: 0, output: 0, cost_usd: "0" },
        last_30_days: { input: 0, output: 0, cost_usd: "0" },
      }),
    ),
    http.post("*/api/jobs/:id/documents/write", async ({ request }) => {
      const body = (await request.json()) as { kinds: string[] };
      state.posted.push({ path: new URL(request.url).pathname, body });
      return HttpResponse.json(
        {
          generations: body.kinds.map((kind) => ({
            id: `g-${kind}`,
            kind,
            status: "queued",
            wait_reason: null,
          })),
        },
        { status: 202 },
      );
    }),
    http.post("*/api/documents/:id/fit", ({ request, params }) => {
      state.posted.push({ path: new URL(request.url).pathname, body: params });
      return HttpResponse.json(
        { id: "g-fit", status: "queued", wait_reason: null, error: null },
        { status: 202 },
      );
    }),
  );
  return state;
}

async function openSection() {
  const user = userEvent.setup();
  const app = renderApp(PATH);
  const heading = await screen.findByRole("heading", { name: "Documents" });
  const section = heading.closest("section") as HTMLElement;
  await waitFor(() => {
    expect(within(section).getAllByTestId("card-state")).toHaveLength(2);
  });
  return { user, section, ...app };
}

const ready = (kind: "cv" | "letter", extra: Partial<PostingDocument> = {}) =>
  postingDocument(kind, { latest: fakeVersion({ number: 2 }), ...extra });

beforeEach(() => {
  fakeSession(member);
});

describe("the Documents section of a posting", () => {
  it("shows both documents ready on one page, each with a page 1 preview, Open and Download PDF", async () => {
    fakePosting([ready("cv"), ready("letter")]);
    const { section } = await openSection();
    const cv = within(section).getByTestId("posting-cv");
    expect(within(cv).getByText("Ready, on one page")).toBeVisible();
    expect(
      within(cv).getByRole("img", { name: "Page 1 of the CV, version 2" }),
    ).toHaveAttribute(
      "src",
      expect.stringContaining("/api/documents/cv-doc/versions/2/page1.png"),
    );
    expect(
      within(cv).getByRole("link", { name: "Open the CV" }),
    ).toHaveAttribute("href", `/jobs/${JOB_ID}/documents/cv`);
    expect(
      within(cv).getByRole("link", { name: "Download PDF of the CV" }),
    ).toHaveAttribute(
      "href",
      expect.stringContaining("/api/documents/cv-doc/versions/2/pdf"),
    );
    const letter = within(section).getByTestId("posting-letter");
    expect(within(letter).getByText("Ready, on one page")).toBeVisible();
    expect(
      within(letter).getByRole("img", {
        name: "Page 1 of the letter, version 2",
      }),
    ).toBeVisible();
    expect(
      within(letter).getByRole("link", { name: "Open the letter" }),
    ).toBeVisible();
    // Label in name: the accessible name of the download starts with the words on the button.
    for (const download of within(section).getAllByRole("link", {
      name: /^Download PDF of the (CV|letter)$/,
    })) {
      expect(download).toHaveTextContent("Download PDF");
    }
    const names = [
      ...Array.from(section.querySelectorAll("[aria-label]"), (one) =>
        one.getAttribute("aria-label"),
      ),
      ...Array.from(section.querySelectorAll("img"), (one) => one.alt),
      ...Array.from(
        section.querySelectorAll(".sr-only"),
        (one) => one.textContent,
      ),
    ];
    expect(names.filter((name) => /\bcv\b/.test(name ?? ""))).toEqual([]);
    expect(within(letter).queryByText(/Based on/)).toBeNull();
    expect(within(cv).queryByRole("button", { name: "Write now" })).toBeNull();
    expect(section.textContent).not.toMatch(SEPARATOR);
  });

  it("says which base CV the CV came from, and writes it again from another one", async () => {
    const api = fakePosting([ready("cv"), ready("letter")]);
    const other = fakeCv({
      id: "cv-2",
      name: "Platform CV",
      is_default: false,
    });
    api.api.cvs.push(other);
    const { user, section } = await openSection();
    const cv = within(section).getByTestId("posting-cv");
    expect(cv).toHaveTextContent("Based on: My CV");
    expect(
      within(cv).queryByRole("button", { name: "Write it again from this CV" }),
    ).toBeNull();

    await user.selectOptions(within(cv).getByRole("combobox"), "cv-2");
    expect(cv).toHaveTextContent(
      "The letter is then written again from the new CV.",
    );
    await user.click(
      within(cv).getByRole("button", { name: "Write it again from this CV" }),
    );
    await waitFor(() => {
      expect(api.posted).toHaveLength(1);
    });
    // The letter follows the new CV, as the automatic chain writes it.
    expect(api.posted[0]?.body).toEqual({
      kinds: ["cv", "letter"],
      base_document_id: "cv-2",
    });
  });

  it("writes the letter again after the CV when the CV is tried again and a letter exists", async () => {
    const api = fakePosting([
      ready("cv", {
        generation: {
          status: "failed",
          wait_reason: null,
          error: "run_failed",
        },
      }),
      ready("letter"),
    ]);
    const { user, section } = await openSection();
    const cv = within(section).getByTestId("posting-cv");
    await user.click(within(cv).getByRole("button", { name: "Try again" }));
    await waitFor(() => {
      expect(api.posted).toHaveLength(1);
    });
    expect(api.posted[0]?.body).toEqual({ kinds: ["cv", "letter"] });
  });

  it("writes the CV and the letter in one click when neither exists", async () => {
    const api = fakePosting([], { fit: 80 });
    const { user, section } = await openSection();
    for (const kind of ["posting-cv", "posting-letter"]) {
      expect(within(section).getByTestId(kind)).toHaveTextContent(
        "Not written yet. It is written when you click Write or Apply.",
      );
    }
    // The letter is written from the CV, so it has no button of its own before the CV exists.
    expect(
      within(within(section).getByTestId("posting-letter")).queryByRole(
        "button",
      ),
    ).toBeNull();
    await user.click(
      within(section).getByRole("button", { name: "Write both now" }),
    );
    await waitFor(() => {
      expect(api.posted).toHaveLength(1);
    });
    expect(api.posted[0]?.path).toBe(`/api/jobs/${JOB_ID}/documents/write`);
    expect(api.posted[0]?.body).toEqual({ kinds: ["cv", "letter"] });
  });

  it("says a document is written on a click only, whatever the fit, and Write now writes the CV", async () => {
    const api = fakePosting([], { fit: 95 });
    const { user, section } = await openSection();
    expect(
      within(section).getAllByText(
        "Not written yet. It is written when you click Write or Apply.",
      ),
    ).toHaveLength(2);
    expect(within(section).queryByText(/threshold/)).toBeNull();
    await user.click(
      within(within(section).getByTestId("posting-cv")).getByRole("button", {
        name: "Write now",
      }),
    );
    await waitFor(() => {
      expect(api.posted).toHaveLength(1);
    });
    expect(api.posted[0]?.body).toEqual({ kinds: ["cv"] });
  });

  it("explains a wait and links to where it is settled; Write now replaces only a wait of the automatic writer", async () => {
    const api = fakePosting([
      ready("cv", {
        generation: { status: "waiting", wait_reason: "credential" },
      }),
      ready("letter", {
        generation: { status: "waiting", wait_reason: "daily_ceiling" },
      }),
    ]);
    const { user, section } = await openSection();
    const cv = within(section).getByTestId("posting-cv");
    expect(cv).toHaveTextContent(
      "Waiting for a model credential. Add one in your account.",
    );
    expect(
      within(cv).getByRole("link", { name: "Open your account" }),
    ).toHaveAttribute("href", "/account");
    // A click waits for the credential too: the button would only add a wait.
    expect(within(cv).queryByRole("button", { name: "Write now" })).toBeNull();
    const letter = within(section).getByTestId("posting-letter");
    expect(letter).toHaveTextContent(
      "Waiting for tomorrow: the safety ceiling of the day is reached.",
    );
    // A click is never limited by the safety ceiling: it writes the letter now.
    await user.click(within(letter).getByRole("button", { name: "Write now" }));
    await waitFor(() => {
      expect(api.posted).toHaveLength(1);
    });
    expect(api.posted[0]?.body).toEqual({ kinds: ["letter"] });
  });

  it("offers no click while a written click waits for a credential, only the way to add it", async () => {
    const api = fakePosting([
      ready("cv", {
        generation: { status: "waiting", wait_reason: "credential" },
      }),
      ready("letter", {
        generation: { status: "waiting", wait_reason: "credential" },
      }),
    ]);
    api.api.cvs.push(
      fakeCv({ id: "cv-2", name: "Platform CV", is_default: false }),
    );
    const { user, section } = await openSection();
    for (const testId of ["posting-cv", "posting-letter"]) {
      const card = within(section).getByTestId(testId);
      expect(card).toHaveTextContent(
        "Waiting for a model credential. Add one in your account.",
      );
      expect(
        within(card).queryByRole("button", { name: "Write now" }),
      ).toBeNull();
    }
    // The page links the account once: the CV row has it, the letter row keeps its sentence.
    expect(
      within(within(section).getByTestId("posting-cv")).getByRole("link", {
        name: "Open your account",
      }),
    ).toHaveAttribute("href", "/account");
    expect(
      within(within(section).getByTestId("posting-letter")).queryByRole(
        "link",
        { name: "Open your account" },
      ),
    ).toBeNull();
    const cv = within(section).getByTestId("posting-cv");
    await user.selectOptions(within(cv).getByRole("combobox"), "cv-2");
    expect(
      within(cv).getByRole("button", { name: "Write it again from this CV" }),
    ).toBeDisabled();
    expect(api.posted).toEqual([]);
  });

  it("says why a generation failed and offers Try again", async () => {
    const api = fakePosting([
      postingDocument("cv", {
        generation: {
          status: "failed",
          wait_reason: null,
          error: "token_limit",
        },
      }),
    ]);
    const { user, section } = await openSection();
    const cv = within(section).getByTestId("posting-cv");
    expect(cv).toHaveTextContent(
      "Writing failed. The writer reached its limit before it finished. Try again.",
    );
    await user.click(within(cv).getByRole("button", { name: "Try again" }));
    await waitFor(() => {
      expect(api.posted).toHaveLength(1);
    });
    expect(api.posted[0]?.body).toEqual({ kinds: ["cv"] });
  });

  it("shows an overflow in red with Make it fit, which asks for a shorter version", async () => {
    const api = fakePosting([
      ready("cv", { latest: fakeVersion({ number: 3, fit: "overflow" }) }),
    ]);
    const { user, section } = await openSection();
    const cv = within(section).getByTestId("posting-cv");
    expect(within(cv).getByText(/Longer than one page/)).toBeVisible();
    await user.click(within(cv).getByRole("button", { name: "Make it fit" }));
    await waitFor(() => {
      expect(api.posted).toHaveLength(1);
    });
    expect(api.posted[0]?.path).toBe("/api/documents/cv-doc/fit");
  });

  it("shows the api's sentence when Make it fit is refused", async () => {
    fakePosting([
      ready("cv", { latest: fakeVersion({ number: 3, fit: "overflow" }) }),
    ]);
    server.use(
      http.post("*/api/documents/:id/fit", () =>
        HttpResponse.json(
          { detail: "Add a model credential in your account first." },
          { status: 409 },
        ),
      ),
    );
    const { user, section } = await openSection();
    const cv = within(section).getByTestId("posting-cv");
    await user.click(within(cv).getByRole("button", { name: "Make it fit" }));
    expect(
      await within(cv).findByText(
        "Add a model credential in your account first.",
      ),
    ).toBeVisible();
  });

  it("offers no Make it fit on a letter, which has no shortening pass", async () => {
    fakePosting([
      ready("cv"),
      ready("letter", { latest: fakeVersion({ number: 3, fit: "overflow" }) }),
    ]);
    const { section } = await openSection();
    const letter = within(section).getByTestId("posting-letter");
    expect(letter).toHaveTextContent(
      "Longer than one page. Open it to shorten the longest texts, or choose a more compact template.",
    );
    expect(
      within(letter).queryByRole("button", { name: "Make it fit" }),
    ).toBeNull();
  });

  it("shows the date a frozen version was sent", async () => {
    fakePosting([
      ready("cv", {
        sent: [2],
        latest: fakeVersion({
          number: 2,
          frozen_at: "2026-10-12T10:00:00Z",
          frozen_reason: "applied",
        }),
      }),
    ]);
    const { section } = await openSection();
    expect(within(section).getByTestId("posting-cv")).toHaveTextContent(
      /Sent on 12 Oct 2026/,
    );
  });

  it("says when a writer waiting for the credential's usage limit starts again (A15)", async () => {
    fakePosting([
      postingDocument("cv", {
        latest: null,
        generation: {
          status: "running",
          wait_reason: null,
          resumes_at: "2026-12-12T10:20:00Z",
        },
      }),
      postingDocument("letter", {
        latest: null,
        generation: { status: "running", wait_reason: null, resumes_at: null },
      }),
    ]);
    const { section } = await openSection();
    const cv = within(section).getByTestId("posting-cv");
    expect(within(cv).getByTestId("card-state").textContent).toMatch(
      /^Your Claude credential reached its usage limit, so the assistant starts again at \w{3},? \d{2}:\d{2}, when it resets\.$/,
    );
    expect(cv).not.toHaveTextContent("Writing the CV");
    expect(within(section).getByTestId("posting-letter")).toHaveTextContent(
      "Writing the letter",
    );
    expect(
      cardState(
        postingDocument("cv", {
          generation: {
            status: "running",
            wait_reason: null,
            resumes_at: "2026-12-12T10:20:00Z",
          },
        }),
      ),
    ).toEqual({ tag: "writing", resumesAt: "2026-12-12T10:20:00Z" });
  });

  it("reads the documents again while one is being written, and shows the result", async () => {
    const api = fakePosting([
      postingDocument("cv", {
        latest: null,
        generation: { status: "running", wait_reason: null },
      }),
    ]);
    const { section } = await openSection();
    expect(within(section).getByTestId("posting-cv")).toHaveTextContent(
      "Writing the CV",
    );
    api.documents = [ready("cv"), ready("letter")];
    await waitFor(
      () => {
        expect(within(section).getAllByText("Ready, on one page")).toHaveLength(
          2,
        );
      },
      { timeout: POLL_MS * 4 },
    );
  });

  it("keeps reading while the CV's hiring panel runs; the letter says it follows the panel and offers no Write", async () => {
    const api = fakePosting([
      postingDocument("cv", {
        latest: fakeVersion({ number: 1 }),
        panel_running: true,
        letter_coming: true,
      }),
    ]);
    const { section } = await openSection();
    const letter = within(section).getByTestId("posting-letter");
    expect(letter).toHaveTextContent(
      "Written after the CV: the hiring panel is reviewing the CV first.",
    );
    expect(letter.textContent).not.toMatch(SEPARATOR);
    expect(
      within(letter).queryByRole("button", { name: /Write/ }),
    ).not.toBeInTheDocument();
    expect(
      within(section).queryByRole("button", { name: "Write both now" }),
    ).not.toBeInTheDocument();
    const before = api.reads;
    // The panel ends: version 2 of the CV, and the letter's own generation.
    api.documents = [
      ready("cv"),
      postingDocument("letter", {
        latest: null,
        generation: { status: "running", wait_reason: null },
      }),
    ];
    await waitFor(
      () => {
        expect(within(section).getByTestId("posting-cv")).toHaveTextContent(
          "Version 2",
        );
      },
      { timeout: POLL_MS * 4 },
    );
    expect(api.reads).toBeGreaterThan(before);
    expect(within(section).getByTestId("posting-letter")).toHaveTextContent(
      "Writing the letter",
    );
  });

  it("keeps the letter's empty state with Write while the CV's panel runs and no letter is coming", async () => {
    fakePosting([
      postingDocument("cv", {
        latest: fakeVersion({ number: 1 }),
        panel_running: true,
        letter_coming: false,
      }),
    ]);
    const { section } = await openSection();
    const letter = within(section).getByTestId("posting-letter");
    expect(letter).not.toHaveTextContent("hiring panel is reviewing");
    expect(letter).toHaveTextContent("Not written yet");
    expect(
      within(letter).getByRole("button", { name: /Write/ }),
    ).toBeInTheDocument();
  });

  describe("on the test's own clock", () => {
    beforeEach(() => {
      vi.useFakeTimers({
        toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval"],
      });
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    const writing = (kind: "cv" | "letter") =>
      postingDocument(kind, {
        latest: null,
        generation: { status: "running", wait_reason: null },
      });

    async function openOnFakeClock() {
      const app = renderApp(PATH);
      await waitForOnFakeClock(() => {
        expect(screen.getAllByTestId("card-state")).toHaveLength(2);
      });
      return app;
    }

    it("reads the posting again when the CV's page is drawn, so its status follows", async () => {
      const api = fakePosting([
        ready("cv", {
          render: {
            state: "rendering",
            revision: 2,
            error: null,
            message: null,
          },
        }),
        ready("letter"),
      ]);
      const { container } = await openOnFakeClock();
      expect(screen.getByTestId("posting-cv")).toHaveTextContent(
        "Drawing the page",
      );
      const badge = () => container.querySelector("[data-status]");
      expect(badge()).toHaveAttribute("data-status", "found");
      const reads = api.detail.detailCalls;
      // The render job moves the posting to cv_ready when it stores the one page PDF.
      api.job.status = "cv_ready";
      api.documents = [ready("cv"), ready("letter")];
      await waitForOnFakeClock(() => {
        expect(screen.getByTestId("posting-cv")).toHaveTextContent(
          "Ready, on one page",
        );
        expect(badge()).toHaveAttribute("data-status", "cv_ready");
      }, 100);
      expect(badge()).toHaveTextContent("CV ready");
      expect(api.detail.detailCalls).toBe(reads + 1);
    });

    it("keeps reading after the CV is written until the letter that follows it is being written", async () => {
      const api = fakePosting([writing("cv")]);
      await openOnFakeClock();
      expect(screen.getByTestId("posting-cv")).toHaveTextContent(
        "Writing the CV",
      );
      // The CV is written and drawn; the worker has not made the letter's generation yet.
      api.documents = [ready("cv")];
      await waitForOnFakeClock(() => {
        expect(screen.getByTestId("posting-cv")).toHaveTextContent(
          "Ready, on one page",
        );
      }, 100);
      const reads = api.reads;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(POLL_MS * 2);
      });
      expect(api.reads).toBeGreaterThan(reads);
      api.documents = [ready("cv"), writing("letter")];
      await waitForOnFakeClock(() => {
        expect(screen.getByTestId("posting-letter")).toHaveTextContent(
          "Writing the letter",
        );
      }, 100);
    });

    it("stops reading once the letter that follows the CV is written, before the window ends", async () => {
      const api = fakePosting([writing("cv")]);
      await openOnFakeClock();
      api.documents = [ready("cv")];
      await waitForOnFakeClock(() => {
        expect(screen.getByTestId("posting-cv")).toHaveTextContent(
          "Ready, on one page",
        );
      }, 100);
      api.documents = [ready("cv"), writing("letter")];
      await waitForOnFakeClock(() => {
        expect(screen.getByTestId("posting-letter")).toHaveTextContent(
          "Writing the letter",
        );
      }, 100);
      api.documents = [ready("cv"), ready("letter")];
      await waitForOnFakeClock(() => {
        expect(screen.getByTestId("posting-letter")).toHaveTextContent(
          "Ready, on one page",
        );
      }, 100);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(POLL_MS);
      });
      const reads = api.reads;
      // Well inside the window the CV's closing opened: the letter's generation ended it.
      await act(async () => {
        await vi.advanceTimersByTimeAsync(POLL_MS * 4);
      });
      expect(api.reads).toBe(reads);
    });

    it("stops reading when no letter follows within the window", async () => {
      const api = fakePosting([writing("cv")]);
      await openOnFakeClock();
      api.documents = [ready("cv")];
      await waitForOnFakeClock(() => {
        expect(screen.getByTestId("posting-cv")).toHaveTextContent(
          "Ready, on one page",
        );
      }, 100);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(LETTER_FOLLOW_MS + POLL_MS);
      });
      const reads = api.reads;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(LETTER_FOLLOW_MS * 4);
      });
      expect(api.reads).toBe(reads);
      expect(screen.getByTestId("posting-letter")).toHaveTextContent(
        "Not written yet. It is written when you click Write or Apply.",
      );
    });

    it("expects no letter after a CV generation that failed", async () => {
      const api = fakePosting([writing("cv")]);
      await openOnFakeClock();
      api.documents = [
        postingDocument("cv", {
          latest: null,
          generation: {
            status: "failed",
            wait_reason: null,
            error: "run_failed",
          },
        }),
      ];
      await waitForOnFakeClock(() => {
        expect(screen.getByTestId("posting-cv")).toHaveTextContent(
          "Writing failed",
        );
      }, 100);
      const reads = api.reads;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(LETTER_FOLLOW_MS);
      });
      expect(api.reads).toBe(reads);
    });
  });

  it("asks for a CV or an experience when the profile has neither", async () => {
    fakePosting([]);
    fakeProfile({});
    fakeDocuments();
    const { section } = await openSection();
    expect(
      await within(section).findByTestId("no-experience-line"),
    ).toHaveTextContent(
      "Add your CV or fill your experience to get documents for each posting.",
    );
    expect(
      within(section).queryByRole("button", { name: "Write both now" }),
    ).toBeNull();
  });

  describe("one link per destination while documents wait", () => {
    const waiting = (reason: "credential" | "base_cv") => ({
      generation: { status: "waiting" as const, wait_reason: reason },
    });

    it("links the account once on the CV row when both rows wait for a credential", async () => {
      fakePosting([
        ready("cv", waiting("credential")),
        ready("letter", waiting("credential")),
      ]);
      fakeApply({ application: null });
      await openSection();
      expect(
        await screen.findAllByRole("link", { name: "Open your account" }),
      ).toHaveLength(1);
      expect(
        within(screen.getByTestId("posting-cv")).getByRole("link", {
          name: "Open your account",
        }),
      ).toBeInTheDocument();
    });

    it("leaves the account to the application's status when it waits for the credential too", async () => {
      fakePosting([
        ready("cv", waiting("credential")),
        ready("letter", waiting("credential")),
      ]);
      fakeApply({
        application: fakeApplication("queued", {
          needs: "documents:credential",
        }),
      });
      const { section } = await openSection();
      await screen.findByText("Open your account");
      const links = screen.getAllByRole("link", { name: "Open your account" });
      expect(links).toHaveLength(1);
      expect(section).not.toContainElement(links[0] as HTMLElement);
    });

    it("links the letter row's account when the CV row has no wait", async () => {
      fakePosting([ready("cv"), ready("letter", waiting("credential"))]);
      fakeApply({ application: null });
      await openSection();
      const links = await screen.findAllByRole("link", {
        name: "Open your account",
      });
      expect(links).toHaveLength(1);
      expect(
        within(screen.getByTestId("posting-letter")).getByRole("link", {
          name: "Open your account",
        }),
      ).toBeInTheDocument();
    });

    it("links the CVs once on the CV row when both rows wait for a base CV", async () => {
      fakePosting([
        ready("cv", waiting("base_cv")),
        ready("letter", waiting("base_cv")),
      ]);
      fakeApply({ application: null });
      await openSection();
      const links = await screen.findAllByRole("link", {
        name: "Open your CVs",
      });
      expect(links).toHaveLength(1);
      expect(links[0]).toHaveAttribute("href", "/profile#your-cv");
      expect(
        within(screen.getByTestId("posting-cv")).getByRole("link", {
          name: "Open your CVs",
        }),
      ).toBeInTheDocument();
    });

    it("leaves a destination to the element that takes it, the CV row before the letter row", () => {
      const credential = { tag: "waiting", reason: "credential" } as const;
      const base = { tag: "waiting", reason: "base_cv" } as const;
      const empty = { tag: "empty" } as const;
      expect(shownWaitLinks(credential, credential, [])).toEqual({
        cv: true,
        letter: false,
      });
      expect(shownWaitLinks(credential, credential, ["/account"])).toEqual({
        cv: false,
        letter: false,
      });
      // The no experience line's Open your CVs wins over both rows'.
      expect(shownWaitLinks(base, base, ["/profile#your-cv"])).toEqual({
        cv: false,
        letter: false,
      });
      expect(shownWaitLinks(base, credential, [])).toEqual({
        cv: true,
        letter: true,
      });
      expect(shownWaitLinks(empty, credential, [])).toEqual({
        cv: false,
        letter: true,
      });
    });
  });

  it("does not ask when the profile has an experience", async () => {
    fakePosting([]);
    fakeDocuments();
    const { section } = await openSection();
    expect(within(section).queryByTestId("no-experience-line")).toBeNull();
  });
});

describe("the document page of a posting", () => {
  it("shows the document view of the posting's CV at /jobs/:id/documents/cv", async () => {
    const api = fakePosting([ready("cv"), ready("letter")]);
    api.api.documents.set("cv-doc", ready("cv"));
    renderApp(`${PATH}/documents/cv`);
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: `CV for ${api.job.title} at ${api.job.company}`,
      }),
    ).toBeVisible();
    expect(await screen.findByTestId("document-view")).toBeVisible();
    expect(crumb(api.job.title)).toHaveAttribute("href", PATH);
    expect(crumb("Jobs")).toHaveAttribute("href", "/jobs");
  });

  it("says a letter that was never written has not been", async () => {
    const api = fakePosting([ready("cv")]);
    renderApp(`${PATH}/documents/letter`);
    expect(
      await screen.findByText(
        /The letter of this posting has not been written/,
      ),
    ).toBeVisible();
    // The breadcrumb is the way back to the posting, the empty state has no second one.
    expect(crumb(api.job.title)).toHaveAttribute("href", PATH);
    expect(screen.queryByRole("link", { name: "Open the posting" })).toBeNull();
  });

  it("is not found for a kind that is neither cv nor letter", async () => {
    fakePosting([]);
    renderApp(`${PATH}/documents/photo`);
    expect(await screen.findByText(/not found/i)).toBeVisible();
  });
});

describe("the state of a card", () => {
  const doc = (overrides: Partial<PostingDocument>) =>
    postingDocument("cv", overrides);
  const on = { auto: true, min: 70 };
  it.each([
    ["no document, fit at the threshold", undefined, 70, on, { tag: "empty" }],
    ["no document, no score", undefined, null, on, { tag: "empty" }],
    ["threshold not known yet", undefined, 10, undefined, { tag: "empty" }],
    [
      "waiting with a reason",
      doc({ generation: { status: "waiting", wait_reason: "credential" } }),
      80,
      on,
      { tag: "waiting", reason: "credential" },
    ],
    [
      "queued",
      doc({ generation: { status: "queued", wait_reason: null } }),
      80,
      on,
      { tag: "writing" },
    ],
    [
      "failed",
      doc({
        generation: {
          status: "failed",
          wait_reason: null,
          error: "run_failed",
        },
      }),
      80,
      on,
      { tag: "failed", error: "run_failed" },
    ],
    [
      "failed after a version exists",
      doc({
        latest: fakeVersion(),
        generation: { status: "failed", wait_reason: null, error: null },
      }),
      80,
      on,
      { tag: "failed", error: null },
    ],
    [
      "done, nothing open",
      doc({ latest: null, generation: { status: "done", wait_reason: null } }),
      80,
      on,
      { tag: "empty" },
    ],
    ["one page", doc({ latest: fakeVersion() }), 10, on, { tag: "ready" }],
    [
      "overflow",
      doc({ latest: fakeVersion({ fit: "overflow" }) }),
      80,
      on,
      { tag: "overflow" },
    ],
    [
      "not drawn yet",
      doc({ latest: fakeVersion({ fit: null }) }),
      80,
      on,
      { tag: "unrendered", message: null },
    ],
    [
      "drawing",
      doc({
        latest: fakeVersion(),
        render: { state: "rendering", revision: 2, error: null, message: null },
      }),
      80,
      on,
      { tag: "drawing" },
    ],
    [
      "sent",
      doc({
        sent: [1],
        latest: fakeVersion({ frozen_at: "2026-10-12T10:00:00Z" }),
      }),
      80,
      on,
      { tag: "sent", at: "2026-10-12T10:00:00Z" },
    ],
    [
      "an older version was sent, the latest is a draft since",
      doc({ sent: [1], latest: fakeVersion({ number: 2 }) }),
      80,
      on,
      { tag: "ready" },
    ],
  ])("%s", (_name, document, _fit, _threshold, expected) => {
    expect(cardState(document)).toEqual(expected);
  });
});

describe("a hiring panel on the posting's documents", () => {
  it("a letter not written yet follows the CV's panel; one with a version keeps its state", () => {
    expect(cardState(undefined, true)).toEqual({ tag: "follows" });
    expect(
      cardState(postingDocument("letter", { latest: null }), true),
    ).toEqual({ tag: "follows" });
    expect(
      cardState(postingDocument("letter", { latest: fakeVersion() }), true).tag,
    ).not.toBe("follows");
    expect(
      cardState(
        postingDocument("letter", {
          latest: null,
          generation: { status: "running", wait_reason: null },
        }),
        true,
      ),
    ).toEqual({ tag: "writing" });
    expect(cardState(undefined)).toEqual({ tag: "empty" });
  });

  it("reads again every POLL_MS while a panel runs, and stops when it ends", () => {
    const reviewed = postingDocument("cv", {
      latest: fakeVersion(),
      panel_running: true,
    });
    expect(postingPollInterval({ documents: [reviewed] })).toBe(POLL_MS);
    expect(isBusy(reviewed)).toBe(true);
    const ended = {
      documents: [postingDocument("cv", { latest: fakeVersion() })],
    };
    expect(postingPollInterval(ended)).toBe(false);
  });
});
