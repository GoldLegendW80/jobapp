import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeApplication } from "@/test/apply";
import { admin, fakeSession } from "@/test/auth";
import { fakeJobsApi, makeDetail, makeJob } from "@/test/jobs";
import { renderApp } from "@/test/render";
import { defaultApplySettings, server } from "@/test/server";

/** The items of the list, in order. */
const items = () =>
  within(screen.getByRole("list", { name: "Postings" }))
    .getAllByRole("listitem")
    .filter((item) => item.hasAttribute("data-index"));

beforeEach(() => {
  fakeSession(admin);
  // The detail pane beside the list opens on the first posting.
  server.use(
    http.get("*/api/jobs/:id", ({ params }) =>
      String(params.id).startsWith("00000000-0000-4000-9000-")
        ? HttpResponse.json(makeDetail())
        : undefined,
    ),
  );
  Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
  fireEvent.scroll(window);
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});

async function openJobs() {
  renderApp("/jobs");
  await within(
    await screen.findByRole("list", { name: "Postings" }),
  ).findAllByRole("listitem");
}

describe("a posting in the jobs list", () => {
  it("is a compact card: the company's initial, the title, the company, the place, the pay, the fit and the status", async () => {
    fakeJobsApi([
      makeJob(1, {
        title: "Senior data engineer",
        company: "lumen Freight",
        location: "Lyon, France",
        work_mode: "hybrid",
        contract_type: "CDI",
        status: "shortlisted",
        fit: 91,
        pay_min: 55000,
        pay_max: 65000,
        pay_currency: "EUR",
        pay_period: "year",
      }),
    ]);
    await openJobs();
    const [card] = items();
    expect(
      card!.querySelector("[data-slot=avatar-fallback]"),
    ).toHaveTextContent(/^L$/);
    expect(within(card!).getByText("Senior data engineer")).toHaveClass(
      "font-semibold",
    );
    // Open beside the list: the pane's Open full page is its one link to its page.
    expect(
      within(card!).queryByRole("link", { name: "Senior data engineer" }),
    ).toBeNull();
    expect(within(card!).getByText("lumen Freight")).toBeInTheDocument();
    expect(
      within(card!).getByText("Lyon, France, Hybrid, Permanent"),
    ).toBeInTheDocument();
    expect(
      within(card!).getByText("55,000 to 65,000 EUR a year"),
    ).toBeInTheDocument();
    expect(within(card!).getByLabelText("Fit 91 out of 100")).toBeVisible();
    expect(within(card!).getByText("Shortlisted")).toBeVisible();
    expect(
      within(card!).getByRole("checkbox", {
        name: "Select Senior data engineer at lumen Freight",
      }),
    ).toBeInTheDocument();
    // Never a table: the list reads as a list of postings.
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("joins the place, the work mode and the contract with commas, never a dot or a dash, and says a mode once", async () => {
    fakeJobsApi([
      makeJob(1, {
        location: "Remote, France",
        work_mode: "remote",
        contract_type: "Freelance",
      }),
      makeJob(2, {
        location: "Grenoble, France",
        work_mode: "office",
        contract_type: "CDD",
      }),
      makeJob(3, { location: "", work_mode: null, contract_type: "VIE" }),
    ]);
    await openJobs();
    const [a, b, c] = items();
    expect(
      within(a!).getByText("Remote, France, Freelance mission"),
    ).toBeInTheDocument();
    expect(
      within(b!).getByText("Grenoble, France, On site, Fixed term"),
    ).toBeInTheDocument();
    expect(within(c!).getByText("VIE")).toBeInTheDocument();
    for (const card of items())
      expect(card.textContent).not.toMatch(/[\u00b7\u2013\u2014]| - /);
  });

  it("shows the pay with separators, and Pay not given in a muted style when none", async () => {
    fakeJobsApi([
      makeJob(1, {
        pay_min: 55000,
        pay_max: 1250000,
        pay_currency: "EUR",
        pay_period: "year",
      }),
      makeJob(2, {
        pay_min: 600,
        pay_max: 600,
        pay_currency: "EUR",
        pay_period: "day",
      }),
      makeJob(3),
    ]);
    await openJobs();
    const [a, b, c] = items();
    const pay = (card: HTMLElement) =>
      card.querySelector<HTMLElement>("[data-pay]")!;
    expect(pay(a!)).toHaveTextContent(/^55,000 to 1,250,000 EUR a year$/);
    expect(pay(a!)).not.toHaveClass("text-muted-foreground");
    expect(pay(b!)).toHaveTextContent(/^600 EUR a day$/);
    expect(pay(c!)).toHaveTextContent(/^Pay not given$/);
    expect(pay(c!)).toHaveClass("text-muted-foreground");
  });

  it("says the contract in words, never as its code, and keeps an unknown one as it came", async () => {
    fakeJobsApi([
      makeJob(1, { contract_type: "CDI", location: "" }),
      makeJob(2, { contract_type: "Freelance", location: "" }),
      makeJob(3, { contract_type: "Alternance", location: "" }),
      makeJob(4, { contract_type: "Interim", location: "" }),
    ]);
    await openJobs();
    const words = [
      "Permanent",
      "Freelance mission",
      "Apprenticeship",
      "Interim",
    ];
    items().forEach((card, index) => {
      expect(within(card).getByText(words[index]!)).toBeInTheDocument();
    });
    expect(
      screen.getByRole("list", { name: "Postings" }),
    ).not.toHaveTextContent(/\bCDI\b/);
  });

  it("says the fit in words next to its colour", async () => {
    fakeJobsApi([
      makeJob(1, { fit: 13 }),
      makeJob(2, { fit: 42, fit_overridden: true }),
      makeJob(3, { fit: null }),
    ]);
    await openJobs();
    const fit = (card: HTMLElement) =>
      card.querySelector<HTMLElement>("[data-tone]")!;
    const [a, b, c] = items();
    expect(fit(a!)).toHaveTextContent(/^Fit 13$/);
    expect(fit(b!)).toHaveTextContent(/^Fit 42manual$/);
    expect(fit(c!)).toHaveTextContent(/^Unscored$/);
  });
});

describe("what a row says first, and what it acts on in place", () => {
  const today = new Date().toISOString().slice(0, 10);

  it("says New for an untouched posting found today, the blend beside the fit, and may be closed", async () => {
    fakeJobsApi([
      makeJob(1, { status: "found", found_on: today, fit: 80, blend: 74 }),
      makeJob(2, {
        status: "shortlisted",
        found_on: today,
        blend: null,
        liveness: {
          verdict: "may_be_closed",
          checked_at: "2026-11-02T08:00:00Z",
          reason: "closed_words",
        },
      }),
    ]);
    await openJobs();
    const [first, second] = items();
    expect(within(first!).getByText("New")).toBeInTheDocument();
    // The blend first, the keyword fit after it as a detail.
    const blend = within(first!).getByLabelText("Blend 74 out of 100");
    const fit = within(first!).getByText(/^Fit \d+/);
    expect(fit).toHaveTextContent(
      /out of 100, your profile's words in the posting/,
    );
    expect(
      blend.compareDocumentPosition(fit) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(within(second!).queryByText("New")).not.toBeInTheDocument();
    expect(within(second!).queryByText(/^Blend/)).not.toBeInTheDocument();
    expect(within(second!).getByTestId("liveness-badge")).toBeInTheDocument();
  });

  it("likes and passes a posting from its row, with Undo after a Pass, and offers neither once it is applied", async () => {
    const calls: string[] = [];
    server.use(
      http.post("*/api/postings/:id/like", ({ params }) => {
        calls.push(`like ${String(params.id)}`);
        return HttpResponse.json(
          {
            application: fakeApplication("queued", {
              posting_id: String(params.id),
            }),
            documents: ["cv"],
          },
          { status: 201 },
        );
      }),
      http.post("*/api/postings/:id/pass", ({ params }) => {
        calls.push(`pass ${String(params.id)}`);
        return HttpResponse.json({
          id: String(params.id),
          status: "skipped",
          changed: true,
        });
      }),
      http.delete("*/api/postings/:id/pass", ({ params }) => {
        calls.push(`undo ${String(params.id)}`);
        return HttpResponse.json({
          id: String(params.id),
          status: "found",
          changed: true,
        });
      }),
    );
    const one = makeJob(1, {
      title: "Data engineer",
      company: "Example Robotics",
    });
    fakeJobsApi([one, makeJob(2, { status: "applied" })]);
    const user = userEvent.setup();
    await openJobs();
    const [first, second] = items();
    await user.click(
      within(first!).getByRole("button", {
        name: "Like and prepare for review: Data engineer at Example Robotics",
      }),
    );
    expect(
      await screen.findByText(/^Liked Data engineer at Example Robotics\./),
    ).toBeInTheDocument();
    await user.click(
      within(first!).getByRole("button", {
        name: "Pass Data engineer at Example Robotics",
      }),
    );
    expect(
      await screen.findByText(
        "Passed Data engineer at Example Robotics. It is now Skipped.",
      ),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => {
      expect(calls).toEqual([
        `like ${one.id}`,
        `pass ${one.id}`,
        `undo ${one.id}`,
      ]);
    });
    expect(
      within(second!).queryByRole("button", { name: /^Like/ }),
    ).not.toBeInTheDocument();
    expect(
      within(second!).queryByRole("button", { name: /^Pass / }),
    ).not.toBeInTheDocument();
  });

  it.each([
    ["full_auto", "Like and apply: Data engineer at Example Robotics"],
    [
      "review",
      "Like and prepare for review: Data engineer at Example Robotics",
    ],
  ])(
    "says before the click what a Like does in %s, in the button's name and title",
    async (mode, name) => {
      server.use(
        http.get("*/api/apply/settings", () =>
          HttpResponse.json({ ...defaultApplySettings, mode_after_like: mode }),
        ),
      );
      fakeJobsApi([
        makeJob(1, { title: "Data engineer", company: "Example Robotics" }),
      ]);
      await openJobs();
      const button = await within(items()[0]!).findByRole("button", { name });
      expect(button).toHaveAttribute(
        "title",
        mode === "full_auto"
          ? expect.stringMatching(/^In Full auto, your Like is your approval/)
          : expect.stringMatching(/^In Review first, your Like prepares/),
      );
    },
  );

  it("sends one call for a double click on Like, and one for a double click on Pass", async () => {
    const calls: string[] = [];
    server.use(
      http.post("*/api/postings/:id/like", async ({ params }) => {
        calls.push("like");
        await new Promise((resolve) => setTimeout(resolve, 30));
        return HttpResponse.json(
          {
            application: fakeApplication("queued", {
              posting_id: String(params.id),
            }),
            documents: ["cv"],
          },
          { status: 201 },
        );
      }),
      http.post("*/api/postings/:id/pass", async ({ params }) => {
        calls.push("pass");
        await new Promise((resolve) => setTimeout(resolve, 30));
        return HttpResponse.json({
          id: String(params.id),
          status: "skipped",
          changed: true,
        });
      }),
    );
    fakeJobsApi([
      makeJob(1, { title: "Platform engineer", company: "Example Freight" }),
    ]);
    const user = userEvent.setup();
    await openJobs();
    const row = items()[0]!;
    await user.dblClick(
      await within(row).findByRole("button", { name: /^Like/ }),
    );
    await screen.findByText(/^Liked Platform engineer/);
    await user.dblClick(within(row).getByRole("button", { name: /^Pass/ }));
    await screen.findByText(/^Passed Platform engineer/);
    expect(calls).toEqual(["like", "pass"]);
  });

  it("says the Pass could not be undone even after the row left the list", async () => {
    server.use(
      http.post("*/api/postings/:id/pass", ({ params }) =>
        HttpResponse.json({
          id: String(params.id),
          status: "skipped",
          changed: true,
        }),
      ),
      http.delete("*/api/postings/:id/pass", () =>
        HttpResponse.json(
          { detail: "It was closed meanwhile." },
          { status: 409 },
        ),
      ),
    );
    fakeJobsApi([
      makeJob(1, { title: "Support engineer", company: "Example Labs" }),
      makeJob(2, { title: "Other role", company: "Example Works" }),
    ]);
    const user = userEvent.setup();
    await openJobs();
    fakeJobsApi([
      makeJob(2, { title: "Other role", company: "Example Works" }),
    ]);
    await user.click(
      within(items()[0]!).getByRole("button", {
        name: "Pass Support engineer at Example Labs",
      }),
    );
    const toast = (await screen.findByText(/^Passed Support engineer/)).closest(
      "li",
    )!;
    await waitFor(() => {
      expect(
        screen.queryByRole("button", {
          name: "Pass Support engineer at Example Labs",
        }),
      ).not.toBeInTheDocument();
    });
    await user.click(within(toast).getByRole("button", { name: "Undo" }));
    expect(
      await screen.findByText(
        "The Pass could not be undone: It was closed meanwhile.",
      ),
    ).toBeInTheDocument();
  });
});
