/**
 * Calls of the review queue and the Like (SPEC-apply.md, "API"; api/app/apply/queue_router.py).
 * Approve and the answers are A6's routes, in apply-api.ts: every decision of the queue goes
 * through the same gate as the job page's Apply section.
 */
import { z } from "zod";

import { request } from "@/lib/api";

import { applicationSchema } from "./apply-api";

const TIMEOUT_MS = 15_000;

const documentCheckSchema = z.object({
  number: z.number().int().nullable(),
  fit: z.string().nullable(),
  corrections: z.number().int(),
});
export type DocumentCheck = z.infer<typeof documentCheckSchema>;

const queueItemSchema = applicationSchema.extend({
  company: z.string(),
  title: z.string(),
  shot_id: z.string().nullable(),
  left: z.number().int(),
  required_left: z.number().int(),
  documents: z.record(z.string(), documentCheckSchema),
  documents_review: z.boolean(),
  reason: z
    .object({ code: z.string(), sentence: z.string().nullable() })
    .nullable(),
  // A28: the person's other applications to the same company, in the api's sentences.
  same_company: z.array(z.string()).optional(),
  // A Full auto rehearsal waiting for "Does this look right?".
  rehearsal: z.boolean().optional(),
  hold_until: z.string().nullable().optional(),
  // Review first's apply agent (A20): confirmed on the job page, where its list is.
  review_agent: z.boolean().optional(),
  // A37: "Let the assistant apply" is offered.
  assistant_apply: z.boolean().optional(),
  stepped: z.boolean().optional(),
  // A26: a queued item's place in the person's line for the browser (1: the next).
  place: z.number().int().nullable().optional(),
});
export type QueueItem = z.infer<typeof queueItemSchema>;

const queueSchema = z.object({
  items: z.array(queueItemSchema),
  waiting_on_you: z.number().int(),
  now: z.string().optional(),
});
export type Queue = z.infer<typeof queueSchema>;

const countSchema = z.object({ waiting_on_you: z.number().int() });
const needsCountSchema = z.object({ needs_you: z.number().int().default(0) });

const summarySchema = z.object({
  since: z.string(),
  submitted: z.number().int(),
  held: z.number().int(),
  sent_to_review: z.array(
    z.object({
      code: z.string(),
      sentence: z.string().nullable(),
      count: z.number().int(),
    }),
  ),
});
export type Summary = z.infer<typeof summarySchema>;

const rejectedSchema = z.object({
  application: applicationSchema,
  posting_status: z.string(),
});

const likedSchema = z.object({
  application: applicationSchema,
  documents: z.array(z.string()),
});
export type Liked = z.infer<typeof likedSchema>;

/** Invalidating this prefix reads the queue and the shell's count again. */
export const queueKey = ["apply", "queue"] as const;
export const queueListKey = [...queueKey, "list"] as const;
export const queueCountKey = [...queueKey, "count"] as const;
export const summaryKey = [...queueKey, "summary"] as const;
/** Under the queue's prefix: whatever refreshes the queue refreshes the app shell's dot. */
export const needsCountKey = [...queueKey, "needs"] as const;

const id = encodeURIComponent;

export const getQueue = (signal?: AbortSignal): Promise<Queue> =>
  request("/apply/queue", {
    signal,
    timeoutMs: TIMEOUT_MS,
    validate: (body) => queueSchema.parse(body),
  });

export const getQueueCount = async (signal?: AbortSignal): Promise<number> => {
  const count = await request("/apply/queue/count", {
    signal,
    timeoutMs: TIMEOUT_MS,
    validate: (body) => countSchema.parse(body),
  });
  return count.waiting_on_you;
};

/** How many of the person's applications need them (the app shell's dot). */
export const getNeedsCount = async (signal?: AbortSignal): Promise<number> => {
  const count = await request("/apply/queue/count", {
    signal,
    timeoutMs: 15_000,
    validate: (body) => needsCountSchema.parse(body),
  });
  return count.needs_you;
};

/** Reject the filled form; with `skipPosting` the posting also moves to Skipped. */
export const rejectQueued = (applicationId: string, skipPosting: boolean) =>
  request(`/apply/queue/${id(applicationId)}/reject`, {
    method: "POST",
    body: { skip_posting: skipPosting },
    timeoutMs: TIMEOUT_MS,
    validate: (body) => rejectedSchema.parse(body),
  });

/** The Like: the application is created at once in Review first, or the api says why not (409). */
export const likePosting = (postingId: string): Promise<Liked> =>
  request(`/postings/${id(postingId)}/like`, {
    method: "POST",
    timeoutMs: TIMEOUT_MS,
    validate: (body) => likedSchema.parse(body),
  });

/** Full auto today: submitted, held, sent to review and why. */
export const getSummary = (signal?: AbortSignal): Promise<Summary> =>
  request("/apply/summary", {
    signal,
    timeoutMs: TIMEOUT_MS,
    validate: (body) => summarySchema.parse(body),
  });

const readyResultSchema = z.object({
  application_id: z.string(),
  approved: z.boolean(),
  state: z.string().nullable(),
  code: z.string().nullable(),
  detail: z.string().nullable(),
});
export type ReadyResult = z.infer<typeof readyResultSchema>;
const approvedReadySchema = z.object({
  results: z.array(readyResultSchema),
  approved: z.number().int(),
  left_out: z.number().int(),
});
export type ApprovedReady = z.infer<typeof approvedReadySchema>;

/**
 * Approve all ready: the person's approval of exactly the items the confirmation named, each
 * with the hash of the form it showed. The api runs each through the same gate as Approve and
 * submit, one at a time, and answers per item; an item that changed since is left out.
 */
export const approveReady = (
  items: readonly { id: string; answersHash: string }[],
): Promise<ApprovedReady> =>
  request("/apply/queue/approve", {
    method: "POST",
    body: {
      items: items.map((one) => ({
        application_id: one.id,
        answers_hash: one.answersHash,
      })),
    },
    // One gate decision per item: a long list takes longer than one approval.
    timeoutMs: TIMEOUT_MS + items.length * 2_000,
    validate: (body) => approvedReadySchema.parse(body),
  });

/** The answer to a rehearsal's "Does this look right?": Yes sends it to the queue, ready. */
export const answerRehearsal = (applicationId: string, answer: "yes" | "no") =>
  request(`/applications/${id(applicationId)}/rehearsal`, {
    method: "POST",
    body: { answer },
    timeoutMs: TIMEOUT_MS,
    validate: (body) => applicationSchema.parse(body),
  });
