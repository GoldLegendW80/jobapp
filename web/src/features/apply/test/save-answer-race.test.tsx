import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { createQueryClient } from "@/lib/query";
import { fakeAnswer, leftAnswer } from "@/test/apply";
import { queueItem } from "@/test/apply-queue";
import { server } from "@/test/server";

import {
  approvalKey,
  getApproval,
  type Answer,
  type Approval,
} from "../api/apply-api";
import { useApplicationActions } from "../api/use-application-actions";
import { useQueueCardActions } from "../api/use-queue-card-actions";
import type { QueueItem } from "../api/queue-api";

const ETHNICITY = "hispanic";
const BEFORE = "a".repeat(64);
const SAVED = "b".repeat(64);
// The form after the answer and a later change of the fill, as a read after the save shows it.
const LATER = "c".repeat(64);

function approval(value: string | null, hash: string): Approval {
  const answer: Answer =
    value === null
      ? leftAnswer(ETHNICITY, "Are you Hispanic or Latino?", { kind: "select" })
      : fakeAnswer(ETHNICITY, "Are you Hispanic or Latino?", value, {
          kind: "select",
          source: "person",
          you_answer: true,
        });
  return {
    state: "ready",
    dry_run: false,
    answers_hash: hash,
    documents: { cv: { number: 2 }, letter: { number: 3 } },
    screenshots: [],
    answers: [answer],
  };
}

/**
 * The api as a12 met it: a read of the approval that starts before the answer is committed
 * answers after the save did, with the form as it was before; a read that starts after it
 * answers the form as it is now (`now`).
 */
function racingApi(now: string) {
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let committed = false;
  const api = { release: () => {}, reads: 0 };
  server.use(
    http.get("*/api/applications/:id/approval", async () => {
      api.reads += 1;
      if (committed) return HttpResponse.json(approval("Yes", now));
      const before = HttpResponse.json(approval(null, BEFORE));
      await held;
      return before;
    }),
    http.put("*/api/applications/:id/answers/:key", () => {
      committed = true;
      return HttpResponse.json(approval("Yes", SAVED));
    }),
  );
  api.release = release;
  return api;
}

const readAgain = (client: ReturnType<typeof createQueryClient>, id: string) =>
  client
    .query({
      queryKey: approvalKey(id),
      queryFn: ({ signal }) => getApproval(id, signal),
      staleTime: 0,
    })
    .catch(() => undefined);

const shown = (client: ReturnType<typeof createQueryClient>, id: string) =>
  client.getQueryData<Approval>(approvalKey(id));

type Save = {
  mutateAsync: (input: { answer: Answer; value: string }) => Promise<unknown>;
};

const HOOKS: Array<[string, (item: QueueItem) => Save]> = [
  [
    "on the Applications page",
    (item) =>
      useQueueCardActions(item, {
        article: { current: null },
        onLeave: vi.fn(),
        onStaleForm: vi.fn(),
      }).save,
  ],
  [
    "in a posting's Apply section",
    (item) => useApplicationActions(item.posting_id, item.id).save,
  ],
];

/** The hook's save beside the approval as the page reads it. */
function render(item: QueueItem, useSave: (item: QueueItem) => Save) {
  const client = createQueryClient();
  client.setQueryData(approvalKey(item.id), approval(null, BEFORE));
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const { result } = renderHook(
    () => {
      useQuery({
        queryKey: approvalKey(item.id),
        queryFn: ({ signal }) => getApproval(item.id, signal),
      });
      return useSave(item);
    },
    { wrapper },
  );
  return { client, result };
}

const ANSWER = approval(null, BEFORE).answers[0] as Answer;

describe.each(HOOKS)("an answer saved %s", (_where, useSave) => {
  it("is not put back by a read that started before it was committed", async () => {
    const item = queueItem(1, "needs_person");
    const api = racingApi(SAVED);
    const { client, result } = render(item, useSave);
    const reading = readAgain(client, item.id);

    await result.current.mutateAsync({ answer: ANSWER, value: "Yes" });
    api.release();
    await reading;

    await waitFor(() => {
      expect(shown(client, item.id)?.answers[0]?.value).toBe("Yes");
    });
  });

  it("reads the form again when a read was in flight, which may be newer", async () => {
    const item = queueItem(2, "needs_person");
    const api = racingApi(LATER);
    const { client, result } = render(item, useSave);
    const reading = readAgain(client, item.id);

    await result.current.mutateAsync({ answer: ANSWER, value: "Yes" });
    api.release();
    await reading;

    await waitFor(() => {
      expect(shown(client, item.id)?.answers_hash).toBe(LATER);
    });
    expect(shown(client, item.id)?.answers[0]?.value).toBe("Yes");
  });

  it("keeps the save's form with no read in flight, and reads nothing", async () => {
    const item = queueItem(3, "needs_person");
    const api = racingApi(LATER);
    const { client, result } = render(item, useSave);
    const reads = api.reads;

    await result.current.mutateAsync({ answer: ANSWER, value: "Yes" });

    expect(shown(client, item.id)?.answers_hash).toBe(SAVED);
    expect(api.reads).toBe(reads);
  });
});
