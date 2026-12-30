/**
 * The browser sources of a sweep in its summary (browser B8, `stats.sources` of
 * api/app/browser/sources): per job site read in the person's browser, what it found and what
 * happened to it (jobs J30: kept, outside the criteria, already in the list, set aside, refused,
 * opened by the app, the assistant's own count), and in plain words why it stopped early when it did. A site the sweep never began
 * (`not_started`, after another stopped the sweep's sites) shows only that. The freelance and
 * project feeds of the same list have their own heading and words (opportunities O8).
 */
import { Building2, Globe } from "lucide-react";

import { isFeedKind } from "@/features/opportunities/helpers/sources/source-words";
import { SweepFeeds } from "@/components/shared/jobs/sources/sweep-feeds";

import { SweepJobFeeds } from "@/components/shared/jobs/job-feeds-ui";
import {
  LINKEDIN_TIME_BUDGET,
  SOURCE_PROBLEMS,
  guestSentence,
  leftOutSentence,
  searchesSentence,
  sourceName,
  tabClosedSentence,
} from "@/features/jobs/helpers/labels";
import { listedPagesSentence } from "@/features/jobs/helpers/listed-words";
import { reportedSentences } from "@/features/jobs/helpers/reported-words";
import { plural } from "@/features/jobs/helpers/selection";
import type { SweepSource } from "@/features/jobs/api/sweeps-api";

export function SweepSources({ sources }: { sources: SweepSource[] }) {
  const feeds = sources.filter((source) => isFeedKind(source.kind));
  // The company boards and job feeds (mode api) have their own blocks below; LinkedIn's public
  // job search (mode api, kind linkedin, owner 2026-10-30) is one of the job sites.
  const sites = sources.filter(
    (source) =>
      !isFeedKind(source.kind) &&
      (source.mode !== "api" || source.kind === "linkedin") &&
      !replacedByGuest(source, sources),
  );
  // Company job boards (owner, 2026-10-30): one source each, read through the ATS's API.
  const boards = sources.filter(
    (source) => source.mode === "api" && source.kind === "board",
  );
  return (
    <>
      <BrowserSites sources={sites} />
      <CompanyBoardSources sources={boards} />
      <SweepJobFeeds sources={sources} />
      <SweepFeeds feeds={feeds} />
    </>
  );
}

/** A LinkedIn browser search never started because its public job search took its slot
 * (linkedin_guest.fall_back): once that search has its own line, LinkedIn shows once. */
function replacedByGuest(source: SweepSource, sources: SweepSource[]): boolean {
  return (
    source.kind === "linkedin" &&
    source.mode !== "api" &&
    source.fallback === "guest" &&
    source.outcome === "not_attempted" &&
    sources.some(
      (other) =>
        other.kind === "linkedin" &&
        other.mode === "api" &&
        other.fallback === "guest",
    )
  );
}

/** A board's line, named by its company (frozen with the sweep, else its `<ats>:<board>`):
 * what it found and kept, or why it was not read (its `reason`). Its source entry serves no count
 * of what the board listed before its filters, so the line says what was kept, never "read". */
function boardStatus(source: SweepSource): string {
  if (source.error === "not_started")
    return (
      (source.reason ? SOURCE_PROBLEMS[source.reason] : undefined) ??
      SOURCE_PROBLEMS.not_started ??
      ""
    );
  const found = reportedSentences(source);
  return source.error
    ? `${found} ${SOURCE_PROBLEMS[source.error] ?? "It stopped early."}`
    : found;
}

function CompanyBoardSources({ sources }: { sources: SweepSource[] }) {
  if (!sources.length) return null;
  return (
    <section aria-label="Company job boards" className="flex flex-col gap-1">
      <h3 className="flex items-center gap-1.5 text-sm font-medium">
        <Building2
          aria-hidden="true"
          className="size-4 text-muted-foreground"
        />
        Company job boards
      </h3>
      <ul className="flex flex-col gap-1 text-sm break-words">
        {sources.map((source, index) => (
          <li key={`${source.query}:${String(index)}`}>
            <span className="font-medium">
              {source.company || source.query}
            </span>
            <span className="text-muted-foreground">
              : {boardStatus(source)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function sourceStatus(source: SweepSource): string {
  if (
    (source.mode === "llm_browser" || source.mode === "api") &&
    (source.phase === "pending" ||
      source.outcome === "not_attempted" ||
      source.reason === "interactive_executor_pending")
  ) {
    return "not searched this time.";
  }
  if (source.error === "not_started") return `${SOURCE_PROBLEMS.not_started}`;
  const searches = searchesSentence(source);
  const counts = [
    searches,
    leftOutSentence(source),
    guestSentence(source),
    reportedSentences(source),
    refusalsSentence(source),
    tabClosedSentence(source),
    listedPagesSentence(source.listed_pages),
  ]
    .filter((part) => part !== "")
    .join(" ");
  return source.error ? `${counts} ${problemOf(source, source.error)}` : counts;
}

/** What the app refused of the website's agent, by rule (browser B25), or "". */
function refusalsSentence(source: SweepSource): string {
  const rules = Object.entries(source.refusals ?? {}).filter(([, n]) => n > 0);
  if (!rules.length) return "";
  const total = rules.reduce((sum, [, n]) => sum + n, 0);
  const listed = rules.map(([rule, n]) => `${rule} ${String(n)}`).join(", ");
  return `The app refused ${plural(total, "action")} (by rule: ${listed}).`;
}

/** Why a job site stopped early, in words: LinkedIn's public job search says its own time cap
 * plainly (2026-10-31). */
function problemOf(source: SweepSource, error: string): string {
  if (
    source.mode === "api" &&
    source.kind === "linkedin" &&
    error === "time_budget"
  )
    return LINKEDIN_TIME_BUDGET;
  return SOURCE_PROBLEMS[error] ?? "It stopped early.";
}

function BrowserSites({ sources }: { sources: SweepSource[] }) {
  if (!sources.length) return null;
  return (
    <section
      aria-label="Job sites in your browser"
      className="flex flex-col gap-1"
    >
      <h3 className="flex items-center gap-1.5 text-sm font-medium">
        <Globe aria-hidden="true" className="size-4 text-muted-foreground" />
        Job sites in your browser
      </h3>
      <ul className="flex flex-col gap-1 text-sm break-words">
        {sources.map((source, index) => (
          <li key={`${source.kind}:${source.query}:${index}`}>
            <span className="font-medium">{sourceName(source)}</span>
            <span className="text-muted-foreground">
              : {sourceStatus(source)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
