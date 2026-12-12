import { act, screen, waitFor, within } from "@testing-library/react";
import type { QueryClient } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { browserQueryKey } from "@/features/browser/api/browser-api";
import { defaultApplySettings, server } from "@/test/server";
import { fakeSession, member } from "@/test/auth";
import {
  APP_ID,
  fakeAnswer,
  fakeApplication,
  fakeApply,
  leftAnswer,
} from "@/test/apply";
import {
  FREE,
  connected,
  fakeScreens,
  fakeWindows,
  windowIn,
} from "@/test/browser";
import { fakeJobDetail, makeDetail } from "@/test/jobs";
import { fakeProfile } from "@/test/profile";
import { renderApp } from "@/test/render";

import { approvalKey } from "@/features/apply/api/apply-api";
import { APPLY_POLL_MS } from "@/features/apply/helpers/apply-state";

const JOB_ID = "00000000-0000-4000-9000-000000000001";
const PATH = `/jobs/${JOB_ID}`;

/** A separator dash: an em dash, an en dash, or a hyphen between spaces. */
const SEPARATOR = /[–—]| - /;

beforeEach(() => {
  fakeSession(member);
  fakeProfile();
  fakeJobDetail(
    makeDetail({
      id: JOB_ID,
      company: "Example Robotics",
      title: "Robotics Engineer",
    }),
  );
});

afterEach(() => {
  vi.restoreAllMocks();
});

async function openSection() {
  const user = userEvent.setup();
  const app = renderApp(PATH);
  const heading = await screen.findByRole("heading", {
    name: "Your application",
  });
  const section = heading.closest("section") as HTMLElement;
  return { user, section, ...app };
}

/** The second click: the confirmation names the action and its button makes the call. */
async function confirm(
  user: ReturnType<typeof userEvent.setup>,
  button: string,
) {
  const dialog = await screen.findByRole("alertdialog");
  await user.click(within(dialog).getByRole("button", { name: button }));
}

const filled = () => [
  fakeAnswer("first_name", "First name", "Harald"),
  fakeAnswer("email", "Email", "harald@example.org"),
  leftAnswer("salary", "Salary expectations"),
];

describe("starting", () => {
  function linkedinState(allowed: boolean) {
    server.use(
      http.get("/api/browser/linkedin", () =>
        HttpResponse.json({
          enabled: allowed,
          accepted: allowed,
          allowed,
          text: "Fixture consent",
          text_version: 1,
          accepted_at: allowed ? "2026-10-20T08:00:00Z" : null,
          accepted_version: allowed ? 1 : null,
          query: null,
          location: null,
          paused_until: null,
          last_sweep_at: null,
          needs_signin: false,
        }),
      ),
    );
  }

  it("offers an external LinkedIn link without starting an application without consent", async () => {
    const api = fakeApply({ application: null });
    fakeJobDetail(
      makeDetail({
        id: JOB_ID,
        url: "https://www.linkedin.com/jobs/view/4100000001/",
      }),
    );
    linkedinState(false);
    const { user, section } = await openSection();
    expect(
      await within(section).findByText(/To use Easy Apply, add LinkedIn/),
    ).toBeInTheDocument();
    expect(within(section).queryByRole("button", { name: "Apply" })).toBeNull();
    expect(
      within(section).queryByRole("button", { name: "Apply myself" }),
    ).toBeNull();
    const link = within(section).getByRole("link", {
      name: "Open LinkedIn and apply myself",
    });
    expect(link).toHaveAttribute(
      "href",
      "https://www.linkedin.com/jobs/view/4100000001/",
    );
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(
      within(section).getByText(/To use Easy Apply, add LinkedIn/),
    ).toHaveTextContent(
      "To use Easy Apply, add LinkedIn to your list in Find jobs and save: that gives LinkedIn's permission. You can also apply yourself.",
    );
    expect(
      within(section).getByText(/To use Easy Apply, add LinkedIn/).textContent,
    ).not.toMatch(SEPARATOR);
    link.addEventListener("click", (event) => {
      event.preventDefault();
    });
    link.focus();
    await user.keyboard("{Enter}");
    await user.click(link);
    expect(api.started).toBe(0);
  });

  it("offers no external link for a LinkedIn address that is not a job posting", async () => {
    fakeApply({ application: null });
    fakeJobDetail(
      makeDetail({
        id: JOB_ID,
        url: "https://www.linkedin.com/feed/?next=https://boards.example.org",
      }),
    );
    linkedinState(false);
    const { section } = await openSection();
    expect(
      await within(section).findByText(/To use Easy Apply, add LinkedIn/),
    ).toBeInTheDocument();
    expect(within(section).queryByRole("link")).toBeNull();
    expect(within(section).queryByRole("button", { name: "Apply" })).toBeNull();
  });

  it("offers Apply on LinkedIn once the person has accepted", async () => {
    const api = fakeApply({ application: null });
    fakeJobDetail(
      makeDetail({
        id: JOB_ID,
        url: "https://www.linkedin.com/jobs/view/4100000001/",
      }),
    );
    linkedinState(true);
    const { user, section } = await openSection();
    const review = await within(section).findByRole("button", {
      name: "Apply",
    });
    expect(
      within(section).queryByText(/To use Easy Apply, add LinkedIn/),
    ).toBeNull();
    expect(
      within(section).queryByRole("link", {
        name: "Open LinkedIn and apply myself",
      }),
    ).toBeNull();
    await user.click(review);
    await waitFor(() => {
      expect(api.started).toBe(1);
    });
  });

  it("offers Apply and Apply myself, and starts an application", async () => {
    const api = fakeApply({ application: null });
    const { user, section } = await openSection();
    expect(
      await within(section).findByText(/^No application yet\.$/),
    ).toBeInTheDocument();
    expect(
      within(section).getByRole("button", { name: "Apply myself" }),
    ).toBeEnabled();
    await user.click(within(section).getByRole("button", { name: "Apply" }));
    expect(
      await within(section).findByText(/Waiting for a browser/),
    ).toBeInTheDocument();
    expect(within(section).getByTestId("live-view-slot")).toBeInTheDocument();
    expect(api.started).toBe(1);
  });

  it("shows the refusal sentence of the api when the role is excluded", async () => {
    const api = fakeApply({ application: null });
    api.startRefusal = {
      code: "never_apply_role",
      detail:
        "Your rules exclude this role, so the app will not apply for you. You can still apply yourself.",
    };
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", {
        name: "Apply",
      }),
    );
    expect(
      await within(section).findByText(/Your rules exclude this role/),
    ).toBeInTheDocument();
    expect(api.started).toBe(0);
  });

  it("says the person's other application to the same company with the click's answer, and goes on (A28)", async () => {
    const api = fakeApply({ application: null });
    api.startWarnings = [
      {
        code: "same_company",
        sentence:
          "You also apply to Example Robotics SA with Ingénieur Robotique.",
      },
      { code: "never_apply_role", sentence: "Your rules exclude this role." },
    ];
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", { name: "Apply" }),
    );
    const said = await within(section).findByRole("list", {
      name: "Your other applications to this company",
    });
    expect(
      within(said)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([
      "You also apply to Example Robotics SA with Ingénieur Robotique.",
    ]);
    // A sentence, never a stop: the application started and nothing asks for a confirmation.
    expect(api.started).toBe(1);
    expect(
      await within(section).findByText(/Waiting for a browser/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(section).not.toHaveTextContent("Your rules exclude this role.");
    expect(said.textContent).not.toMatch(SEPARATOR);
  });

  it("says first that the same job has another application, and goes on (A44)", async () => {
    const api = fakeApply({ application: null });
    const sameJob =
      "You already applied, or are applying, to this job through another posting.";
    api.startWarnings = [
      {
        code: "same_company",
        sentence: "You also apply to Unitedmedia with Data Engineer.",
      },
      { code: "same_job", sentence: sameJob },
    ];
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", { name: "Apply" }),
    );
    const said = await within(section).findByRole("list", {
      name: "Your other applications to this company",
    });
    expect(
      within(said)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([sameJob, "You also apply to Unitedmedia with Data Engineer."]);
    expect(api.started).toBe(1);
    expect(
      await within(section).findByText(/Waiting for a browser/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(said.textContent).not.toMatch(SEPARATOR);
  });

  it("says nothing of other applications when the click's answer names none", async () => {
    const api = fakeApply({ application: null });
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", { name: "Apply" }),
    );
    expect(
      await within(section).findByText(/Waiting for a browser/),
    ).toBeInTheDocument();
    expect(api.started).toBe(1);
    expect(
      within(section).queryByRole("list", {
        name: "Your other applications to this company",
      }),
    ).toBeNull();
  });

  it("comes back to a fill in progress and follows it to the review", async () => {
    const api = fakeApply({
      application: fakeApplication("filling"),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText(/Filling the form/),
    ).toBeInTheDocument();
    expect(within(section).getByTestId("live-view-slot")).toBeInTheDocument();
    api.application = fakeApplication("ready");
    api.answers = filled();
    expect(
      await within(section).findByText(/waiting for your approval/, undefined, {
        timeout: APPLY_POLL_MS * 4,
      }),
    ).toBeInTheDocument();
    expect(within(section).queryByTestId("live-view-slot")).toBeNull();
  });
});

describe("a retry and a wait", () => {
  it("shows a queued retry's time, not a browser about to start", async () => {
    const api = fakeApply({
      application: fakeApplication("queued", { needs: "retry" }),
    });
    api.events.push({
      at: "2026-10-15T08:02:00Z",
      kind: "retry",
      data: { attempt: 1, delay_s: 600, due: "2026-10-15T08:12:00Z" },
    });
    const { section } = await openSection();
    const slot = await within(section).findByTestId("live-view-slot");
    await waitFor(() => {
      expect(slot).toHaveTextContent(/tries again at \d/);
    });
    expect(slot).not.toHaveTextContent("The browser starts soon.");
    expect(within(section).getByText(/tries again later/)).toBeInTheDocument();
  });

  it("offers Let the assistant apply when the api says the form was left empty (A37), and one click hands it over", async () => {
    const api = fakeApply({
      application: fakeApplication("needs_person", {
        needs: "submit_not_designated",
        offers_assistant: true,
      }),
    });
    const { section } = await openSection();
    const button = await within(section).findByRole("button", {
      name: "Let the assistant apply",
    });
    expect(button).toHaveAccessibleDescription(/nothing is sent before you do/);
    await userEvent.click(button);
    await waitFor(() => {
      expect(api.decisions).toEqual(["assistant"]);
    });
    expect(api.decisionBodies).toEqual([null]);
  });

  it("does not offer it when the api does not (a fill that put something in the form)", async () => {
    fakeApply({
      application: fakeApplication("needs_person", {
        needs: "submit_not_designated",
      }),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText(/Your application/),
    ).toBeInTheDocument();
    expect(
      within(section).queryByRole("button", {
        name: "Let the assistant apply",
      }),
    ).not.toBeInTheDocument();
  });

  it("follows the run once the person took the step in the live view", async () => {
    const api = fakeApply({
      application: fakeApplication("needs_person", { needs: "captcha" }),
    });
    api.events.push({
      at: "2026-10-15T08:02:00Z",
      kind: "waiting_person",
      data: { needs: "captcha" },
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText("A captcha needs you"),
    ).toBeInTheDocument();
    api.application = fakeApplication("filling");
    expect(
      await within(section).findByText(/Filling the form/, undefined, {
        timeout: APPLY_POLL_MS * 4,
      }),
    ).toBeInTheDocument();
  });
});

describe("the review", () => {
  it("highlights the fields left for the person and blocks Approve with the field named", async () => {
    fakeApply({
      application: fakeApplication("ready"),
      answers: [
        fakeAnswer("first_name", "First name", "Harald"),
        leftAnswer("visa", "Work permit number", { required: true }),
        leftAnswer("pronouns", "Pronouns"),
      ],
    });
    const { section } = await openSection();
    const alert = await within(section).findByRole("alert");
    expect(alert).toHaveTextContent("2 fields are left for you");
    expect(alert).toHaveTextContent("Work permit number (required)");
    expect(alert).toHaveTextContent("Pronouns (optional)");
    const rows = within(section)
      .getAllByRole("listitem")
      .filter((li) => li.dataset.left);
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByText("You answer")).toBeInTheDocument();
    expect(
      within(section).getByRole("button", { name: "Approve and submit" }),
    ).toBeDisabled();
    expect(section).toHaveTextContent("Answer Work permit number first");
  });

  it("saves an answer typed for a left field, reads the new hash, and then approves exactly that hash", async () => {
    const api = fakeApply({
      application: fakeApplication("ready"),
      answers: [leftAnswer("visa", "Work permit number", { required: true })],
    });
    const { user, section } = await openSection();
    const input = await within(section).findByRole("textbox", {
      name: "Answer for Work permit number",
    });
    await user.type(input, "none needed");
    expect(
      within(section).getByRole("button", { name: "Approve and submit" }),
    ).toBeDisabled();
    expect(section).toHaveTextContent("Save your answers first");
    await user.click(
      within(section).getByRole("button", { name: "Save answer" }),
    );
    await waitFor(() => {
      expect(
        within(section).getByRole("button", { name: "Approve and submit" }),
      ).toBeEnabled();
    });
    expect(api.puts).toEqual([
      { field: "visa", body: { value: "none needed" } },
    ]);
    expect(within(section).queryByRole("alert")).toBeNull();

    await user.click(
      within(section).getByRole("button", { name: "Approve and submit" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(
      "Submit this application to Example Robotics for Robotics Engineer?",
    );
    expect(dialog).toHaveTextContent("CV version 3");
    expect(dialog).toHaveTextContent("Letter version 2");
    expect(api.approves).toEqual([]);
    await user.click(
      within(dialog).getByRole("button", { name: "Approve and submit" }),
    );
    await waitFor(() => {
      expect(api.approves).toEqual(["hash-2"]);
    });
    expect(await within(section).findByText(/Approved\./)).toBeInTheDocument();
  });

  it("saves a yes or no with its Yes and No choice and a choice with its select, as the value", async () => {
    const api = fakeApply({
      application: fakeApplication("ready"),
      answers: [
        leftAnswer("remote", "Open to remote work", { kind: "yes_no" }),
        leftAnswer("start", "Start date", {
          kind: "select",
          options: ["Now", "In a month"],
        }),
      ],
    });
    const { user, section } = await openSection();
    const group = await within(section).findByRole("radiogroup", {
      name: "Answer for Open to remote work",
    });
    await user.click(within(group).getByRole("radio", { name: "Yes" }));
    await user.selectOptions(
      await within(section).findByRole("combobox", {
        name: "Answer for Start date",
      }),
      "In a month",
    );
    await waitFor(() => {
      expect(api.puts).toEqual([
        { field: "remote", body: { value: true } },
        { field: "start", body: { value: "In a month" } },
      ]);
    });
  });

  it("lets the person correct an answer the assistant gave", async () => {
    const api = fakeApply({
      application: fakeApplication("ready"),
      answers: [fakeAnswer("city", "City", "Bordeaux", { source: "agent" })],
    });
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", { name: "Edit: City" }),
    );
    const input = within(section).getByRole("textbox", {
      name: "Answer for City",
    });
    await user.clear(input);
    await user.type(input, "Paris");
    await user.click(
      within(section).getByRole("button", { name: "Save answer" }),
    );
    await waitFor(() => {
      expect(api.puts).toEqual([{ field: "city", body: { value: "Paris" } }]);
    });
    expect(await within(section).findByText("Paris")).toBeInTheDocument();
  });

  it("shows the current form when the api says it is stale, and approves only the new hash", async () => {
    const api = fakeApply({
      application: fakeApplication("ready"),
      answers: filled().slice(0, 2),
    });
    api.stale = {
      answers: [
        fakeAnswer("first_name", "First name", "Harald"),
        fakeAnswer("email", "Email", "new@example.org"),
      ],
    };
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", {
        name: "Approve and submit",
      }),
    );
    let dialog = await screen.findByRole("alertdialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Approve and submit" }),
    );
    expect(
      await within(section).findByText(/changed since you looked/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(within(section).getByText("new@example.org")).toBeInTheDocument();
    await user.click(
      within(section).getByRole("button", { name: "Approve and submit" }),
    );
    dialog = await screen.findByRole("alertdialog");
    await user.click(
      within(dialog).getByRole("button", { name: "Approve and submit" }),
    );
    await waitFor(() => {
      expect(api.approves).toEqual(["hash-1", "hash-2"]);
    });
  });

  it("rejects the form as filled", async () => {
    const api = fakeApply({
      application: fakeApplication("ready"),
      answers: filled().slice(0, 2),
    });
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", { name: "Reject" }),
    );
    expect(api.decisions).toEqual([]);
    await confirm(user, "Reject the form");
    await waitFor(() => {
      expect(api.decisions).toEqual(["reject"]);
    });
    expect(
      await within(section).findByRole("button", {
        name: "Apply",
      }),
    ).toBeInTheDocument();
  });

  it("shows the screenshot of the form and opens it full size", async () => {
    fakeApply({
      application: fakeApplication("ready"),
      answers: filled().slice(0, 2),
    });
    const { user, section } = await openSection();
    const open = await within(section).findByRole("button", {
      name: /Enlarge: The form before the click/,
    });
    expect(within(open).getByRole("img")).toHaveAttribute(
      "src",
      `/api/applications/00000000-0000-4000-9000-0000000000a1/screenshots/shot-before`,
    );
    await user.click(open);
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });
});

describe("email alongside the full Apply section", () => {
  it("retains the exact email and Check Sent reconciliation for an unknown send", async () => {
    const api = fakeApply({
      application: fakeApplication("submit_unknown", { ats: "email" }),
    });
    let reads = 0;
    let checked = 0;
    server.use(
      http.get("*/api/applications/:id/email", () => {
        reads += 1;
        return HttpResponse.json({
          id: "draft",
          status: "send_unknown",
          to: ["e2e-jobs@example.org"],
          subject: "Robotics Engineer",
          body: "Please find my application attached.",
          send_id: "send",
          message: null,
          issues: [],
        });
      }),
      http.post("*/api/mail/sends/send/reconcile", () => {
        checked += 1;
        return HttpResponse.json({ resolved: 0 });
      }),
    );
    const { user, section } = await openSection();
    const email = await within(section).findByRole("region", {
      name: "Application email",
    });
    expect(
      within(email).getByText("To: e2e-jobs@example.org"),
    ).toBeInTheDocument();
    expect(
      within(email).getByText("Subject: Robotics Engineer"),
    ).toBeInTheDocument();
    expect(
      within(email).getByText("Please find my application attached."),
    ).toBeInTheDocument();
    expect(reads).toBe(1);
    await user.click(within(email).getByRole("button", { name: "Check Sent" }));
    await waitFor(() => {
      expect(checked).toBe(1);
    });
    expect(api.approves).toEqual([]);
    expect(api.decisions).toEqual([]);
  });

  it("does not fetch an email for a form application", async () => {
    fakeApply({ application: fakeApplication("ready") });
    let reads = 0;
    server.use(
      http.get("*/api/applications/:id/email", () => {
        reads += 1;
        return HttpResponse.json({});
      }),
    );
    const { section } = await openSection();
    expect(
      await within(section).findByRole("button", {
        name: "Approve and submit",
      }),
    ).toBeInTheDocument();
    expect(
      within(section).queryByRole("region", { name: "Application email" }),
    ).toBeNull();
    expect(reads).toBe(0);
  });
});

describe("the destructive buttons", () => {
  it("waits for sign in before showing a login wall as a filled form", async () => {
    fakeApply({
      application: fakeApplication("needs_person", { needs: "signin" }),
      answers: [leftAnswer("password", "Password", { required: false })],
    });
    const { section } = await openSection();
    await within(section).findByRole("button", {
      name: "Open the live view to sign in",
    });
    expect(
      within(section).queryByRole("list", { name: "Fields filled" }),
    ).toBeNull();
  });

  it.each([
    [
      "ready",
      "Reject",
      "Reject this filled form?",
      "Nothing is sent. You can start again.",
    ],
    [
      "needs_person",
      "Cancel application",
      "Cancel this application?",
      "Nothing is sent.",
    ],
    [
      "submit_unknown",
      "It was sent",
      "Mark this application as submitted?",
      "It cannot be undone, and the app will refuse another application for this posting.",
    ],
    [
      "submit_unknown",
      "Try again",
      "Fill and approve again?",
      "the company may receive two applications",
    ],
    [
      "submit_unknown",
      "It was not sent",
      "Mark this application as not sent?",
      "Only do this if you checked the site or your mail and found nothing.",
    ],
    [
      "refused_by_site",
      "Cancel application",
      "Cancel this application?",
      "Nothing is sent.",
    ],
  ])(
    "%s: %s opens a confirmation with its own sentence and sends nothing until it is confirmed",
    async (state, button, title, sentence) => {
      const api = fakeApply({
        application: fakeApplication(state, { needs: "captcha" }),
        answers: filled().slice(0, 2),
      });
      const { user, section } = await openSection();
      await user.click(
        await within(section).findByRole("button", { name: button }),
      );
      const dialog = await screen.findByRole("alertdialog");
      expect(dialog).toHaveTextContent(title);
      expect(dialog).toHaveTextContent(sentence);
      expect(dialog.textContent).not.toMatch(SEPARATOR);
      expect(api.decisions).toEqual([]);
      await user.click(within(dialog).getByRole("button", { name: "Not yet" }));
      await waitFor(() => {
        expect(screen.queryByRole("alertdialog")).toBeNull();
      });
      expect(api.decisions).toEqual([]);
      // Escape is a no too.
      await user.click(within(section).getByRole("button", { name: button }));
      await screen.findByRole("alertdialog");
      await user.keyboard("{Escape}");
      await waitFor(() => {
        expect(screen.queryByRole("alertdialog")).toBeNull();
      });
      expect(api.decisions).toEqual([]);
    },
  );

  it("ends an application the app could not confirm on the person's word that it was not sent", async () => {
    const api = fakeApply({
      application: fakeApplication("submit_unknown", { mode: "direct" }),
      answers: filled().slice(0, 2),
    });
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", { name: "It was not sent" }),
    );
    await confirm(user, "It was not sent");
    await waitFor(() => {
      expect(api.decisions).toEqual(["not-sent"]);
    });
    expect(
      await within(section).findByText(
        "You said it was not sent, so it ended. The app does not send it again by itself: apply again if you want to.",
      ),
    ).toBeInTheDocument();
  });

  it("reads the application again when a decision is refused, and shows where it stands", async () => {
    const api = fakeApply({
      application: fakeApplication("needs_person", { needs: "captcha" }),
      answers: [],
    });
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", {
        name: "Cancel application",
      }),
    );
    api.application = fakeApplication("submitted");
    api.decisionRefusal = {
      detail: "The click already happened.",
      code: "not_cancellable",
      state: "submitted",
    };
    await confirm(user, "Cancel the application");
    expect(
      await within(section).findByText("The click already happened."),
    ).toBeInTheDocument();
    expect(await within(section).findByText(/Applied\./)).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });
});

describe("what is shown and what can be typed", () => {
  it("shows a long answer whole, never cut", async () => {
    const long = Array.from(
      { length: 150 },
      (_, index) => `word${String(index).padStart(3, "0")}`,
    ).join(" ");
    expect(long.length).toBeGreaterThan(1000);
    fakeApply({
      application: fakeApplication("ready"),
      answers: [
        fakeAnswer("why", "Why do you want to join?", long, {
          kind: "textarea",
          source: "agent",
        }),
      ],
    });
    const { section } = await openSection();
    const value = await within(section).findByText(long);
    expect(value.textContent).toBe(long);
    expect(value.className).not.toMatch(/line-clamp|truncate/);
  });

  it("offers no input for a skipped widget, a file or a list of choices, and never blocks Approve for them", async () => {
    fakeApply({
      application: fakeApplication("ready"),
      answers: [
        leftAnswer("skipped:0:upload", "Cover photo", { required: false }),
        leftAnswer("resume", "Resume file", { kind: "file", required: true }),
        leftAnswer("tags", "Languages spoken", {
          kind: "multi",
          required: true,
        }),
      ],
    });
    const { section } = await openSection();
    const alert = await within(section).findByRole("alert");
    expect(alert).toHaveTextContent("3 fields are left for you");
    expect(alert).toHaveTextContent(
      "Cover photo (optional), answer on the site",
    );
    expect(alert).toHaveTextContent(
      "Resume file (required), answer on the site",
    );
    const rows = within(section)
      .getAllByRole("listitem")
      .filter((li) => li.dataset.left);
    expect(rows).toHaveLength(3);
    for (const row of rows) {
      expect(within(row).getByText("You answer")).toBeInTheDocument();
      expect(within(row).queryByRole("textbox")).toBeNull();
      expect(within(row).queryByRole("button")).toBeNull();
      expect(row).toHaveTextContent("Not filled by the assistant.");
    }
    expect(rows[1]).toHaveTextContent("or reject this form");
    expect(
      within(section).getByRole("button", { name: "Approve and submit" }),
    ).toBeEnabled();
    expect(section.textContent).not.toMatch(SEPARATOR);
  });

  it.each(["text", "textarea", "select", "combobox", "single", "date"])(
    "gives a %s field a box to type in",
    async (kind) => {
      fakeApply({
        application: fakeApplication("ready"),
        answers: [leftAnswer("q", "Question", { kind, required: true })],
      });
      const { section } = await openSection();
      expect(
        await within(section).findByRole("textbox", {
          name: "Answer for Question",
        }),
      ).toBeInTheDocument();
    },
  );

  it("does not offer Edit on a file or a skipped answer the assistant did fill", async () => {
    fakeApply({
      application: fakeApplication("ready"),
      answers: [
        fakeAnswer("resume", "Resume file", "cv.pdf", { kind: "file" }),
        fakeAnswer("skipped:1:x", "Odd widget", "x"),
        fakeAnswer("city", "City", "Bordeaux"),
      ],
    });
    const { section } = await openSection();
    await within(section).findByText("Bordeaux");
    expect(
      within(section).getAllByRole("button", { name: /^Edit: / }),
    ).toHaveLength(1);
  });

  it("shows the approval the api answered with after a save, without reading it again", async () => {
    const api = fakeApply({
      application: fakeApplication("ready"),
      answers: [leftAnswer("visa", "Work permit number", { required: true })],
    });
    const { user, section } = await openSection();
    await user.type(
      await within(section).findByRole("textbox", {
        name: "Answer for Work permit number",
      }),
      "none needed",
    );
    await user.click(
      within(section).getByRole("button", { name: "Save answer" }),
    );
    expect(await within(section).findByText("none needed")).toBeInTheDocument();
    expect(
      within(section).getByRole("button", { name: "Approve and submit" }),
    ).toBeEnabled();
    expect(api.reads).toBe(1);
  });

  it("keeps Approve disabled while the approval is being read again", async () => {
    const api = fakeApply({
      application: fakeApplication("ready"),
      answers: filled().slice(0, 2),
    });
    const { client, section } = await openSection();
    const approve = await within(section).findByRole("button", {
      name: "Approve and submit",
    });
    expect(approve).toBeEnabled();
    let release = () => {};
    api.hold = new Promise<void>((resolve) => {
      release = resolve;
    });
    void client.invalidateQueries({
      queryKey: approvalKey("00000000-0000-4000-9000-0000000000a1"),
    });
    await waitFor(() => {
      expect(approve).toBeDisabled();
    });
    release();
    await waitFor(() => {
      expect(approve).toBeEnabled();
    });
  });

  it("makes an open editor follow the server value when the form is replaced", async () => {
    const api = fakeApply({
      application: fakeApplication("ready"),
      answers: [fakeAnswer("city", "City", "Bordeaux", { source: "agent" })],
    });
    const { client, user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", { name: "Edit: City" }),
    );
    const input = within(section).getByRole("textbox", {
      name: "Answer for City",
    });
    await user.type(input, " centre");
    expect(
      within(section).getByRole("button", { name: "Approve and submit" }),
    ).toBeDisabled();
    api.answers = [fakeAnswer("city", "City", "Lyon", { source: "agent" })];
    api.version += 1;
    await client.invalidateQueries({
      queryKey: approvalKey("00000000-0000-4000-9000-0000000000a1"),
    });
    await waitFor(() => {
      expect(
        within(section).getByRole("textbox", { name: "Answer for City" }),
      ).toHaveValue("Lyon");
    });
    expect(
      within(section).getByRole("button", { name: "Approve and submit" }),
    ).toBeEnabled();
  });
});

describe("a failing refresh", () => {
  it("keeps the section and says so when one poll fails", async () => {
    fakeApply({ application: fakeApplication("filling") });
    const { section } = await openSection();
    expect(
      await within(section).findByText(/Filling the form/),
    ).toBeInTheDocument();
    server.use(
      http.get("*/api/applications", () =>
        HttpResponse.json({ detail: "boom" }, { status: 500 }),
      ),
    );
    expect(
      await within(section).findByText(
        /Could not refresh just now/,
        undefined,
        {
          timeout: 9000,
        },
      ),
    ).toBeInTheDocument();
    expect(within(section).getByText(/Filling the form/)).toBeInTheDocument();
    expect(within(section).queryByText(/could not be loaded/)).toBeNull();
  }, 15_000);

  it("says what a queued application waits for", async () => {
    fakeApply({
      application: fakeApplication("queued", { needs: "documents:letter" }),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText(/Waiting for your CV and letter/),
    ).toBeInTheDocument();
    expect(section.textContent).not.toMatch(/within a minute/);
  });

  it("says Apply writes the CV and letter, then sends, while they are written", async () => {
    fakeApply({
      application: fakeApplication("queued", {
        mode: "direct",
        needs: "documents:writing",
      }),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText(
        "Writing your CV and letter, then sending. The form is filled and sent once they are ready.",
      ),
    ).toBeVisible();
    expect(
      within(section).getByText(
        "The browser starts once your CV and letter are ready.",
      ),
    ).toBeVisible();
  });

  it("asks for a model credential with a link, and asks no consent", async () => {
    fakeApply({
      application: fakeApplication("queued", {
        mode: "direct",
        needs: "documents:credential",
      }),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText(
        /Add a model credential in your account first\.$/,
      ),
    ).toBeVisible();
    expect(
      within(section).getByRole("link", { name: "Open your account" }),
    ).toHaveAttribute("href", "/account");
    expect(within(section).queryByText(/Confirm what is sent/)).toBeNull();
  });

  it("says plainly that a writer failed and nothing was sent", async () => {
    fakeApply({
      application: fakeApplication("blocked", {
        mode: "direct",
        error_code: "documents_not_written",
      }),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText(
        "Your CV or letter could not be written, so nothing was sent. The posting's documents say why: write them again there, then apply.",
      ),
    ).toBeVisible();
    // Apply is offered again once the documents are written.
    expect(
      within(section).getByRole("button", { name: "Apply" }),
    ).toBeVisible();
  });
});

describe("after the click", () => {
  it("shows Applied with both screenshots and the run report", async () => {
    const api = fakeApply({
      application: fakeApplication("submitted", {
        submitted_at: "2026-10-15T08:02:30Z",
      }),
      answers: filled().slice(0, 2),
    });
    api.screenshots.push({
      id: "shot-after",
      kind: "after",
      created_at: "2026-10-15T08:02:30Z",
    });
    api.events.push(
      { at: "2026-10-15T08:02:20Z", kind: "click", data: {} },
      {
        at: "2026-10-15T08:02:30Z",
        kind: "screenshot",
        data: { kind: "after" },
      },
    );
    const { section } = await openSection();
    expect(await within(section).findByText(/Applied\./)).toBeInTheDocument();
    expect(
      await within(section).findByRole("img", {
        name: "The page after the click",
      }),
    ).toBeInTheDocument();
    expect(
      within(section).getByRole("img", { name: "The form before the click" }),
    ).toBeInTheDocument();
    const report = await within(section).findByRole("region", {
      name: "Run report",
    });
    expect(report).toHaveTextContent("Took 2 min 30 s");
    expect(report).toHaveTextContent("Submit clicked");
    expect(report).toHaveTextContent("Screenshot after the click");
    expect(
      within(section).queryByRole("button", { name: "Approve and submit" }),
    ).toBeNull();
  });

  it("offers It was sent and Try again when the outcome is unknown", async () => {
    const api = fakeApply({
      application: fakeApplication("submit_unknown"),
      answers: filled().slice(0, 2),
    });
    const { user, section } = await openSection();
    expect(
      await within(section).findByText(/We could not confirm this application/),
    ).toBeInTheDocument();
    expect(
      within(section).getByRole("button", { name: "Try again" }),
    ).toBeInTheDocument();
    await user.click(
      within(section).getByRole("button", { name: "It was sent" }),
    );
    expect(api.decisions).toEqual([]);
    await confirm(user, "Mark as submitted");
    await waitFor(() => {
      expect(api.decisions).toEqual(["submitted"]);
    });
    expect(await within(section).findByText(/Applied\./)).toBeInTheDocument();
  });

  it("offers Try again when the site refused the form", async () => {
    const api = fakeApply({
      application: fakeApplication("refused_by_site"),
      answers: filled().slice(0, 2),
    });
    const { user, section } = await openSection();
    await user.click(
      await within(section).findByRole("button", { name: "Try again" }),
    );
    expect(api.decisions).toEqual([]);
    await confirm(user, "Fill and approve again");
    await waitFor(() => {
      expect(api.decisions).toEqual(["retry"]);
    });
    expect(
      await within(section).findByText(/waiting for your approval/),
    ).toBeInTheDocument();
  });
});

describe("other states", () => {
  it("says what the person must do when the run needs them, and offers only Cancel", async () => {
    const api = fakeApply({
      application: fakeApplication("needs_person", { needs: "captcha" }),
      answers: [leftAnswer("q", "Why us?", { required: true })],
    });
    const { user, section } = await openSection();
    expect(
      await within(section).findByText(/asks for a captcha/),
    ).toBeInTheDocument();
    expect(
      within(section).queryByRole("button", { name: "Approve and submit" }),
    ).toBeNull();
    await user.click(
      within(section).getByRole("button", { name: "Cancel application" }),
    );
    expect(api.decisions).toEqual([]);
    await confirm(user, "Cancel the application");
    await waitFor(() => {
      expect(api.decisions).toEqual(["cancel"]);
    });
  });

  it("offers no action on a state it does not know", async () => {
    fakeApply({ application: fakeApplication("brand_new_state") });
    const { section } = await openSection();
    expect(
      await within(section).findByText(/state this page does not know/),
    ).toBeInTheDocument();
    expect(within(section).queryAllByRole("button")).toHaveLength(0);
  });

  it("says why the last attempt ended and lets the person apply again", async () => {
    fakeApply({
      application: fakeApplication("failed", { error_code: "interrupted" }),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText(
        /failed: it was interrupted\. Nothing was sent/,
      ),
    ).toBeInTheDocument();
    expect(
      within(section).getByRole("button", { name: "Apply" }),
    ).toBeEnabled();
  });

  it.each([
    ["queued", {}],
    ["filling", {}],
    ["needs_person", { needs: "signin" }],
    ["ready", {}],
    ["approved", {}],
    ["held", {}],
    ["submitting", {}],
    ["submitted", {}],
    ["submit_unknown", {}],
    ["refused_by_site", {}],
    ["failed", { error_code: "internal_error" }],
    ["blocked", {}],
    ["posting_closed", {}],
    ["cancelled", {}],
    ["rehearsed", {}],
  ])(
    "writes no separator dash in the text of the %s state",
    async (state, extra) => {
      fakeApply({
        application: fakeApplication(state, extra),
        answers: [...filled(), leftAnswer("q", "Question", { required: true })],
      });
      const { section } = await openSection();
      await waitFor(() => {
        expect(section.textContent).not.toMatch(/Loading the/);
      });
      expect(section.textContent).not.toMatch(SEPARATOR);
    },
  );
});

describe("Full auto's hold on the job page", () => {
  it("offers Cancel, and nothing to approve, while the app still decides on a Full auto item", async () => {
    const api = fakeApply({
      application: fakeApplication("ready", { mode: "full_auto" }),
      answers: filled().slice(0, 2),
    });
    const { user, section } = await openSection();
    expect(
      await within(section).findByText(
        /Full auto: filled. The app checks it now/,
      ),
    ).toBeInTheDocument();
    for (const name of ["Approve and submit", "Reject"]) {
      expect(within(section).queryByRole("button", { name })).toBeNull();
    }
    expect(within(section).queryByRole("timer")).toBeNull();
    const cancels = within(section).getAllByRole("button", {
      name: "Cancel application",
    });
    expect(cancels).toHaveLength(1);
    await user.click(cancels[0]!);
    expect(api.decisions).toEqual([]);
    await confirm(user, "Cancel the application");
    await waitFor(() => {
      expect(api.decisions).toEqual(["cancel"]);
    });
    expect(document.body.textContent).not.toMatch(SEPARATOR);
  });

  it("offers Reject and Cancel on a Review first form waiting for the approval", async () => {
    fakeApply({
      application: fakeApplication("ready"),
      answers: filled().slice(0, 2),
    });
    const { section } = await openSection();
    await within(section).findByRole("button", { name: "Reject" });
    // A24 (owner, 2026-11-26): Cancel at any moment before an end.
    expect(
      within(section).getAllByRole("button", { name: "Cancel application" }),
    ).toHaveLength(1);
  });

  it("counts the hold down on the server's clock, with one Cancel that stops it", async () => {
    const api = fakeApply({
      application: fakeApplication("held", { mode: "full_auto" }),
    });
    api.detail = {
      hold_until: "2001-02-03T10:05:00Z",
      now: "2001-02-03T10:00:00Z",
    };
    const { user, section } = await openSection();
    const timer = await within(section).findByRole("timer");
    expect(timer.textContent).toMatch(/^(5:00|4:5\d)$/);
    expect(section).toHaveTextContent("Full auto: your Like approved it.");
    const cancels = within(section).getAllByRole("button", {
      name: "Cancel application",
    });
    expect(cancels).toHaveLength(1);
    await user.click(cancels[0]!);
    await confirm(user, "Cancel the application");
    await waitFor(() => {
      expect(api.decisions).toEqual(["cancel"]);
    });
    expect(document.body.textContent).not.toMatch(SEPARATOR);
  });
});

describe("the submit lease on the job page", () => {
  const SUBMITS =
    "The assistant fills the form again with your approved answers, then submits it.";
  const REHEARSES =
    "A trial run: the assistant fills the form again with your approved answers, then stops without submitting it.";
  const WAITS =
    "Your browser starts soon. Then you can watch the assistant send the form here.";
  const SENDS = "Sending the form. Its result shows here once the app has it.";
  const PACED =
    "Waiting for its turn. The app spaces out submissions to the same site, so this one waits a little.";
  const HOLD_WAITS =
    "In a moment, you can watch the assistant fill the form again here.";
  /** Another application of the person, approved or held too. */
  const OTHER_APP = "00000000-0000-4000-9000-0000000000a2";

  /** The person's browser held by a lease of `purpose` the api names for `application`. */
  function holding(application: string | null, purpose = "apply_submit") {
    server.use(
      http.get("*/api/browser", () =>
        HttpResponse.json({
          ...FREE,
          holder: "you",
          lease: {
            id: "3c5d7e9f-1a2b-4c3d-8e4f-5a6b7c8d9e0f",
            purpose,
            automation: true,
            state: "active",
            wait_reason: null,
            wait_host: null,
            wait_deadline: null,
            // Later than every approval and hold here: only the name tells whose lease it is.
            started_at: "2026-10-15T08:30:00Z",
            active_s: 12,
            max_s: 900,
            application_id: application,
          },
        }),
      ),
    );
  }

  /** The live view of the section, once its screen connected. */
  async function watching(section: HTMLElement) {
    return within(section).findByRole("region", {
      name: "Live view of your browser",
    });
  }

  /** The slot has read the browser, so what it shows is its answer to that read. */
  async function read(client: QueryClient) {
    await waitFor(() => {
      expect(client.getQueryData(browserQueryKey)).toBeDefined();
    });
  }

  /** The slot reads the browser again, as its next poll would. */
  async function readAgain(client: QueryClient) {
    await act(async () => {
      await client.invalidateQueries({ queryKey: browserQueryKey });
    });
  }

  it.each([
    ["a submission", false, SUBMITS],
    ["a rehearsal", true, REHEARSES],
  ])(
    "shows %s watch only once approved, and keeps Cancel",
    async (_, dryRun, sentence) => {
      const opened = fakeScreens();
      fakeApply({
        application: fakeApplication("approved", { dry_run: dryRun }),
        answers: filled(),
      });
      holding(APP_ID);
      const { section } = await openSection();
      const view = await connected(opened);
      const live = await watching(section);
      expect(within(live).getByRole("status")).toHaveTextContent(sentence);
      expect(view.screen.viewOnly).toBe(true);
      for (const name of [
        "Use the browser myself",
        "Keyboard",
        "Approve and submit",
      ]) {
        expect(within(section).queryByRole("button", { name })).toBeNull();
      }
      expect(
        within(section).queryByLabelText("Type into your browser"),
      ).toBeNull();
      expect(
        within(section).getByRole("button", { name: "Cancel application" }),
      ).toBeEnabled();
      expect(section.textContent).not.toMatch(SEPARATOR);
    },
  );

  it("follows the lease after the click, and its Cancel says the site may have it", async () => {
    const opened = fakeScreens();
    const api = fakeApply({
      application: fakeApplication("submitting"),
      answers: filled(),
    });
    holding(APP_ID);
    const { user, section } = await openSection();
    await connected(opened);
    const live = await watching(section);
    expect(within(live).getByRole("status")).toHaveTextContent(SUBMITS);
    expect(
      within(section).queryByRole("button", { name: "Use the browser myself" }),
    ).toBeNull();
    await user.click(
      within(section).getByRole("button", { name: "Cancel application" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(
      "A send button was already clicked, so the site may have it.",
    );
    expect(dialog.textContent).not.toMatch(SEPARATOR);
    await confirm(user, "Cancel the application");
    await waitFor(() => {
      expect(api.decisions).toEqual(["cancel"]);
    });
    expect(
      await within(section).findByText(
        "You stopped it after a send button had been clicked. Check the site or your mail.",
      ),
    ).toBeInTheDocument();
    for (const name of ["It was sent", "It was not sent", "Try again"]) {
      expect(within(section).getByRole("button", { name })).toBeEnabled();
    }
  });

  it.each([
    ["approved", WAITS],
    ["submitting", SENDS],
  ])(
    "shows only its own submit lease while %s, never another application's",
    async (state, waits) => {
      const opened = fakeScreens();
      fakeApply({ application: fakeApplication(state), answers: filled() });
      holding(OTHER_APP);
      const { section, client } = await openSection();
      await read(client);
      expect(within(section).getByTestId("live-view-slot")).toHaveTextContent(
        waits,
      );
      expect(opened).toHaveLength(0);

      holding(APP_ID);
      await readAgain(client);
      await connected(opened);
      const live = await watching(section);
      expect(within(live).getByRole("status")).toHaveTextContent(SUBMITS);
    },
  );

  it.each([
    ["no lease yet", null],
    ["a submit lease that names no application", "apply_submit"],
    ["a fill", "apply_fill"],
  ])("says it waits with %s", async (_, purpose) => {
    const opened = fakeScreens();
    fakeApply({ application: fakeApplication("approved"), answers: filled() });
    if (purpose) holding(null, purpose);
    const { section, client } = await openSection();
    await read(client);
    expect(
      await within(section).findByTestId("live-view-slot"),
    ).toHaveTextContent(WAITS);
    expect(within(section).queryByTestId("live-screen")).toBeNull();
    expect(opened).toHaveLength(0);
    expect(
      within(section).getByRole("button", { name: "Cancel application" }),
    ).toBeEnabled();
  });

  it.each([
    ["host_pace", PACED],
    [
      "browser_queue",
      "Waiting for the browser, which is busy with another task. The live view shows here once it is free.",
    ],
    [
      "browser_unavailable",
      "The browser cannot be reached just now. The app tries again by itself.",
    ],
    [null, WAITS],
  ])(
    "says what an approved form waits for from its needs (%s)",
    async (needs, sentence) => {
      fakeApply({
        application: fakeApplication("approved", { needs }),
        answers: filled(),
      });
      const { section, client } = await openSection();
      await read(client);
      const slot = await within(section).findByTestId("live-view-slot");
      expect(slot).toHaveTextContent(sentence);
      expect(slot.textContent.includes("spaces out")).toBe(
        needs === "host_pace",
      );
    },
  );

  it.each([
    [
      "One click Apply's agent after its first send act",
      fakeApplication("submitting", { mode: "direct" }),
      "apply_agent",
      "The assistant is sending the form. It may still fill a step or two first.",
    ],
    [
      "Review first's agent while it fills",
      fakeApplication("filling", { mode: "review" }),
      "apply_review",
      "The assistant is filling the form. Then you check what it filled and confirm.",
    ],
  ])(
    "shows %s with Use the browser myself, never the wait",
    async (_, application, purpose, sentence) => {
      const opened = fakeScreens();
      fakeApply({ application, answers: filled() });
      holding(APP_ID, purpose);
      const { section } = await openSection();
      const view = await connected(opened);
      const live = await watching(section);
      expect(within(live).getByRole("status")).toHaveTextContent(sentence);
      expect(view.screen.viewOnly).toBe(true);
      expect(
        within(section).getByRole("button", {
          name: "Use the browser myself",
        }),
      ).toBeEnabled();
      expect(section.textContent).not.toMatch(/spaces out|Its result shows/);
      expect(section.textContent).not.toMatch(SEPARATOR);
    },
  );

  it.each(["approved", "submitting"])(
    "shows Review first's agent watch only once the person confirmed (%s)",
    async (state) => {
      const opened = fakeScreens();
      fakeApply({
        application: fakeApplication(state, { mode: "review" }),
        answers: filled(),
      });
      holding(APP_ID, "apply_review");
      const { section } = await openSection();
      const view = await connected(opened);
      const live = await watching(section);
      expect(within(live).getByRole("status")).toHaveTextContent(
        "The app sends the form you confirmed. The assistant then reads the site's answer.",
      );
      expect(view.screen.viewOnly).toBe(true);
      for (const name of ["Use the browser myself", "Keyboard"]) {
        expect(within(section).queryByRole("button", { name })).toBeNull();
      }
      expect(
        within(section).queryByLabelText("Type into your browser"),
      ).toBeNull();
    },
  );

  it("shows a held item's own lease after its hold, never another application's", async () => {
    const opened = fakeScreens();
    const api = fakeApply({
      application: fakeApplication("held", { mode: "full_auto" }),
      answers: filled(),
    });
    api.detail = {
      hold_until: "2026-10-15T08:20:00Z",
      now: "2026-10-15T08:21:00Z",
    };
    holding(OTHER_APP);
    const { section, client } = await openSection();
    expect(
      await within(section).findByText(
        /checks everything once more, then submits it now/,
      ),
    ).toBeInTheDocument();
    await read(client);
    expect(within(section).getByTestId("live-view-slot")).toHaveTextContent(
      HOLD_WAITS,
    );
    expect(opened).toHaveLength(0);

    holding(APP_ID);
    await readAgain(client);
    await connected(opened);
    const live = await watching(section);
    expect(within(live).getByRole("status")).toHaveTextContent(SUBMITS);
    expect(
      within(section).queryByRole("button", { name: "Use the browser myself" }),
    ).toBeNull();
    expect(
      within(section).getAllByRole("button", { name: "Cancel application" }),
    ).toHaveLength(1);
  });

  it("opens no browser for an application sent by e-mail", async () => {
    const opened = fakeScreens();
    fakeApply({ application: fakeApplication("approved", { ats: "email" }) });
    holding(APP_ID);
    const { section } = await openSection();
    expect(await within(section).findByText(/Approved\./)).toBeInTheDocument();
    expect(within(section).queryByTestId("live-view-slot")).toBeNull();
    expect(opened).toHaveLength(0);
  });
});

describe("one click Apply (issue #738)", () => {
  it("says Apply sends the form when the review box is unticked, and starts with mode apply", async () => {
    const api = fakeApply({ application: null });
    const { user, section } = await openSection();
    const line = await within(section).findByTestId("apply-mode-line");
    expect(line).toHaveTextContent(
      "The assistant fills the form and sends it. You can watch it live here.",
    );
    expect(
      within(line).getByRole("link", { name: "Change it in Settings" }),
    ).toHaveAttribute("href", "/settings/applications");
    expect(
      within(section).queryByRole("button", { name: "Apply (Review first)" }),
    ).toBeNull();
    expect(
      within(section).getByRole("button", { name: "Apply myself" }),
    ).toBeEnabled();
    await user.click(within(section).getByRole("button", { name: "Apply" }));
    await waitFor(() => {
      expect(api.starts).toEqual([{ mode: "apply" }]);
    });
    expect(api.application?.mode).toBe("direct");
    expect(section.textContent).not.toMatch(SEPARATOR);
  });

  it("keeps Apply disabled until the apply settings are read", async () => {
    const api = fakeApply({ application: null });
    let release = () => {};
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    server.use(
      http.get("*/api/apply/settings", async () => {
        await held;
        return HttpResponse.json({
          ...defaultApplySettings,
          review_before_send: false,
        });
      }),
    );
    const { user, section } = await openSection();
    expect(
      await within(section).findByTestId("apply-mode-pending"),
    ).toHaveTextContent("Reading your apply settings");
    const apply = within(section).getByRole("button", { name: "Apply" });
    expect(apply).toBeDisabled();
    await user.click(apply);
    expect(api.starts).toEqual([]);
    release();
    expect(
      await within(section).findByTestId("apply-mode-line"),
    ).toHaveTextContent("The assistant fills the form and sends it.");
    await waitFor(() => {
      expect(
        within(section).getByRole("button", { name: "Apply" }),
      ).toBeEnabled();
    });
    await user.click(within(section).getByRole("button", { name: "Apply" }));
    await waitFor(() => {
      expect(api.starts).toEqual([{ mode: "apply" }]);
    });
  });

  it("keeps Apply disabled and offers a retry when the apply settings fail", async () => {
    const api = fakeApply({ application: null });
    let fail = true;
    server.use(
      http.get("*/api/apply/settings", () =>
        fail
          ? HttpResponse.json({ detail: "unavailable" }, { status: 503 })
          : HttpResponse.json({
              ...defaultApplySettings,
              review_before_send: true,
            }),
      ),
    );
    const { user, section } = await openSection();
    const pending = await within(section).findByText(
      /Your apply settings could not be read, so Apply waits\./,
      undefined,
      { timeout: 5000 },
    );
    expect(
      within(section).getByRole("button", { name: "Apply" }),
    ).toBeDisabled();
    expect(pending.textContent).not.toMatch(SEPARATOR);
    fail = false;
    await user.click(
      within(pending).getByRole("button", { name: "Try again" }),
    );
    expect(
      await within(section).findByTestId("apply-mode-line"),
    ).toHaveTextContent(
      "The assistant fills the form, then you check it and send it.",
    );
    expect(
      within(section).getByRole("button", { name: "Apply" }),
    ).toBeEnabled();
    expect(api.starts).toEqual([]);
  });

  it("says the person checks the form when the review box is ticked, and still starts with mode apply", async () => {
    const api = fakeApply({ application: null, reviewBeforeSend: true });
    const { user, section } = await openSection();
    expect(
      await within(section).findByTestId("apply-mode-line"),
    ).toHaveTextContent(
      "The assistant fills the form, then you check it and send it.",
    );
    await user.click(within(section).getByRole("button", { name: "Apply" }));
    await waitFor(() => {
      expect(api.starts).toEqual([{ mode: "apply" }]);
    });
    expect(api.application?.mode).toBe("review");
  });

  it("follows a direct fill live and says it sends it by itself", async () => {
    fakeApply({ application: fakeApplication("filling", { mode: "direct" }) });
    const { section } = await openSection();
    expect(
      await within(section).findByText(
        "The assistant is filling the form. It sends it by itself once it is filled.",
      ),
    ).toBeInTheDocument();
    expect(within(section).getByTestId("live-view-slot")).toBeInTheDocument();
  });

  it("checks a filled direct form with no Approve and submit and no Reject", async () => {
    fakeApply({
      application: fakeApplication("ready", { mode: "direct" }),
      answers: filled().slice(0, 2),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText("Checking the form before sending it."),
    ).toBeInTheDocument();
    for (const name of ["Approve and submit", "Reject"]) {
      expect(within(section).queryByRole("button", { name })).toBeNull();
    }
    expect(
      within(section).getByRole("button", { name: "Cancel application" }),
    ).toBeInTheDocument();
    expect(within(section).queryByRole("textbox")).toBeNull();
  });

  it("says Sending the form while the direct form is sent", async () => {
    fakeApply({
      application: fakeApplication("submitting", { mode: "direct" }),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText("Sending the form."),
    ).toBeInTheDocument();
    expect(
      within(section).queryByRole("button", { name: "Approve and submit" }),
    ).toBeNull();
  });

  it("says Sent with what was sent once a direct form is submitted", async () => {
    const api = fakeApply({
      application: fakeApplication("submitted", {
        mode: "direct",
        submitted_at: "2026-10-15T08:02:30Z",
      }),
      answers: filled().slice(0, 2),
    });
    api.screenshots.push({
      id: "shot-after",
      kind: "after",
      created_at: "2026-10-15T08:02:30Z",
    });
    const { section } = await openSection();
    expect(await within(section).findByText(/^Sent\./)).toBeInTheDocument();
    expect(
      await within(section).findByRole("img", {
        name: "The page after the click",
      }),
    ).toBeInTheDocument();
    expect(
      within(section).getByRole("list", { name: "Fields filled" }),
    ).toHaveTextContent("Harald");
    expect(
      within(section).queryByRole("button", { name: "Approve and submit" }),
    ).toBeNull();
    expect(section.textContent).not.toMatch(SEPARATOR);
  });

  it("asks for the person in a direct fill and says it goes on by itself", async () => {
    fakeApply({
      application: fakeApplication("needs_person", {
        mode: "direct",
        needs: "captcha",
      }),
    });
    const { section } = await openSection();
    expect(
      await within(section).findByText(
        /captcha.*When you are done, the assistant goes on and sends it by itself\./,
      ),
    ).toBeInTheDocument();
  });

  it.each([
    [
      "email_review",
      "This posting asks for an application by e-mail, and the app never sends mail by itself, so it waits for you.",
    ],
    [
      "review_only_site",
      "The app does not send this site's form by itself yet, so you check it and send it.",
    ],
    [
      "a_code_this_page_does_not_know",
      "The app stopped before sending it, so you check it and send it.",
    ],
  ])(
    "says in words why a form handed back to review waits (%s), and offers Approve",
    async (code, sentence) => {
      fakeApply({
        application: fakeApplication("ready", {
          mode: "review",
          error_code: code,
        }),
        answers: filled().slice(0, 2),
      });
      const { section } = await openSection();
      expect(
        await within(section).findByText(`Why it waits for you: ${sentence}`),
      ).toBeInTheDocument();
      expect(
        await within(section).findByRole("button", {
          name: "Approve and submit",
        }),
      ).toBeInTheDocument();
      expect(section.textContent).not.toContain(code);
      expect(section.textContent).not.toMatch(SEPARATOR);
    },
  );

  it("shows no reason on a plain Review first form", async () => {
    fakeApply({
      application: fakeApplication("ready"),
      answers: filled().slice(0, 2),
    });
    const { section } = await openSection();
    await within(section).findByRole("button", { name: "Approve and submit" });
    expect(within(section).queryByText(/Why it waits for you/)).toBeNull();
  });
});

describe("Review first filled by the apply agent (A20)", () => {
  it("shows the agent's list to confirm, never a filled form that is never read", async () => {
    const api = fakeApply({ application: fakeApplication("ready") });
    Object.assign(api.detail, {
      review_agent: true,
      filled: {
        fields: [
          { step: "Your details", label: "Name", kind: "text", value: "Alex" },
        ],
        submit: "Submit application",
        fields_hash: "ab".repeat(32),
      },
    });
    const { section } = await openSection();
    expect(
      await within(section).findByRole("button", { name: "Confirm and send" }),
    ).toBeVisible();
    expect(within(section).queryByText("Loading the filled form")).toBeNull();
    // Its one approval is Confirm and send: the status line says confirm, the same word.
    expect(section).toHaveTextContent(
      "Nothing is sent until you click Confirm and send.",
    );
    expect(section).not.toHaveTextContent("until you approve");
  });
});

describe("two fills of the person at once on the job page", () => {
  it("shows this application's window and takes over that window, never the other fill's", async () => {
    const { opened, takeovers } = fakeWindows();
    const fill = (id: string, application: string, slot: number) => ({
      id,
      purpose: "apply_fill",
      automation: true,
      state: "active",
      wait_reason: null,
      wait_host: null,
      wait_deadline: null,
      started_at: "2026-10-15T08:30:00Z",
      active_s: 12,
      max_s: 900,
      application_id: application,
      slot,
    });
    const other = fill(
      "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d",
      "00000000-0000-4000-9000-0000000000a2",
      0,
    );
    const mine = fill("2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e", APP_ID, 1);
    server.use(
      http.get("*/api/browser", () =>
        HttpResponse.json({
          ...FREE,
          holder: "you",
          lease: other,
          slots: [other, mine],
        }),
      ),
    );
    fakeApply({ application: fakeApplication("filling") });
    const { user, section } = await openSection();
    await waitFor(() => {
      expect(opened).toHaveLength(1);
    });
    expect(
      windowIn(opened, within(section).getByTestId("live-view-slot")),
    ).toBe(1);
    act(() => {
      opened[0]?.events.connect();
    });
    await user.click(
      await within(section).findByRole("button", {
        name: "Use the browser myself",
      }),
    );
    await waitFor(() => {
      expect(takeovers).toEqual([1]);
    });
  });
});
