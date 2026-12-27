import { CircleAlert, ClipboardList, Info, SearchX } from "lucide-react";
import { useParams } from "react-router";

import { EmptyState } from "@/components/blocks/empty-state";
import { LoadError } from "@/components/blocks/load-error";
import { LoadingCard } from "@/components/blocks/loading-card";
import { FitArea, FitColumn } from "@/components/blocks/fit-area";
import { Page } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { ProgressBar } from "@/components/blocks/progress-bar";
import { Section } from "@/components/blocks/section";
import { StatusPill } from "@/components/blocks/status-pill";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { HandoffBanner } from "@/components/shared/browser/handoff-banner";
import { useHandoff } from "@/features/browser/api/use-handoff";
import { LiveBrowser } from "@/components/shared/browser/live-browser";
import { LaterHandoffBanner } from "@/components/shared/browser/later-handoff-banner";
import { useBrowser } from "@/features/browser/api/use-browser";
import { describeError, errorDetail, isApiError } from "@/lib/api";
import { siteProfileProblem, siteProfileStateWord } from "@/lib/wording";
import { autosaveSentence, type ProfileRun } from "../api/site-profile-api";
import {
  useSiteProfileAction,
  useSiteProfileRun,
  useSiteProfileRunCache,
} from "../api/use-site-profile-run";
import { SectionReview } from "../components/site-profile/section-review";
import { SectionScreenshots } from "../components/site-profile/section-screenshots";
import { runTone, sectionsDone } from "../helpers/site-profile-fields";

const TRAIL = [{ to: "/account", label: "Account" }];
const ENDED = ["cancelled", "done", "failed"];

export function SiteProfileRunPage() {
  const { id = "" } = useParams();
  return <SiteProfileRunContent key={id} id={id} />;
}

/**
 * /site-profiles/:id, an item page: a line on what it is for, then the sections to review in the
 * main column, each with its fields table and its Approve and Skip; where the run stands (its
 * state in a pill, the sections done) and the screenshots of the site in the side rail; Stop in
 * the header. On a wide screen the page fits the window and each column scrolls on its own.
 */
function SiteProfileRunContent({ id }: { id: string }) {
  const { handoff: currentHandoff } = useHandoff();
  const query = useSiteProfileRun(id);
  const browser = useBrowser({
    enabled: ["queued", "filling", "saving", "needs_person"].includes(
      query.data?.state ?? "",
    ),
    refetchInterval: 2000,
  });
  const browserReady = browser.isFetchedAfterMount && !browser.isError;
  const handoff = browserReady ? currentHandoff : null;
  const { update, refresh } = useSiteProfileRunCache(id);
  const operation = useSiteProfileAction(id);
  if (query.isPending)
    return (
      <Page>
        <PageHeader trail={TRAIL} title="Complete your profile on a site" />
        <LoadingCard>Loading the completion of your profile.</LoadingCard>
      </Page>
    );
  if (query.error)
    return (
      <Page>
        <PageHeader trail={TRAIL} title="Complete your profile on a site" />
        {isApiError(query.error) && query.error.status === 404 ? (
          <EmptyState
            icon={SearchX}
            title="This request no longer exists"
            description="This request to complete your profile on a site no longer exists. Start a new one from your Account page."
          />
        ) : (
          <LoadError query={query}>
            The completion of your profile could not be loaded.
          </LoadError>
        )}
      </Page>
    );
  const run = query.data;
  const lease =
    browserReady && browser.data?.holder === "you" ? browser.data.lease : null;
  const liveLease =
    lease?.automation &&
    lease.purpose === "profile_edit" &&
    ["active", "waiting_person"].includes(lease.state)
      ? lease
      : null;
  const liveId =
    !handoff && liveLease && ["filling", "saving"].includes(run.state)
      ? liveLease.id
      : null;
  const signinBanner =
    !handoff &&
    run.needs === "signin" &&
    !browser.isFetching &&
    !browser.data?.lease?.automation;
  const openingSignin =
    run.needs === "signin" && !handoff && browser.data?.lease?.automation;
  const waitingOnPerson =
    Boolean(handoff) ||
    signinBanner ||
    openingSignin ||
    run.needs === "autosave_confirmation";
  return (
    <Page fill>
      <PageHeader
        trail={TRAIL}
        title={`Complete your profile on ${run.host}`}
        description={
          <>
            Review each section the assistant fills on this site, then approve
            or skip it. <span className="block break-all">{run.url}</span>
          </>
        }
        actions={
          ENDED.includes(run.state) ? null : (
            <Button
              variant="outline"
              disabled={operation.isPending}
              onClick={() => {
                operation.mutate("cancel");
              }}
            >
              Stop completing my profile on this site
            </Button>
          )
        }
      />
      <FitArea className="lg:grid lg:grid-cols-[minmax(0,1fr)_16rem] lg:grid-rows-[minmax(0,1fr)] lg:gap-x-5 xl:grid-cols-[minmax(0,1fr)_20rem] 2xl:grid-cols-[minmax(0,1fr)_24rem]">
        <FitColumn className="lg:col-start-1 lg:row-start-1">
          {operation.error && (
            <Alert variant="destructive">
              <CircleAlert aria-hidden="true" />
              <AlertDescription>
                {errorDetail(operation.error) ?? describeError(operation.error)}
              </AlertDescription>
            </Alert>
          )}
          {handoff ? <HandoffBanner liveOpen /> : null}
          {signinBanner ? (
            <LaterHandoffBanner
              module="site_profile"
              refId={run.id}
              address={run.url}
            />
          ) : null}
          {openingSignin ? (
            <p role="status" className="text-sm">
              Opening your sign in view.
            </p>
          ) : null}
          {run.needs === "autosave_confirmation" && (
            <Section
              title="Before the assistant starts"
              description="Nothing is typed on the site until you agree."
            >
              <Card>
                <CardContent className="flex flex-col items-start gap-3">
                  <p className="max-w-prose text-sm">{autosaveSentence}</p>
                  <Button
                    disabled={operation.isPending}
                    onClick={() => {
                      operation.mutate("confirm-autosave");
                    }}
                  >
                    I understand, fill empty fields
                  </Button>
                </CardContent>
              </Card>
            </Section>
          )}
          {liveId ? <LiveBrowser key={liveId} person={false} /> : null}
          {run.sections.map((section) => (
            <SectionReview
              key={section.section}
              run={run}
              section={section}
              update={update}
              refresh={refresh}
            />
          ))}
          {run.sections.length === 0 && !liveId && !waitingOnPerson ? (
            <EmptyState
              icon={ClipboardList}
              title={
                ENDED.includes(run.state)
                  ? "Nothing to review"
                  : "No section to review yet"
              }
              description={
                ENDED.includes(run.state)
                  ? "No section of your profile was filled on this site."
                  : run.autosave
                    ? "Each section of the site shows here once the assistant has filled it."
                    : "Each section of the site shows here once the assistant has filled it. Nothing is saved before you approve it."
              }
            />
          ) : null}
        </FitColumn>
        <aside className="flex min-w-0 flex-col gap-4 lg:col-start-2 lg:row-start-1 relative *:shrink-0 lg:min-h-0 lg:overflow-y-auto lg:pr-1">
          <RunAside run={run} />
        </aside>
      </FitArea>
    </Page>
  );
}

/** Where the run stands, why it stopped, and the screenshots of the site. */
function RunAside({ run }: { run: ProfileRun }) {
  const total = run.sections.length;
  const done = sectionsDone(run.sections);
  const shot = run.sections.some((section) =>
    section.screenshots.some(
      (one) => one.kind === "before" || one.kind === "after",
    ),
  );
  return (
    <>
      <Section title="Progress">
        <Card>
          <CardContent className="flex flex-col gap-3">
            <StatusPill
              tone={runTone(run.state)}
              className="rounded-lg px-3 py-1.5 text-sm whitespace-normal"
            >
              <span role="status">{siteProfileStateWord(run.state)}</span>
            </StatusPill>
            {total > 0 ? (
              <ProgressBar
                label="Sections done"
                detail="Saved or skipped"
                value={done}
                max={total}
                valueText={`${done} of ${total}`}
              />
            ) : null}
            {run.error_code && (
              <Alert variant="destructive">
                <CircleAlert aria-hidden="true" />
                <AlertDescription>
                  {siteProfileProblem(run.error_code)}
                </AlertDescription>
              </Alert>
            )}
            {run.autosave && (
              <Alert role="note">
                <Info aria-hidden="true" />
                <AlertDescription>{autosaveSentence}</AlertDescription>
              </Alert>
            )}
          </CardContent>
        </Card>
      </Section>
      {shot ? (
        <Section
          title="On the site"
          description="Each opens full size in a new tab."
        >
          <SectionScreenshots run={run} />
        </Section>
      ) : null}
    </>
  );
}
