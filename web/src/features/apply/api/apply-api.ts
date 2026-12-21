/**
 * Calls of the apply module that the job page's Apply section makes (SPEC-apply.md, "API"; the
 * routes of api/app/apply/router.py and approval_router.py). Bodies are checked with zod. States,
 * sources and event kinds are read as plain strings: a value a newer api adds still renders (with
 * a fallback label) instead of failing the whole section.
 */
import { z } from "zod";

import { API_BASE, isApiError, request } from "@/lib/api";

const TIMEOUT_MS = 15_000;

export const applicationSchema = z.object({
  id: z.string().min(1),
  posting_id: z.string().min(1),
  mode: z.string(),
  dry_run: z.boolean(),
  state: z.string(),
  ats: z.string(),
  form_url: z.string(),
  attempt: z.number().int(),
  needs: z.string().nullable(),
  error_code: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
  submitted_at: z.string().nullable(),
  // A30: what the run of a `submit_unknown` recorded of its send (api send_doubt), on the detail
  // and the queue's items; the page matches no sentence. `send_case_arm` names that run: the one
  // click sends it back, and the api refuses it once another run ended.
  send_case: z.string().nullable().optional(),
  send_case_arm: z.number().int().nullable().optional(),
  // A37: a Review first application left on `submit_not_designated` with nothing filled: the api
  // offers "Let the assistant apply" (api apply/assistant.py), and the page asks nothing else.
  offers_assistant: z.boolean().optional(),
  // Agents A15: a queued application whose credential waits for its usage limit's reset.
  resumes_at: z.string().nullable().optional(),
  // A49: when Apply by itself starts this failed item's posting again; null when it will not.
  starts_again_at: z.string().nullable().optional(),
});
export type Application = z.infer<typeof applicationSchema>;

const warningSchema = z.object({ code: z.string(), sentence: z.string() });
const startedSchema = applicationSchema.extend({
  warnings: z.array(warningSchema),
});
export type Started = z.infer<typeof startedSchema>;

const applicationListSchema = z.object({ items: z.array(applicationSchema) });

const eventSchema = z.object({
  at: z.string(),
  kind: z.string(),
  data: z.record(z.string(), z.unknown()),
});
export type ApplicationEvent = z.infer<typeof eventSchema>;

// One click Apply's open question (A19): a fixed sentence with the field's label and the host,
// `kind` fact or action. A25: the apply agent's ask (`said_by` assistant), its sentence the
// assistant's own words, `kind` what it asks for, `until` the end of the wait, `live` while the
// run waits.
const questionSchema = z.object({
  sentence: z.string(),
  label: z.string(),
  host: z.string(),
  kind: z.string(),
  // Asked after a control that may have sent the form: the answer is a Try again.
  after_send: z.boolean().optional(),
  said_by: z.string().optional(),
  until: z.string().nullable().optional(),
  live: z.boolean().optional(),
});
export type Question = z.infer<typeof questionSchema>;

// A25: the asks of the application's runs, the person's answers and messages, in order, with who
// said each. A code given is a fixed line of the api, never the code.
const chatLineSchema = z.object({
  at: z.string().nullable(),
  who: z.string(),
  kind: z.string(),
  text: z.string(),
  // How an ask ended: answer, browser, person_late, run_ended, interrupted or cancelled.
  end: z.string().nullable().optional(),
  // A person's message: whether the run has read it (with the answer of a tool call).
  read: z.boolean().nullable().optional(),
});
export type ChatLine = z.infer<typeof chatLineSchema>;

// Review first with the apply agent (A20): every field it filled, by step, as its acts recorded.
const filledFieldSchema = z.object({
  step: z.string(),
  label: z.string(),
  kind: z.string(),
  value: z.string(),
  chosen: z.string().nullable().optional(),
});
export type FilledField = z.infer<typeof filledFieldSchema>;
const filledSchema = z.object({
  fields: z.array(filledFieldSchema),
  submit: z.string(),
  fields_hash: z.string().nullable(),
});
export type Filled = z.infer<typeof filledSchema>;
const chosenSchema = z.object({
  label: z.string(),
  value: z.string(),
  why: z.string(),
});
export type Chosen = z.infer<typeof chosenSchema>;

const detailSchema = applicationSchema.extend({
  events: z.array(eventSchema),
  review_agent: z.boolean().optional(),
  filled: filledSchema.nullable().optional(),
  chosen: z.array(chosenSchema).optional(),
  summary: z.string().nullable().optional(),
  question: questionSchema.nullable().optional(),
  chat: z.array(chatLineSchema).optional(),
  // One click Apply's agent may have sent it: Try again runs the agent once more.
  agent: z.boolean().optional(),
  // The end of a Full auto hold and the server's time, for the countdown.
  hold_until: z.string().nullable().optional(),
  now: z.string().optional(),
  // Why it started by itself: "Applied by itself: combined score 92, your threshold 90."
  started_by: z.string().nullable().optional(),
});
export type ApplicationDetail = z.infer<typeof detailSchema>;

const answerSchema = z.object({
  field_key: z.string(),
  label: z.string(),
  kind: z.string(),
  value: z.unknown(),
  source: z.string(),
  required: z.boolean(),
  approved: z.boolean(),
  you_answer: z.boolean(),
  max_chars: z
    .union([z.literal(998), z.literal(5000), z.literal(10000)])
    .optional(),
  left_reason: z.string().nullable().optional(),
  // The choices of a select field, when the api lists them.
  options: z.array(z.string()).nullable().optional(),
  // A field left for the person: "Remember this answer for next forms" offered ticked ("on"),
  // offered unticked because the question names the company ("off"), or not offered.
  remember: z.enum(["on", "off"]).nullable().optional(),
});
export type Answer = z.infer<typeof answerSchema>;

const approvalSchema = z.object({
  email: z
    .object({
      written_by: z.string(),
      issues: z.array(
        z.object({
          id: z.string(),
          code: z.string(),
          start: z.number(),
          end: z.number(),
        }),
      ),
    })
    .nullable()
    .optional(),
  state: z.string(),
  dry_run: z.boolean(),
  answers_hash: z.string(),
  answers: z.array(answerSchema),
  documents: z.record(
    z.string(),
    z.object({
      version_id: z.string().nullable().optional(),
      number: z.number().nullable().optional(),
      fit: z.unknown().optional(),
      pages: z.number().nullable().optional(),
      corrections: z.number().optional(),
    }),
  ),
  screenshots: z.array(
    z.object({ id: z.string(), kind: z.string(), created_at: z.string() }),
  ),
});
export type Approval = z.infer<typeof approvalSchema>;
export type ApprovalDocument = Approval["documents"][string];

/** The answer of a refusal: a sentence for the person, a code, and for `stale` the current form. */
const refusalSchema = z.object({
  detail: z.string(),
  code: z.string(),
  state: z.string().nullable().optional(),
  answers_hash: z.string().nullable().optional(),
  answers: z.array(answerSchema).nullable().optional(),
});
export type Refusal = z.infer<typeof refusalSchema>;

export const applicationsKey = (postingId: string) =>
  ["apply", "posting", postingId] as const;
export const applicationKey = (id: string) => ["apply", "detail", id] as const;
export const approvalKey = (id: string) => ["apply", "approval", id] as const;

const id = encodeURIComponent;

/** The person's newest applications, for the Jobs list's rows (at most the api's 200). */
export const RECENT_LIMIT = 200;
export const recentApplicationsKey = ["apply", "recent"] as const;

export const recentApplications = async (
  signal?: AbortSignal,
): Promise<Application[]> => {
  const list = await request(`/applications?limit=${String(RECENT_LIMIT)}`, {
    signal,
    timeoutMs: TIMEOUT_MS,
    validate: (body) => applicationListSchema.parse(body),
  });
  return list.items;
};

/** The newest application of a posting, or none. */
export const latestApplication = async (
  postingId: string,
  signal?: AbortSignal,
): Promise<Application | null> => {
  const list = await request(
    `/applications?posting_id=${id(postingId)}&limit=1`,
    {
      signal,
      timeoutMs: TIMEOUT_MS,
      validate: (body) => applicationListSchema.parse(body),
    },
  );
  return list.items[0] ?? null;
};

export const getApplication = (
  applicationId: string,
  signal?: AbortSignal,
): Promise<ApplicationDetail> =>
  request(`/applications/${id(applicationId)}`, {
    signal,
    timeoutMs: TIMEOUT_MS,
    validate: (body) => detailSchema.parse(body),
  });

export const getApproval = (
  applicationId: string,
  signal?: AbortSignal,
): Promise<Approval> =>
  request(`/applications/${id(applicationId)}/approval`, {
    signal,
    timeoutMs: TIMEOUT_MS,
    validate: (body) => approvalSchema.parse(body),
  });

/**
 * Apply (issue #738): the server reads the person's "Let me review each filled form before it is
 * sent" box and answers an application of mode `direct` (the assistant fills the form and the
 * apply gate sends it, the click being the approval) or `review` (the fill stops for Approve).
 * `review` asks for Review first whatever the box; `manual` is Apply myself (the person fills and
 * sends it in the live view, A9).
 */
export const startApplication = (
  postingId: string,
  mode: "apply" | "review" | "manual" = "apply",
): Promise<Started> =>
  request(`/postings/${id(postingId)}/applications`, {
    method: "POST",
    body: { mode },
    timeoutMs: TIMEOUT_MS,
    validate: (body) => startedSchema.parse(body),
  });

const decide = (applicationId: string, action: string, body?: unknown) =>
  request(`/applications/${id(applicationId)}/${action}`, {
    method: "POST",
    body,
    timeoutMs: TIMEOUT_MS,
    validate: (answer) => applicationSchema.parse(answer),
  });

/** Approve and submit exactly the form the hash covers. */
export const approveApplication = (
  applicationId: string,
  answersHash: string,
  confirmedEmailRecipient?: string,
  acknowledgedEmailIssues: string[] = [],
) =>
  decide(applicationId, "approve", {
    answers_hash: answersHash,
    ...(confirmedEmailRecipient
      ? {
          confirmed_email_recipient: confirmedEmailRecipient,
          acknowledged_email_issues: acknowledgedEmailIssues,
        }
      : {}),
  });
export const rejectApplication = (applicationId: string) =>
  decide(applicationId, "reject");
export const cancelApplication = (applicationId: string) =>
  decide(applicationId, "cancel");
/** "It was sent": the person confirms what the app could not. */
export const confirmSubmitted = (applicationId: string) =>
  decide(applicationId, "submitted");
/** "It was not sent": the person's own word ends it, and they may apply again (A24). */
export const notSentApplication = (applicationId: string) =>
  decide(applicationId, "not-sent");

const cancelResultSchema = z.object({
  application_id: z.string(),
  stopped: z.boolean(),
  state: z.string().nullable(),
  code: z.string().nullable(),
  detail: z.string().nullable(),
});
export type CancelResult = z.infer<typeof cancelResultSchema>;
const cancelledAllSchema = z.object({
  results: z.array(cancelResultSchema),
  stopped: z.number().int(),
  left_out: z.number().int(),
});
export type CancelledAll = z.infer<typeof cancelledAllSchema>;

/**
 * Cancel all (A24): exactly the applications the confirmation named, each through the same
 * cancel as its own button, one at a time; the api answers per item.
 */
export const cancelAll = (
  applicationIds: readonly string[],
): Promise<CancelledAll> =>
  request("/apply/queue/cancel", {
    method: "POST",
    body: { application_ids: applicationIds },
    timeoutMs: TIMEOUT_MS + applicationIds.length * 1_000,
    validate: (body) => cancelledAllSchema.parse(body),
  });
/** Confirm and send (A20): the list of filled fields the hash covers, exactly as shown. */
export const confirmApplication = (applicationId: string, fieldsHash: string) =>
  decide(applicationId, "confirm", { fields_hash: fieldsHash });
/**
 * "It was not sent, try again" (A30): the person's Try again in one click, when the assistant
 * reported that it sent nothing, or waited at a sign in or account page before it filled
 * anything, in the run the page showed (`arm`); the api refuses any other case or run.
 */
export const notSentRetryApplication = (applicationId: string, arm: number) =>
  decide(applicationId, "not-sent-retry", { send_case_arm: arm });
/**
 * "Let the assistant apply" (A37): a Review first application left on `submit_not_designated`
 * with nothing filled goes to the apply agent, which ends on the person's Confirm.
 */
export const letAssistantApply = (applicationId: string) =>
  decide(applicationId, "assistant");
/** "Try again": back to the approval, nothing is sent without a new one. */
export const retryApplication = (applicationId: string) =>
  decide(applicationId, "retry");

/**
 * Type or correct one answer before approval, local to this application. The answer
 * changes the form's hash; the api answers with the approval view as it is now, new hash and
 * answers, which the page shows at once.
 */
export const saveAnswer = (
  applicationId: string,
  fieldKey: string,
  value: string | boolean,
): Promise<Approval> =>
  request(`/applications/${id(applicationId)}/answers/${id(fieldKey)}`, {
    method: "PUT",
    body: { value },
    timeoutMs: TIMEOUT_MS,
    validate: (body) => approvalSchema.parse(body),
  });

const rememberedSchema = z.object({
  outcome: z.enum(["saved", "kept"]),
  question: z.string(),
});
export type Remembered = z.infer<typeof rememberedSchema>;

/**
 * Remember this answer for next forms (owner, 2026-11-05): the answer just saved on this form
 * goes to Saved answers, so the next form with the same question is filled with it. A separate
 * call: saving an answer on a form never saves it anywhere else by itself.
 */
export const rememberAnswer = (
  applicationId: string,
  fieldKey: string,
  value: string | boolean,
): Promise<Remembered> =>
  request(`/applications/${id(applicationId)}/remember`, {
    method: "POST",
    body: { field_key: fieldKey, value },
    timeoutMs: TIMEOUT_MS,
    validate: (body) => rememberedSchema.parse(body),
  });

/** One click Apply (A19): the person's answer to the assistant's question; it goes on then. */
export const answerQuestion = (
  applicationId: string,
  answer: string,
  remember: boolean,
): Promise<Application> =>
  request(`/applications/${id(applicationId)}/question`, {
    method: "POST",
    body: { answer, remember },
    timeoutMs: TIMEOUT_MS,
    validate: (body) => applicationSchema.parse(body),
  });

/**
 * A code handed over once (A25): `take` gives it, then nothing. A mutation keeps its variables
 * after the send, so it keeps this holder, emptied, never the code.
 */
export class OnceCode {
  #code: string | null;
  constructor(code: string) {
    this.#code = code;
  }
  take(): string {
    const code = this.#code ?? "";
    this.#code = null;
    return code;
  }
}

/**
 * A25: the code an ask of kind code waits for, alone (`{code}`, no answer, no remember); the api
 * hands it to the browser, which types it on the site, and never stores or repeats it. Its
 * refusals are sentences for the person (422 its form, 409 the wait).
 */
export const giveCode = (
  applicationId: string,
  code: OnceCode,
): Promise<Application> =>
  request(`/applications/${id(applicationId)}/question`, {
    method: "POST",
    body: { code: code.take() },
    timeoutMs: TIMEOUT_MS,
    validate: (body) => applicationSchema.parse(body),
  });

/**
 * A25: the person's message to the apply agent while it works on the application (201 with its
 * line of the chat); 409 when no run works on it, 429 past the rate, 422 for its text.
 */
export const sendMessage = (
  applicationId: string,
  text: string,
): Promise<ChatLine> =>
  request(`/applications/${id(applicationId)}/messages`, {
    method: "POST",
    body: { text },
    timeoutMs: TIMEOUT_MS,
    validate: (body) => chatLineSchema.parse(body),
  });

/** The image is fetched by the browser with the session cookie. */
export const screenshotUrl = (applicationId: string, shotId: string) =>
  `${API_BASE}/applications/${id(applicationId)}/screenshots/${id(shotId)}`;

/** The refusal an api answered with (409), or undefined for any other error. */
export function refusalOf(error: unknown): Refusal | undefined {
  if (!isApiError(error) || error.status !== 409) return undefined;
  const parsed = refusalSchema.safeParse(error.body);
  return parsed.success ? parsed.data : undefined;
}
