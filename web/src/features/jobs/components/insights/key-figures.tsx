import { Inbox, MessageSquareReply, Send, Users } from "lucide-react";

import { KeyFigure } from "@/components/blocks/key-figure";
import { formatCount } from "@/lib/format";

import type { Insights } from "../../api/insights-api";
import { rateText } from "../../helpers/insights";

/** A rate as a large figure, or its words in the body size when there are too few to say one. */
function rate(value: number | null) {
  return value === null ? (
    <span className="text-[15px] font-medium">{rateText(value)}</span>
  ) : (
    rateText(value)
  );
}

/**
 * Where the search stands, first and largest: the postings found, the applications sent, and the
 * answer and interview rates of those applications.
 */
export function InsightsFigures({ funnel }: { funnel: Insights["funnel"] }) {
  return (
    <section
      aria-label="Where your search stands"
      className="grid grid-cols-2 gap-3 lg:grid-cols-4"
    >
      <KeyFigure
        label="Postings found"
        value={formatCount(funnel.found)}
        icon={Inbox}
      />
      <KeyFigure
        label="Applications"
        value={formatCount(funnel.applied)}
        icon={Send}
        note={`${formatCount(funnel.waiting)} waiting for an answer`}
      />
      <KeyFigure
        label="Answer rate"
        value={rate(funnel.answer_rate)}
        icon={MessageSquareReply}
      />
      <KeyFigure
        label="Interview rate"
        value={rate(funnel.interview_rate)}
        icon={Users}
      />
    </section>
  );
}
