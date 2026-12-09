import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { useApplyOffer } from "@/features/apply/hooks/use-apply-offer";
import { fakeApplication } from "@/test/apply";
import { makeJob } from "@/test/jobs";
import { renderWithQuery } from "@/test/render";
import { server } from "@/test/server";
import { LISTED_WAITS } from "@/features/jobs/helpers/listed-words";
import type { JobListItem } from "@/features/jobs/api/jobs-api";

function Probe({ job }: { job: JobListItem }) {
  const offer = useApplyOffer(job);
  return (
    <p data-testid="offer">
      {offer.kind === "under-way"
        ? `under-way ${offer.phase}`
        : offer.kind === "hidden"
          ? "hidden"
          : `offer ${offer.waits ?? "ready"}`}
    </p>
  );
}

const job = makeJob(1);
const offer = () => screen.findByTestId("offer");

describe("the conditions of Apply on a posting of a list", () => {
  it("offers the button once the applications and the settings are read", async () => {
    renderWithQuery(<Probe job={job} />);
    expect(await screen.findByText("offer ready")).toBeVisible();
  });

  it("waits for the posting's text when it was seen only in a list", async () => {
    renderWithQuery(
      <Probe job={makeJob(2, { list_url: "https://x.example.org/list" })} />,
    );
    expect(await screen.findByText(`offer ${LISTED_WAITS}`)).toBeVisible();
  });

  it("shows where an application stands instead of the button", async () => {
    server.use(
      http.get("*/api/applications", () =>
        HttpResponse.json({
          items: [fakeApplication("submitted", { posting_id: job.id })],
        }),
      ),
    );
    renderWithQuery(<Probe job={job} />);
    expect(await screen.findByText("under-way submitted")).toBeVisible();
  });

  it("says so when the applications could not be read", async () => {
    server.use(
      http.get("*/api/applications", () =>
        HttpResponse.json({ detail: "down" }, { status: 500 }),
      ),
    );
    renderWithQuery(<Probe job={job} />);
    expect(await offer()).toBeVisible();
    expect(
      await screen.findByText(
        /Your applications could not be read/,
        undefined,
        {
          timeout: 10_000,
        },
      ),
    ).toBeVisible();
  });

  it("hides Apply on LinkedIn until LinkedIn is read and allowed", async () => {
    renderWithQuery(
      <Probe
        job={makeJob(3, { url: "https://www.linkedin.com/jobs/view/123456/" })}
      />,
    );
    expect(await screen.findByText("hidden")).toBeVisible();
  });
});
