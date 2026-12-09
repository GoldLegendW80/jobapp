import { http, HttpResponse } from "msw";

import type { Answer } from "@/features/apply/api/apply-api";
import type { QueueItem, Summary } from "@/features/apply/api/queue-api";

import { agentWaitRoutes, agentWaitState } from "./agent-wait";
import { fakeApplication } from "./apply";
import { server } from "./server";

const WAITING = ["ready", "needs_person", "refused_by_site", "submit_unknown"];

/** An item of the review queue: application `n` of posting `n`, both documents on one page. */
export function queueItem(
  n: number,
  state: string,
  overrides: Partial<QueueItem> = {},
): QueueItem {
  const tail = String(n).padStart(12, "0");
  return {
    ...fakeApplication(state, {
      id: `00000000-0000-4000-a000-${tail}`,
      posting_id: `00000000-0000-4000-9000-${tail}`,
    }),
    company: "Example Robotics",
    title: `Robotics Engineer ${n}`,
    shot_id: null,
    left: 0,
    required_left: 0,
    documents: {
      cv: { number: 3, fit: "one_page", corrections: 0 },
      letter: { number: 2, fit: "one_page", corrections: 0 },
    },
    documents_review: false,
    reason: null,
    ...overrides,
  };
}

type Refusal = { detail: string; code: string };

/**
 * The queue routes and A6's approval routes as the api answers them, in memory: Reject, Cancel
 * and "It was sent" take the item out of the queue, Approve moves it under way, "Try again"
 * brings it back `ready` for a new approval, an answer saved changes the hash. Every write is
 * recorded; `next` makes the next decision answer 409 with that refusal.
 */
export function fakeQueue(
  items: QueueItem[],
  answers: Record<string, Answer[]> = {},
) {
  const state = {
    items,
    answers,
    versions: {} as Record<string, number>,
    reads: 0,
    puts: [] as { id: string; field: string; value: unknown }[],
    approves: [] as { id: string; hash: string }[],
    /** Each Approve all ready, with the items it named. */
    batches: [] as { id: string; hash: string }[][],
    remembers: [] as { id: string; field_key: string; value: unknown }[],
    rejects: [] as { id: string; skip_posting: boolean }[],
    cancels: [] as string[],
    /** The state a Reject answers with (`submit_unknown` after a traced step act). */
    rejectedAs: "cancelled",
    /** "It was sent", "It was not sent" and "Try again", in order. */
    decisions: [] as {
      id: string;
      action:
        "submitted" | "not-sent" | "retry" | "not-sent-retry" | "assistant";
      /** The run the one click named (A30). */
      arm?: unknown;
    }[],
    /** Each Cancel all, with the ids it named. */
    cancelAlls: [] as string[][],
    next: null as Refusal | null,
    /** The next approve answers 409 stale with these answers. */
    stale: null as Answer[] | null,
    /** The server's time the queue answers with (the countdown reads it, not the page's clock). */
    now: undefined as string | undefined,
    mode: "review",
    summary: {
      since: "2026-10-14T00:00:00Z",
      submitted: 0,
      held: 0,
      sent_to_review: [],
    } as Summary,
    rehearsals: [] as { id: string; answer: string }[],
    /** What an item's detail adds (A25: the assistant's `question`, the `chat`, the `events`). */
    details: {} as Record<string, Record<string, unknown>>,
    /** A25: what the question and messages routes received, and their switches. */
    agent: agentWaitState(),
    hash: (id: string) => `hash-${id}-${state.versions[id] ?? 1}`,
    waiting: () =>
      state.items.filter(
        (item) =>
          (WAITING.includes(item.state) &&
            !(item.state === "ready" && item.mode === "full_auto")) ||
          (item.state === "submitting" && item.needs === "agent_waits") ||
          item.rehearsal,
      ).length,
    view: (id: string) => ({
      state: state.items.find((item) => item.id === id)?.state ?? "cancelled",
      dry_run: false,
      answers_hash: state.hash(id),
      answers: state.answers[id] ?? [],
      documents: {
        cv: { version_id: "v-cv", number: 3, fit: "one_page", corrections: 0 },
        letter: {
          version_id: "v-letter",
          number: 2,
          fit: "one_page",
          corrections: 0,
        },
      },
      screenshots: [],
    }),
  };
  const refused = () => {
    const refusal = state.next;
    state.next = null;
    return refusal
      ? HttpResponse.json({ ...refusal, application_id: null }, { status: 409 })
      : null;
  };
  const take = (id: string) => {
    const item = state.items.find((one) => one.id === id)!;
    state.items = state.items.filter((one) => one.id !== id);
    return item;
  };
  // As the api's Cancel (A24): after a send button the item stays, `submit_unknown`.
  const stop = (id: string) => {
    const item = state.items.find((one) => one.id === id);
    if (item?.state === "submitting") {
      state.items = state.items.map((one) =>
        one.id === id
          ? {
              ...one,
              state: "submit_unknown",
              error_code: "cancelled_by_person",
            }
          : one,
      );
      return fakeApplication("submit_unknown", {
        id,
        error_code: "cancelled_by_person",
      });
    }
    take(id);
    return fakeApplication("cancelled", {
      id,
      error_code: "cancelled_by_person",
    });
  };
  server.use(
    ...agentWaitRoutes((id) => {
      const item = state.items.find((one) => one.id === id);
      if (!item) return null;
      state.details[id] ??= {};
      return { application: item, detail: state.details[id] };
    }, state.agent),
    http.get("*/api/apply/queue", () =>
      HttpResponse.json({
        items: state.items,
        waiting_on_you: state.waiting(),
        ...(state.now ? { now: state.now } : {}),
      }),
    ),
    http.get("*/api/apply/summary", () => HttpResponse.json(state.summary)),
    http.get("*/api/applications/:id", ({ params }) => {
      const id = String(params.id);
      const item = state.items.find((one) => one.id === id);
      if (!item)
        return HttpResponse.json(
          { detail: "No such application." },
          { status: 404 },
        );
      return HttpResponse.json({
        ...item,
        events: [],
        now: state.now ?? "2026-10-15T08:02:00Z",
        ...state.details[id],
      });
    }),
    http.get("*/api/apply/settings", () =>
      HttpResponse.json({
        mode_after_like: state.mode,
        full_auto_available: true,
        paused: false,
        min_fit: 80,
        min_fit_chosen: true,
        safety_ceiling: 30,
        company_days: 30,
        show_postings_from: null,
        write_documents_from: null,
        full_auto_since: null,
        review_before_send: false,
      }),
    ),
    http.post(
      "*/api/applications/:id/rehearsal",
      async ({ params, request }) => {
        const id = String(params.id);
        const { answer } = (await request.json()) as { answer: string };
        state.rehearsals.push({ id, answer });
        const refusal = refused();
        if (refusal) return refusal;
        if (answer === "no") {
          take(id);
          return HttpResponse.json(fakeApplication("rehearsed", { id }));
        }
        state.items = state.items.map((item) =>
          item.id === id
            ? { ...item, state: "ready", mode: "review", rehearsal: false }
            : item,
        );
        return HttpResponse.json(
          fakeApplication("ready", { id, posting_id: id }),
        );
      },
    ),
    http.get("*/api/apply/queue/count", () =>
      HttpResponse.json({ waiting_on_you: state.waiting() }),
    ),
    http.post("*/api/apply/queue/:id/reject", async ({ params, request }) => {
      const id = String(params.id);
      const body = (await request.json()) as { skip_posting: boolean };
      state.rejects.push({ id, skip_posting: body.skip_posting });
      const refusal = refused();
      if (refusal) return refusal;
      const item = take(id);
      return HttpResponse.json({
        application: { ...item, state: state.rejectedAs },
        posting_status: body.skip_posting ? "skipped" : "found",
      });
    }),
    http.get("*/api/applications/:id/approval", ({ params }) => {
      state.reads += 1;
      return HttpResponse.json(state.view(String(params.id)));
    }),
    http.put(
      "*/api/applications/:id/answers/:field",
      async ({ params, request }) => {
        const id = String(params.id);
        const field = String(params.field);
        const { value } = (await request.json()) as { value: unknown };
        state.puts.push({ id, field, value });
        state.answers[id] = (state.answers[id] ?? []).map((one) =>
          one.field_key === field
            ? { ...one, value, source: "person", you_answer: false }
            : one,
        );
        state.versions[id] = (state.versions[id] ?? 1) + 1;
        state.items = state.items.map((item) =>
          item.id === id
            ? {
                ...item,
                left: Math.max(0, item.left - 1),
                required_left: Math.max(0, item.required_left - 1),
              }
            : item,
        );
        return HttpResponse.json(state.view(id));
      },
    ),
    http.post("*/api/applications/:id/approve", async ({ params, request }) => {
      const id = String(params.id);
      const { answers_hash } = (await request.json()) as {
        answers_hash: string;
      };
      state.approves.push({ id, hash: answers_hash });
      if (state.stale) {
        state.answers[id] = state.stale;
        state.stale = null;
        state.versions[id] = (state.versions[id] ?? 1) + 1;
        return HttpResponse.json(
          {
            detail:
              "The form or your documents changed since you looked. Check the answers shown now and approve again.",
            code: "stale",
            answers_hash: state.hash(id),
            answers: state.answers[id],
          },
          { status: 409 },
        );
      }
      const refusal = refused();
      if (refusal) return refusal;
      state.items = state.items.map((item) =>
        item.id === id ? { ...item, state: "approved" } : item,
      );
      return HttpResponse.json(
        fakeApplication("approved", { id, posting_id: id }),
      );
    }),
    // Approve all ready: each item as its own approve would answer it; an item named with an old
    // hash, or no longer ready, is left out with the api's sentence.
    http.post("*/api/apply/queue/approve", async ({ request }) => {
      const { items: named } = (await request.json()) as {
        items: { application_id: string; answers_hash: string }[];
      };
      state.batches.push(
        named.map((one) => ({
          id: one.application_id,
          hash: one.answers_hash,
        })),
      );
      const results = named.map(({ application_id: id, answers_hash }) => {
        const item = state.items.find((one) => one.id === id);
        if (item?.state !== "ready")
          return {
            application_id: id,
            approved: false,
            state: item?.state ?? null,
            code: "not_ready",
            detail: "This application is not waiting for your approval.",
          };
        if (answers_hash !== state.hash(id))
          return {
            application_id: id,
            approved: false,
            state: "ready",
            code: "stale",
            detail:
              "The form or your documents changed since you looked. Check the answers shown now and approve again.",
          };
        state.items = state.items.map((one) =>
          one.id === id ? { ...one, state: "approved" } : one,
        );
        return {
          application_id: id,
          approved: true,
          state: "approved",
          code: null,
          detail: null,
        };
      });
      const approved = results.filter((one) => one.approved).length;
      return HttpResponse.json({
        results,
        approved,
        left_out: results.length - approved,
      });
    }),
    http.post(
      "*/api/applications/:id/remember",
      async ({ params, request }) => {
        const body = (await request.json()) as {
          field_key: string;
          value: unknown;
        };
        state.remembers.push({ id: String(params.id), ...body });
        const refusal = refused();
        if (refusal) return refusal;
        return HttpResponse.json({
          outcome: "saved",
          question: body.field_key,
        });
      },
    ),
    http.post("*/api/applications/:id/cancel", ({ params }) => {
      const id = String(params.id);
      state.cancels.push(id);
      const refusal = refused();
      if (refusal) return refusal;
      return HttpResponse.json(stop(id));
    }),
    http.post("*/api/apply/queue/cancel", async ({ request }) => {
      const body = (await request.json()) as { application_ids: string[] };
      state.cancelAlls.push(body.application_ids);
      const results = body.application_ids.map((id) => {
        if (!state.items.some((one) => one.id === id)) {
          return {
            application_id: id,
            stopped: false,
            state: null,
            code: "not_cancellable",
            detail: "This application can no longer be stopped or rejected.",
          };
        }
        const stopped = stop(id);
        return {
          application_id: id,
          stopped: true,
          state: stopped.state,
          code: null,
          detail: null,
        };
      });
      const count = results.filter((one) => one.stopped).length;
      return HttpResponse.json({
        results,
        stopped: count,
        left_out: results.length - count,
      });
    }),
    http.post("*/api/applications/:id/not-sent", ({ params }) => {
      const id = String(params.id);
      state.decisions.push({ id, action: "not-sent" });
      const refusal = refused();
      if (refusal) return refusal;
      take(id);
      return HttpResponse.json(fakeApplication("cancelled", { id }));
    }),
    http.post("*/api/applications/:id/submitted", ({ params }) => {
      const id = String(params.id);
      state.decisions.push({ id, action: "submitted" });
      const refusal = refused();
      if (refusal) return refusal;
      take(id);
      return HttpResponse.json(fakeApplication("submitted", { id }));
    }),
    // A30: "It was not sent, try again", the item back under way for one more run.
    http.post(
      "*/api/applications/:id/not-sent-retry",
      async ({ params, request }) => {
        const id = String(params.id);
        const sent = (await request.json()) as { send_case_arm?: unknown };
        state.decisions.push({
          id,
          action: "not-sent-retry",
          arm: sent.send_case_arm,
        });
        const refusal = refused();
        if (refusal) return refusal;
        state.items = state.items.map((item) =>
          item.id === id
            ? { ...item, state: "queued", send_case: null, send_case_arm: null }
            : item,
        );
        return HttpResponse.json(
          fakeApplication("queued", { id, mode: "direct" }),
        );
      },
    ),
    // A37: "Let the assistant apply", the item queued for the apply agent of Review first.
    http.post("*/api/applications/:id/assistant", ({ params }) => {
      const id = String(params.id);
      state.decisions.push({ id, action: "assistant" });
      const refusal = refused();
      if (refusal) return refusal;
      // As the route: an item that does not offer it answers 409 `not_stuck`.
      if (!state.items.find((item) => item.id === id)?.offers_assistant) {
        return HttpResponse.json(
          { detail: "Not stuck.", code: "not_stuck", application_id: null },
          { status: 409 },
        );
      }
      state.items = state.items.map((item) =>
        item.id === id
          ? { ...item, state: "queued", needs: null, offers_assistant: false }
          : item,
      );
      return HttpResponse.json(
        fakeApplication("queued", { id, mode: "review" }),
      );
    }),
    http.post("*/api/applications/:id/retry", ({ params }) => {
      const id = String(params.id);
      state.decisions.push({ id, action: "retry" });
      const refusal = refused();
      if (refusal) return refusal;
      state.items = state.items.map((item) =>
        item.id === id ? { ...item, state: "ready", mode: "review" } : item,
      );
      return HttpResponse.json(fakeApplication("ready", { id }));
    }),
  );
  return state;
}
