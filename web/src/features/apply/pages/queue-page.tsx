import { Inbox, Settings2 } from "lucide-react";
import {
  useCallback,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { Link } from "react-router";

import { CountBadge } from "@/components/blocks/count-badge";
import { EmptyState } from "@/components/blocks/empty-state";
import { KeyFigure } from "@/components/blocks/key-figure";
import { LoadError } from "@/components/blocks/load-error";
import { LoadingCard } from "@/components/blocks/loading-card";
import { FitArea, FitTabs } from "@/components/blocks/fit-area";
import { Page } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { Section } from "@/components/blocks/section";
import { Button } from "@/components/ui/button";
import { useTitle } from "@/hooks/use-title";

import { ApplicationBrowsers } from "../components/application-browsers";
import { ApproveAll } from "../components/approve-all";
import { CancelAll } from "../components/cancel-all";
import { EndedApplications } from "../components/ended-applications";
import { GroupTitle } from "../components/group-title";
import { serverOffset } from "../helpers/full-auto-state";
import { FullAutoSummary } from "../components/full-auto-summary";
import { FollowUps } from "../components/follow-ups";
import type { QueueItem } from "../api/queue-api";
import { useQueue } from "../api/use-queue";
import { QueueCard } from "../components/queue-card";
import { isWaiting } from "../helpers/queue-state";
import { endedOf } from "../helpers/queue-groups";
import { useApplySettings } from "../api/use-apply-settings";
import { useRecentApplications } from "../api/use-recent-applications";
import { useFollowUps } from "../api/use-followups";
import { RELAUNCH_LIMIT } from "../api/relaunch-api";
import { RelaunchBar } from "../components/relaunch-bar";
import { RelaunchDialog } from "../components/relaunch-dialog";
import {
  isRelaunchable,
  selectAll,
  type Relaunchable,
} from "../helpers/relaunch-state";

/** The api answers at most this many items. */
const QUEUE_MAX = 200;

/**
 * What the page is for. It promises no review: since one click Apply (owner, 2026-11-01) an Apply
 * click sends the form without one by default, and only what needs the person waits here.
 */
export const INTRO =
  "Your applications. Anything that needs your answer or approval waits here.";
/** Added in Full auto, where a Like is the approval of what passes every check. */
export const FULL_AUTO_INTRO =
  "In Full auto your Like is your approval: the app sends what passes every check as soon as it is filled. You can cancel it here until it is sent.";

/**
 * /applications, Applications (SPEC-apply.md, "Frontend"): the person's applications (of a Like
 * or of an Apply click), their counts first as key figures, then Full auto's day, then one tab
 * per group: Waiting for you, each card's sentence of what happened and its one action; Under
 * way, with the live view of each one the assistant works on in the person's browser and each
 * one's place in line; Ended; and the follow ups. On a window that fits the screen the tabs are as
 * tall as the panel, which scrolls the compact top out of view (owner, 2026-12-28), and the open
 * tab scrolls on its own. The page reads the queue again by itself while
 * something is under way, and keeps the app shell's count in step. A40: a box on each
 * application that can be relaunched (one that may have been sent, failed, not sent or
 * cancelled), the count of the selection and "Relaunch N applications" with its confirmation.
 */
export function QueuePage() {
  useTitle("Applications");
  const title = useRef<HTMLHeadingElement>(null);
  const query = useQueue();
  const settings = useApplySettings();
  const fullAuto = settings.data?.mode_after_like === "full_auto";
  const offset = serverOffset(query.data?.now, query.dataUpdatedAt);

  const items = query.data?.items ?? [];
  const waiting = items.filter(isWaiting);
  const underWay = items.filter((item) => !isWaiting(item));
  const recent = useRecentApplications();
  const ended = query.data && recent.data ? endedOf(recent.data, items) : null;
  const followUps = useFollowUps();
  // Chosen once, on the first data, and never moved by itself: a person watching Under way stays there.
  const [group, setGroup] = useState<string | null>(null);
  if (group === null && query.data) {
    setGroup(waiting.length || !underWay.length ? "waiting" : "under");
  }
  // A card that left the queue by a click hands the focus to the page's title.
  const leave = useCallback(() => {
    title.current?.focus();
  }, []);
  // The answers typed in each card and not saved yet: such a form waits for its own Approve.
  const [unsaved, setUnsaved] = useState<Readonly<Record<string, number>>>({});
  const onUnsaved = useCallback((id: string, count: number) => {
    setUnsaved((old) =>
      (old[id] ?? 0) === count ? old : { ...old, [id]: count },
    );
  }, []);
  // A40: the selection counts only what the page shows as relaunchable now.
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [cut, setCut] = useState(false);
  const [relaunching, setRelaunching] = useState<
    readonly Relaunchable[] | null
  >(null);
  const relaunchable: Relaunchable[] = [
    ...items
      .filter((item) => item.state === "submit_unknown")
      .map((item) => ({
        application: item,
        title: item.title,
        company: item.company,
      })),
    ...(ended ?? [])
      .filter((application) => isRelaunchable(application.state))
      .map((application) => ({ application, title: null, company: null })),
  ];
  const chosen = relaunchable.filter((one) => selected.has(one.application.id));
  const chosenIds = new Set(chosen.map((one) => one.application.id));
  const full = chosen.length >= RELAUNCH_LIMIT;
  const selection = {
    selected: chosenIds,
    full,
    onToggle: (id: string, on: boolean) => {
      setCut(false);
      const next = new Set(chosenIds);
      if (on && !full) next.add(id);
      else next.delete(id);
      setSelected(next);
    },
    onSelectAll: (ids: readonly string[]) => {
      const all = selectAll(chosenIds, ids);
      setSelected(all.next);
      setCut(all.cut);
    },
  };
  const selectOf = (item: QueueItem) =>
    item.state === "submit_unknown"
      ? {
          checked: chosenIds.has(item.id),
          disabled: full && !chosenIds.has(item.id),
          onChange: (on: boolean) => {
            selection.onToggle(item.id, on);
          },
        }
      : undefined;

  return (
    <Page compact>
      <PageHeader
        compact
        titleRef={title}
        title="Applications"
        description={
          <span data-testid="queue-intro">
            {INTRO}
            {fullAuto ? ` ${FULL_AUTO_INTRO}` : null}
          </span>
        }
        actions={
          <Button asChild variant="outline">
            <Link to="/settings/applications">
              <Settings2 aria-hidden="true" />
              Application settings
            </Link>
          </Button>
        }
      />
      <FitArea tall className="gap-2">
        <div className="flex flex-wrap items-start gap-2">
          {query.data ? (
            <QueueFigures
              waiting={waiting.length}
              underWay={underWay.length}
              ended={ended?.length ?? null}
            />
          ) : null}
          <FullAutoSummary on={fullAuto} />
        </div>
        {chosen.length > 0 ? (
          <RelaunchBar
            count={chosen.length}
            cut={cut}
            onClear={() => {
              setSelected(new Set());
              setCut(false);
            }}
            onRelaunch={() => {
              setRelaunching(chosen);
            }}
          />
        ) : null}
        {query.isPending ? (
          <LoadingCard>Loading your queue</LoadingCard>
        ) : query.isError && query.data === undefined ? (
          <LoadError query={query}>The queue could not be loaded.</LoadError>
        ) : query.isError ? (
          <p role="status" className="text-sm text-muted-foreground">
            Could not refresh just now: this may be out of date.
          </p>
        ) : null}
        <FitTabs
          tall
          label="Groups of applications"
          value={group ?? "waiting"}
          onValueChange={setGroup}
          tabs={[
            {
              value: "waiting",
              label: (
                <>
                  Waiting for you
                  {query.data ? (
                    <CountBadge count={waiting.length} words="waiting" />
                  ) : null}
                </>
              ),
              content: query.data ? (
                <ApproveAll items={waiting} unsaved={unsaved}>
                  {({ action, results }) => (
                    <>
                      {/* Before the section, so the results scroll with the cards and survive an empty queue. */}
                      {results}
                      {items.length === 0 ? (
                        <EmptyState
                          icon={Inbox}
                          title="Your queue is empty"
                          description="Like postings on the Jobs page: each application appears here."
                          actions={
                            <Button asChild>
                              <Link to="/jobs">Open Jobs</Link>
                            </Button>
                          }
                        />
                      ) : (
                        <QueueSection
                          title={
                            <GroupTitle
                              label="Waiting for you"
                              count={waiting.length}
                            />
                          }
                          description="Each one says what happened and what you can do."
                          empty="Nothing waits for you."
                          items={waiting}
                          onLeave={leave}
                          offset={offset}
                          onUnsaved={onUnsaved}
                          selectOf={selectOf}
                          actions={action}
                        />
                      )}
                    </>
                  )}
                </ApproveAll>
              ) : null,
            },
            {
              value: "under",
              label: query.data ? (
                <GroupTitle label="Under way" count={underWay.length} />
              ) : (
                "Under way"
              ),
              content: query.data ? (
                <CancelAll items={underWay}>
                  {({ action, results }) => (
                    <>
                      {results}
                      {items.length === 0 ? (
                        <p className="text-sm text-muted-foreground">
                          Nothing is under way.
                        </p>
                      ) : (
                        <QueueSection
                          title={
                            <GroupTitle
                              label="Under way"
                              count={underWay.length}
                            />
                          }
                          description="The app works on these by itself. You can cancel one until it is sent."
                          empty="Nothing is under way."
                          items={underWay}
                          onLeave={leave}
                          offset={offset}
                          actions={action}
                        >
                          <ApplicationBrowsers items={underWay} />
                        </QueueSection>
                      )}
                      {items.length >= QUEUE_MAX ? (
                        <p className="text-sm text-muted-foreground">
                          Only the first {QUEUE_MAX} applications are shown. The
                          next ones appear as these leave the queue.
                        </p>
                      ) : null}
                    </>
                  )}
                </CancelAll>
              ) : null,
            },
            {
              value: "ended",
              label: ended ? (
                <GroupTitle label="Ended" count={ended.length} />
              ) : (
                "Ended"
              ),
              content: query.data ? (
                ended?.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No application has ended yet.
                  </p>
                ) : (
                  <EndedApplications queued={items} selection={selection} />
                )
              ) : null,
            },
            {
              value: "follow-ups",
              label: "Follow ups",
              content:
                followUps.data?.enabled && followUps.data.items.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No follow up is due or waits.
                  </p>
                ) : (
                  <FollowUps />
                ),
            },
          ]}
        />
      </FitArea>
      <RelaunchDialog
        picked={relaunching}
        onClose={() => {
          setRelaunching(null);
        }}
        onRelaunched={() => {
          setSelected(new Set());
          setCut(false);
        }}
      />
    </Page>
  );
}

/** One group of the queue, its applications as item cards; `children` come before them, and
 * `actions` on the group's whole (Approve all, Cancel all) sit by its title. */
function QueueSection({
  title,
  description,
  empty,
  items,
  onLeave,
  offset,
  onUnsaved,
  selectOf,
  actions,
  children,
}: {
  title: ReactNode;
  description: string;
  empty: string;
  items: QueueItem[];
  onLeave: () => void;
  offset: number;
  onUnsaved?: (id: string, count: number) => void;
  selectOf?: (item: QueueItem) => ComponentProps<typeof QueueCard>["select"];
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <Section title={title} description={description} actions={actions}>
      {children}
      {items.length > 0 ? (
        <ul className="flex flex-col gap-4">
          {items.map((item) => (
            <li key={item.id}>
              <QueueCard
                item={item}
                onLeave={onLeave}
                offset={offset}
                onUnsavedChange={onUnsaved}
                select={selectOf?.(item)}
              />
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">{empty}</p>
      )}
    </Section>
  );
}

/** The count of each group at a glance, on one line; Ended once the person's applications are read. */
function QueueFigures({
  waiting,
  underWay,
  ended,
}: {
  waiting: number;
  underWay: number;
  ended: number | null;
}) {
  return (
    <div className="grid min-w-0 flex-[3_1_30rem] grid-cols-3 gap-2">
      <KeyFigure compact label="Waiting for you" value={waiting} />
      <KeyFigure compact label="Under way" value={underWay} />
      <KeyFigure
        compact
        label="Ended"
        value={
          ended ?? (
            <span className="text-sm font-normal text-muted-foreground">
              Not read yet
            </span>
          )
        }
      />
    </div>
  );
}
