import { ChevronDown } from "lucide-react";
import { useId } from "react";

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
 * today, as one box in the row of key figures, the reasons folded under the line.
 */
export function FullAutoSummary({ on }: { on: boolean }) {
  const id = useId();
  const query = useQueueSummary();
  const summary = query.data;
  if (!summary) return null;
  const line = summaryLine(summary);
  if (!line && !on) return null;
  const reasons =
    summary.sent_to_review.length > 0 ? (
      <ul
        aria-label="Why they were sent to you"
        className="flex list-disc flex-col gap-1 pl-5 text-muted-foreground"
      >
        {summary.sent_to_review.map((one) => (
          <li key={one.code}>
            {reasonLine({ code: one.code, sentence: one.sentence })}{" "}
            <span className="tabular-nums">({one.count})</span>
          </li>
        ))}
      </ul>
    ) : null;
  return (
    <section
      aria-labelledby={id}
      data-slot="key-figure"
      className="flex min-w-0 flex-[2_1_20rem] flex-col gap-1 rounded-xl border bg-card px-3 py-1.5 text-sm text-card-foreground"
    >
      <p className="flex flex-wrap items-baseline gap-x-3">
        <span id={id} className="text-muted-foreground">
          Full auto today
        </span>
        <span>{line ? `${line}.` : "Nothing yet today."}</span>
      </p>
      {reasons ? (
        <Collapsible>
          <CollapsibleTrigger className="group flex w-fit items-center gap-1 rounded-md text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50">
            Why they were sent to you
            <ChevronDown
              aria-hidden="true"
              className="size-4 transition-transform group-data-[state=open]:rotate-180"
            />
          </CollapsibleTrigger>
          <CollapsibleContent className="pt-1">{reasons}</CollapsibleContent>
        </Collapsible>
      ) : null}
    </section>
  );
}
