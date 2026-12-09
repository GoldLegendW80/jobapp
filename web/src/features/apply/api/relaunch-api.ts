/**
 * Relaunch past applications together (apply A40, owner 2026-12-07; api
 * app/apply/relaunch_router.py): the ids the confirmation listed and the mode it chose, one
 * result per application (started as a new one or as its own Try again, or refused with its code
 * and sentence).
 */
import { z } from "zod";

import { request } from "@/lib/api";

/** The api's bound of one click, the bound of Apply to the selected postings. */
export const RELAUNCH_LIMIT = 25;

export type RelaunchMode = "direct" | "review";

const resultSchema = z.object({
  application_id: z.string(),
  started: z.boolean(),
  how: z.enum(["new", "retry"]).nullable().optional(),
  started_id: z.string().nullable().optional(),
  mode: z.string().nullable().optional(),
  state: z.string().nullable().optional(),
  same_company: z.array(z.string()).optional(),
  code: z.string().nullable().optional(),
  detail: z.string().nullable().optional(),
});
export type RelaunchResult = z.infer<typeof resultSchema>;

const relaunchedSchema = z.object({
  results: z.array(resultSchema),
  started: z.number().int(),
  refused: z.number().int(),
});
export type Relaunched = z.infer<typeof relaunchedSchema>;

export interface RelaunchRequest {
  ids: readonly string[];
  mode: RelaunchMode;
}

const TIMEOUT_MS = 20_000;

/** The person's confirmation of exactly the applications listed, in the mode chosen. */
export const relaunchApplications = ({
  ids,
  mode,
}: RelaunchRequest): Promise<Relaunched> =>
  request("/applications/relaunch", {
    method: "POST",
    body: { application_ids: ids, mode },
    // Each item reads its posting and starts in its own transaction.
    timeoutMs: TIMEOUT_MS + ids.length * 2_000,
    validate: (body) => relaunchedSchema.parse(body),
  });
