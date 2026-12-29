import { QueryClientProvider } from "@tanstack/react-query";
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

const ETHNICITY = "hispanic";

function approval(value: string | null): Approval {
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
    answers_hash: (value === null ? "a" : "b").repeat(64),
    documents: { cv: { number: 2 }, letter: { number: 3 } },
    screenshots: [],
    answers: [answer],
  };
}

/**
 * The api as a12 met it: a read of the approval starts before the answer is committed and
 * answers after the save did, with the form as it was before.
 */
function racingApi() {
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  server.use(
    http.get("*/api/applications/:id/approval", async () => {
      const before = HttpResponse.json(approval(null));
      await held;
      return before;
    }),
    http.put("*/api/applications/:id/answers/:key", () =>
      HttpResponse.json(approval("Yes")),
    ),
  );
  return release;
}

function setup() {
  const client = createQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, wrapper };
}

const readAgain = (client: ReturnType<typeof createQueryClient>, id: string) =>
  client
    .query({
      queryKey: approvalKey(id),
      queryFn: ({ signal }) => getApproval(id, signal),
      staleTime: 0,
    })
    .catch(() => undefined);

const chosen = (client: ReturnType<typeof createQueryClient>, id: string) =>
  client.getQueryData<Approval>(approvalKey(id))?.answers[0]?.value;

describe("an answer saved while the approval is being read again", () => {
  it("keeps the saved answer on the Applications page", async () => {
    const item = queueItem(1, "needs_person");
    const release = racingApi();
    const { client, wrapper } = setup();
    client.setQueryData(approvalKey(item.id), approval(null));
    const { result } = renderHook(
      () =>
        useQueueCardActions(item, {
          article: { current: null },
          onLeave: vi.fn(),
          onStaleForm: vi.fn(),
        }),
      { wrapper },
    );
    const reading = readAgain(client, item.id);

    await result.current.save.mutateAsync({
      answer: approval(null).answers[0] as Answer,
      value: "Yes",
    });
    release();
    await reading;

    await waitFor(() => {
      expect(chosen(client, item.id)).toBe("Yes");
    });
  });

  it("keeps the saved answer in a posting's Apply section", async () => {
    const item = queueItem(2, "needs_person");
    const release = racingApi();
    const { client, wrapper } = setup();
    client.setQueryData(approvalKey(item.id), approval(null));
    const { result } = renderHook(
      () => useApplicationActions(item.posting_id, item.id),
      { wrapper },
    );
    const reading = readAgain(client, item.id);

    await result.current.save.mutateAsync({
      answer: approval(null).answers[0] as Answer,
      value: "Yes",
    });
    release();
    await reading;

    await waitFor(() => {
      expect(chosen(client, item.id)).toBe("Yes");
    });
  });
});
