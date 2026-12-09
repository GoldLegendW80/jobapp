import { http, HttpResponse } from "msw";

import type { Answer, Application } from "@/features/apply/api/apply-api";

import { agentWaitRoutes, agentWaitState } from "./agent-wait";
import { defaultApplySettings, server } from "./server";

export const APP_ID = "00000000-0000-4000-9000-0000000000a1";

export function fakeApplication(
  state: string,
  overrides: Partial<Application> = {},
): Application {
  return {
    id: APP_ID,
    posting_id: "00000000-0000-4000-9000-000000000001",
    mode: "review",
    dry_run: false,
    state,
    ats: "greenhouse",
    form_url: "https://boards.example.org/robotics/jobs/1",
    attempt: 1,
    needs: null,
    error_code: null,
    created_at: "2026-10-15T08:00:00Z",
    updated_at: "2026-10-15T08:01:12Z",
    submitted_at: null,
    ...overrides,
  };
}

export function fakeAnswer(
  key: string,
  label: string,
  value: unknown,
  overrides: Partial<Answer> = {},
): Answer {
  return {
    field_key: key,
    label,
    kind: "text",
    value,
    source: "identity",
    required: false,
    approved: false,
    you_answer: false,
    ...overrides,
  };
}

export const leftAnswer = (
  key: string,
  label: string,
  overrides: Partial<Answer> = {},
) =>
  fakeAnswer(key, label, null, {
    source: "left",
    you_answer: true,
    ...overrides,
  });

/**
 * A fake of the apply routes the Apply section calls, in memory. `application` and `answers` are
 * changed by a test to move the run on; every write is recorded. An answer saved through PUT
 * becomes the person's and changes the hash, as the api does. `reviewBeforeSend` is the person's
 * review box: an Apply (mode `apply`) starts a `review` application when it is ticked, else a
 * `direct` one, as the api decides.
 */
export function fakeApply(initial: {
  application: Application | null;
  answers?: Answer[];
  reviewBeforeSend?: boolean;
}) {
  const state = {
    application: initial.application,
    answers: initial.answers ?? [],
    reviewBeforeSend: initial.reviewBeforeSend ?? false,
    /** The body of every POST that started an application. */
    starts: [] as { mode: string }[],
    version: 1,
    documents: {
      cv: {
        version_id: "v-cv",
        number: 3,
        fit: null,
        pages: 1,
        corrections: 0,
      },
      letter: {
        version_id: "v-letter",
        number: 2,
        fit: null,
        pages: 1,
        corrections: 0,
      },
    } as Record<string, unknown>,
    screenshots: [
      { id: "shot-before", kind: "before", created_at: "2026-10-15T08:01:00Z" },
    ] as { id: string; kind: string; created_at: string }[],
    events: [
      { at: "2026-10-15T08:00:00Z", kind: "created", data: {} },
      { at: "2026-10-15T08:01:00Z", kind: "filled", data: {} },
    ] as { at: string; kind: string; data: Record<string, unknown> }[],
    /** What the detail adds: a Full auto hold's end, the server's time, the assistant's ask (A25). */
    detail: {} as Record<string, unknown>,
    /** A25: what the question and messages routes received, and their switches. */
    agent: agentWaitState(),
    started: 0,
    startRefusal: null as { detail: string; code: string } | null,
    /** What the answer of a start says beside the application (A28: `same_company`). */
    startWarnings: [] as { code: string; sentence: string }[],
    puts: [] as { field: string; body: unknown }[],
    approves: [] as string[],
    decisions: [] as string[],
    /** What each decision call sent, in the same order: null for none. */
    decisionBodies: [] as unknown[],
    /** How many times the approval was read, and a gate that holds its answer while set. */
    reads: 0,
    hold: null as Promise<void> | null,
    /** The next decision (reject, cancel, submitted, retry) answers 409 with this refusal. */
    decisionRefusal: null as {
      detail: string;
      code: string;
      state?: string;
    } | null,
    /** The next approve answers 409 stale with these answers. */
    stale: null as { answers: Answer[] } | null,
    hash: () => `hash-${state.version}`,
    /** The approval view, as GET approval and PUT answers both answer it. */
    view: () => ({
      state: state.application?.state ?? "queued",
      dry_run: false,
      answers_hash: state.hash(),
      answers: state.answers,
      documents: state.documents,
      screenshots: state.screenshots,
    }),
  };
  server.use(
    ...agentWaitRoutes(
      (id) =>
        state.application?.id === id
          ? { application: state.application, detail: state.detail }
          : null,
      state.agent,
    ),
    http.get("*/api/applications", () =>
      HttpResponse.json({
        items: state.application ? [state.application] : [],
      }),
    ),
    http.get("*/api/applications/:id/approval", async () => {
      state.reads += 1;
      if (state.hold) await state.hold;
      return HttpResponse.json(state.view());
    }),
    http.get("*/api/applications/:id", () =>
      HttpResponse.json({
        ...state.application,
        events: state.events,
        ...state.detail,
      }),
    ),
    http.get("*/api/apply/settings", () =>
      HttpResponse.json({
        ...defaultApplySettings,
        review_before_send: state.reviewBeforeSend,
      }),
    ),
    http.post("*/api/postings/:id/applications", async ({ request }) => {
      const body = (await request.json()) as { mode: string };
      state.starts.push(body);
      if (state.startRefusal) {
        return HttpResponse.json(
          { ...state.startRefusal, application_id: null },
          { status: 409 },
        );
      }
      state.started += 1;
      const mode =
        body.mode === "apply"
          ? state.reviewBeforeSend
            ? "review"
            : "direct"
          : body.mode;
      state.application = fakeApplication("queued", { mode });
      return HttpResponse.json(
        { ...state.application, warnings: state.startWarnings },
        { status: 201 },
      );
    }),
    http.put(
      "*/api/applications/:id/answers/:field",
      async ({ params, request }) => {
        const body = (await request.json()) as { value: unknown };
        const field = String(params.field);
        state.puts.push({ field, body });
        state.answers = state.answers.map((one) =>
          one.field_key === field
            ? {
                ...one,
                value: body.value,
                source: "person",
                you_answer: false,
              }
            : one,
        );
        state.version += 1;
        return HttpResponse.json(state.view());
      },
    ),
    http.post("*/api/applications/:id/approve", async ({ request }) => {
      const body = (await request.json()) as { answers_hash: string };
      state.approves.push(body.answers_hash);
      if (state.stale) {
        state.answers = state.stale.answers;
        state.version += 1;
        state.stale = null;
        return HttpResponse.json(
          {
            detail: "The form changed.",
            code: "stale",
            answers_hash: state.hash(),
            answers: state.answers,
          },
          { status: 409 },
        );
      }
      state.application = fakeApplication("approved");
      return HttpResponse.json(state.application);
    }),
    http.post("*/api/applications/:id/:action", async ({ params, request }) => {
      const action = String(params.action);
      state.decisions.push(action);
      const sent = await request.text();
      state.decisionBodies.push(sent ? (JSON.parse(sent) as unknown) : null);
      if (state.decisionRefusal) {
        const refusal = state.decisionRefusal;
        state.decisionRefusal = null;
        return HttpResponse.json(refusal, { status: 409 });
      }
      const next: Record<string, string> = {
        reject: "cancelled",
        cancel:
          state.application?.state === "submitting"
            ? "submit_unknown"
            : "cancelled",
        "not-sent": "cancelled",
        submitted: "submitted",
        retry: "ready",
        // A30: the person's Try again in one click, One click Apply's own run again.
        "not-sent-retry": "queued",
        // A37: "Let the assistant apply", the item queued for the apply agent.
        assistant: "queued",
      };
      // The api's codes of the person's Cancel and of their "It was not sent" (A24).
      const codes: Record<string, string> = {
        cancel: "cancelled_by_person",
        "not-sent": "not_sent",
      };
      state.application = fakeApplication(next[action] ?? "failed", {
        error_code: codes[action] ?? null,
      });
      return HttpResponse.json(state.application);
    }),
  );
  return state;
}
