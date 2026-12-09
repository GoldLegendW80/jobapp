import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";

import { queueItem } from "@/test/apply-queue";

import { QueueCardDocuments } from "../components/queue-card/queue-card-documents";

const LOOK = "Review these documents before approval.";

function shown(state: "ready" | "needs_person") {
  const item = queueItem(1, state, { mode: "review", documents_review: true });
  render(
    <MemoryRouter>
      <QueueCardDocuments item={item} />
    </MemoryRouter>,
  );
}

describe("the documents of a queue card (A32)", () => {
  it("asks a look before the approval of a filled form", () => {
    shown("ready");
    expect(screen.getByText(LOOK)).toBeInTheDocument();
  });

  it("asks no approval of a form that stopped and has no Approve", () => {
    shown("needs_person");
    expect(screen.queryByText(LOOK)).toBeNull();
  });
});
