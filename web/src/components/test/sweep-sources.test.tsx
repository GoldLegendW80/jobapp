import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { SweepSources } from "@/components/shared/jobs/sweep-sources";
import type { SweepSource } from "@/features/jobs/api/sweeps-api";

function source(fields: Partial<SweepSource>): SweepSource {
  return {
    kind: "linkedin",
    query: "",
    location: null,
    host: "www.linkedin.com",
    result_pages: 1,
    found: 0,
    new: 0,
    skipped_by_rule: 0,
    items_skipped: 0,
    error: null,
    ...fields,
  };
}

// LinkedIn searched through its public job search (owner, 2026-10-30) is one of the job sites;
// a deleted company board's entry (mode api, any other kind) stays out.
it("lists LinkedIn's public job search with its searches and leaves a deleted board out", () => {
  render(
    <SweepSources
      sources={[
        source({
          mode: "api",
          phase: "done",
          outcome: "complete",
          found: 3,
          new: 2,
          searches: 1,
          searched: [{ title: "GenAI Engineer", place: null }],
          other_contract: 2,
        }),
        source({ mode: "api", kind: "ashby", host: null, found: 9, new: 9 }),
      ]}
    />,
  );
  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(1);
  expect(items[0]).toHaveTextContent(
    "LinkedIn: 1 search ran: GenAI Engineer. 3 postings found: 2 new postings kept. 2 postings of a contract you did not choose left out.",
  );
});

it("says in plain words that LinkedIn asked the app to slow down", () => {
  render(
    <SweepSources
      sources={[
        source({
          mode: "api",
          phase: "done",
          outcome: "partial",
          reason: "linkedin_rate_limited",
          error: "linkedin_rate_limited",
          found: 1,
          new: 1,
        }),
        source({
          mode: "api",
          phase: "done",
          reason: "linkedin_searched_once",
          error: "linkedin_searched_once",
          result_pages: 0,
        }),
      ]}
    />,
  );
  const [first, second] = screen.getAllByRole("listitem");
  expect(first).toHaveTextContent(
    "LinkedIn asked the app to slow down, so its search stopped for this time.",
  );
  expect(second).toHaveTextContent(
    "LinkedIn was searched once through its public job search for all your LinkedIn addresses.",
  );
  for (const item of [first, second])
    expect(item?.textContent).not.toMatch(/[–—]| - /);
});

it("says a LinkedIn public search not run yet was not searched this time", () => {
  render(
    <SweepSources
      sources={[source({ mode: "api", phase: "pending", result_pages: 0 })]}
    />,
  );
  expect(screen.getByRole("listitem")).toHaveTextContent(
    "LinkedIn: not searched this time.",
  );
});

// A person not signed in to LinkedIn: the public job search takes the browser search's slot
// (linkedin_guest.fall_back), and LinkedIn is one line, the one of the search that ran.
it("lists LinkedIn once when its public job search ran in place of the browser search", () => {
  render(
    <SweepSources
      sources={[
        source({
          mode: "llm_browser",
          phase: "done",
          outcome: "not_attempted",
          reason: "linkedin_signin",
          error: "linkedin_signin",
          fallback: "guest",
          result_pages: 0,
        }),
        source({
          mode: "api",
          phase: "done",
          outcome: "complete",
          fallback: "guest",
          fallback_after: "linkedin_signin",
          searches: 1,
          searched: [{ title: "engineer", place: "Paris" }],
        }),
      ]}
    />,
  );
  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(1);
  expect(items[0]).toHaveTextContent(
    /^LinkedIn: .*Searched with LinkedIn's public job search/,
  );
});

// The fall back marks the browser entry before the public search's own entry exists.
it("keeps the browser LinkedIn line until the public job search has its own", () => {
  render(
    <SweepSources
      sources={[
        source({
          mode: "llm_browser",
          phase: "done",
          outcome: "not_attempted",
          reason: "linkedin_signin",
          error: "linkedin_signin",
          fallback: "guest",
          result_pages: 0,
        }),
      ]}
    />,
  );
  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(1);
  expect(items[0]).toHaveTextContent(/^LinkedIn: /);
});

// Merged with the company boards, job feeds and alert e-mails (owner, 2026-10-30): LinkedIn's
// public job search stays among the job sites; a board and a feed, also mode api, keep their own
// blocks.
it("keeps LinkedIn's public job search among the job sites beside boards and feeds", () => {
  render(
    <SweepSources
      sources={[
        source({ mode: "api", phase: "done", outcome: "complete", found: 2 }),
        source({
          mode: "api",
          kind: "board",
          host: "boards-api.greenhouse.io",
          query: "greenhouse:examplelabs",
          company: "Example Labs",
          found: 4,
          new: 1,
        }),
        source({
          mode: "api",
          kind: "arbeitnow",
          host: "www.arbeitnow.com",
          found: 5,
          new: 3,
        }),
        source({ mode: "mail", kind: "alerts", host: "mail:indeed", found: 1 }),
      ]}
    />,
  );
  const sites = screen.getByRole("region", {
    name: "Job sites in your browser",
  });
  expect(sites).toHaveTextContent("LinkedIn: ");
  expect(sites).not.toHaveTextContent("Example Labs");
  expect(sites).not.toHaveTextContent("Arbeitnow");
  const boards = screen.getByRole("region", { name: "Company job boards" });
  expect(boards).toHaveTextContent(
    "Example Labs: 4 postings found: 1 new posting kept.",
  );
  expect(boards).not.toHaveTextContent(/matched|read/);
  expect(screen.getByRole("region", { name: "Job feeds" })).toHaveTextContent(
    "Arbeitnow",
  );
});

// browser B25: the app's refusals of a website's agent, counted by rule, in the source's line.
it("says what the app refused of a website's agent, by rule", () => {
  render(
    <SweepSources
      sources={[
        source({
          mode: "llm_browser",
          phase: "done",
          outcome: "failed",
          reason: "search_refused",
          error: "search_refused",
          refusals: { host_not_allowed: 2, boundary: 1 },
        }),
      ]}
    />,
  );
  const item = screen.getByRole("listitem");
  expect(item).toHaveTextContent(
    "The app refused 3 actions (by rule: host_not_allowed 2, boundary 1).",
  );
  expect(item.textContent).not.toMatch(/[–—]| - /);
});

// browser B29: a website's tab closed and opened again is said in its line, never a refusal.
it("says that a website's tab was closed and opened again, and why", () => {
  render(
    <SweepSources
      sources={[
        source({
          mode: "llm_browser",
          phase: "done",
          outcome: "searched",
          found: 2,
          new: 2,
          tab_closed: 1,
          tab_closed_reasons: { memory: 1 },
          tab_closed_mib: [1850],
          media_blocked: true,
        }),
      ]}
    />,
  );
  const item = screen.getByRole("listitem");
  expect(item).toHaveTextContent(
    "The website's tab was closed and opened again once as the browser's memory ran short, at 1,850 MiB, and the search then loaded no images, videos or fonts.",
  );
  expect(item).not.toHaveTextContent("The app refused");
});

// Jobs J30: what happened to what a website reported, in sentences, in place of "found, new".
it("says what a website's reports became, the assistant's count as its own", () => {
  render(
    <SweepSources
      sources={[
        source({
          mode: "llm_browser",
          kind: "welcome_to_the_jungle",
          host: "www.welcometothejungle.com",
          phase: "done",
          outcome: "complete",
          found: 5,
          new: 2,
          outside: 1,
          duplicates: 3,
          unwanted: 1,
          refused: { not_on_opened_page: 1, brand_new_rule: 2 },
          opened_by_app: 1,
          results_read: 80,
        }),
        source({
          mode: "api",
          kind: "board",
          host: "boards-api.greenhouse.io",
          query: "greenhouse:examplelabs",
          company: "Example Labs",
          found: 4,
          new: 1,
          duplicates: 3,
        }),
      ]}
    />,
  );
  const [site, board] = screen.getAllByRole("listitem");
  expect(site).toHaveTextContent(
    "Welcome to the Jungle: 5 postings found: 2 new postings kept, 1 of them outside your criteria; 3 already in your list. " +
      "1 posting set aside by your unwanted titles and places. " +
      "3 refused by the app's check: 1 because the app opened its page and did not find its title there (a security check or a sign in wall may have shown); 2 because the app's check found another problem. " +
      "The app opened 1 posting itself, as the assistant had not. " +
      "The assistant says it read 80 results.",
  );
  expect(site).not.toHaveTextContent("brand_new_rule");
  expect(site?.textContent).not.toMatch(/[–—]| - /);
  expect(board).toHaveTextContent(
    "Example Labs: 4 postings found: 1 new posting kept; 3 already in your list.",
  );
});
