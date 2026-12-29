import { ChevronDown } from "lucide-react";
import { useId } from "react";

import { StatusPill } from "@/components/blocks/status-pill";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";

import { useQueueSummary } from "../api/use-queue";
import { summaryLine } from "../helpers/full-auto-state";
import { reasonLine } from "../helpers/queue-state";

/**
 * Full auto's day so far (tasks/apply/todo.md, A13b): submitted, held, and sent to the person for
 * review with each reason's sentence. Shown while Full auto is on, or once anything happened
 * today, as one line in the row of key figures that says whether Full auto is on; Details unfolds
 * `about` (what Full auto does, while it is on) and the reasons.
 */
export function FullAutoSummary({ on, about }: { on: boolean; about: string }) {
  const id = useId();
  const query = useQueueSummary();
  const summary = query.data;
  if (!summary) return null;
  const line = summaryLine(summary);
  if (!line && !on) return null;
  const reasons = summary.sent_to_review;
  return (
    <Collapsible asChild>
      <section
        aria-labelledby={id}
        data-slot="key-figure"
        className="flex min-w-0 flex-[1_1_32rem] flex-col gap-1 rounded-xl border bg-card px-3 py-1.5 text-sm text-card-foreground"
      >
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span id={id} className="text-muted-foreground">
            Full auto today
          </span>
          {/* Whether a Like is an approval now, at a glance: the sentence that says it is folded. */}
          <StatusPill
            tone={on ? "success" : "neutral"}
            className="self-center px-2 py-0"
          >
            {on ? "On" : "Off"}
          </StatusPill>
          <span>{line ? `${line}.` : "Nothing yet today."}</span>
          {on || reasons.length > 0 ? (
            <CollapsibleTrigger
              aria-label="Details"
              title="Details"
              className="group ml-auto flex size-6 items-center justify-center self-center rounded-md text-muted-foreground outline-none hover:bg-secondary hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              <ChevronDown
                aria-hidden="true"
                className="size-4 transition-transform group-data-[state=open]:rotate-180"
              />
            </CollapsibleTrigger>
          ) : null}
        </div>
        <CollapsibleContent className="flex flex-col gap-2 pt-1 text-muted-foreground">
          {on ? <p>{about}</p> : null}
          {reasons.length > 0 ? (
            <ul
              aria-label="Why they were sent to you"
              className="flex list-disc flex-col gap-1 pl-5"
            >
              {reasons.map((one) => (
                <li key={one.code}>
                  {reasonLine({ code: one.code, sentence: one.sentence })}{" "}
                  <span className="tabular-nums">({one.count})</span>
                </li>
              ))}
            </ul>
          ) : null}
        </CollapsibleContent>
      </section>
    </Collapsible>
  );
}
