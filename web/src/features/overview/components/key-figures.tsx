import { CircleAlert, CircleCheck, List, Send } from "lucide-react";
import { useId } from "react";
import { Link } from "react-router";

import { KeyFigure, type Delta } from "@/components/blocks/key-figure";
import { Skeleton } from "@/components/ui/skeleton";
import { useRecentApplications } from "@/features/apply/api/use-recent-applications";
import { useQueue, useQueueCount } from "@/features/apply/api/use-queue";
import { EMPTY_FILTERS } from "@/features/jobs/helpers/filters";
import { formatCount } from "@/lib/format";

import { usePostingCount } from "../api/use-overview";
import {
  jobsLink,
  OPEN_FILTERS,
  ofToday,
  SENT_FILTERS,
  sentToday,
  waitingSinceToday,
} from "../helpers/overview";

/** A read: its value, or that it is still on its way, or that it failed. */
type Read = { data: number | undefined; isError: boolean };

/** Today's change as a pill: "+3", tinted as good news, or as work for the person. */
function today(
  count: number | undefined,
  more: "good" | "bad",
): Delta | undefined {
  if (count === undefined) return undefined;
  return { text: `+${formatCount(count)}`, tone: count ? more : "neutral" };
}

function value(read: Read) {
  if (read.data !== undefined) return formatCount(read.data);
  if (read.isError)
    return (
      <span className="text-lg font-medium text-muted-foreground">
        Not read
      </span>
    );
  return (
    <Skeleton
      aria-label="Loading"
      className="my-1.5 h-8 w-20 bg-foreground/10"
    />
  );
}

/**
 * The four key figures, each with today's change and leading to the list it counts: the postings
 * (found today), those open to apply (found today), the applications sent (sent today) and those
 * waiting for the person (started today). A figure that could not be read says so; the next
 * read of the page tries again.
 */
export function KeyFigures({ now }: { now: Date }) {
  const id = useId();
  const postings = usePostingCount(EMPTY_FILTERS);
  const postingsToday = usePostingCount(ofToday(EMPTY_FILTERS, now));
  const open = usePostingCount(OPEN_FILTERS);
  const openToday = usePostingCount(ofToday(OPEN_FILTERS, now));
  const sent = usePostingCount(SENT_FILTERS);
  const recent = useRecentApplications();
  const waiting = useQueueCount();
  const queue = useQueue();
  const figures = [
    {
      label: "Postings",
      to: "/jobs",
      icon: List,
      read: postings,
      delta: today(postingsToday.data, "good"),
      note: "found today",
    },
    {
      label: "Open to apply",
      to: jobsLink(OPEN_FILTERS),
      icon: CircleCheck,
      read: open,
      delta: today(openToday.data, "good"),
      note: "found today",
    },
    {
      label: "Applications sent",
      to: jobsLink(SENT_FILTERS),
      icon: Send,
      read: sent,
      delta: today(recent.data && sentToday(recent.data, now), "good"),
      note: "sent today",
    },
    {
      label: "Waiting for you",
      to: "/applications",
      icon: CircleAlert,
      read: waiting,
      delta: today(
        queue.data && waitingSinceToday(queue.data.items, now),
        "bad",
      ),
      note: "started today",
    },
  ];
  return (
    <section aria-labelledby={id} className="@container">
      <h2 id={id} className="sr-only">
        Key figures
      </h2>
      <ul className="grid grid-cols-2 gap-3 sm:gap-3.5 @2xl:grid-cols-4">
        {figures.map((figure) => (
          <li key={figure.label} className="flex">
            <Link
              to={figure.to}
              className="flex flex-1 rounded-xl outline-none transition-shadow hover:ring-2 hover:ring-border focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              <KeyFigure
                className="flex-1"
                label={figure.label}
                icon={figure.icon}
                value={value(figure.read)}
                delta={figure.delta}
                note={figure.delta ? figure.note : undefined}
              />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
