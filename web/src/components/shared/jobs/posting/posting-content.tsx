import { ExternalLink } from "lucide-react";

import { Section } from "@/components/blocks/section";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import {
  WORDING,
  WORK_MODE_WORDS,
  contractWord,
  readableCode,
} from "@/lib/wording";

import type { JobDetail } from "@/features/jobs/api/jobs-api";
import {
  inlineParts,
  postingBlocks,
  type PostingBlock,
} from "@/features/jobs/helpers/posting-blocks";
import { hostOf } from "@/features/jobs/helpers/text";
import { BadgeHint, FitBadge, StatusBadge } from "../badges";
import { PostingTerms } from "./posting-terms";

/**
 * The posting itself: its status, fit, contract and work mode, its text with the headings, lists
 * and paragraphs of the page it came from, the competencies and gaps behind the fit, and the link
 * to the original.
 */
export function PostingContent({
  job,
  link,
}: {
  job: JobDetail;
  /** The posting's address when it is a safe http(s) one. */
  link: string | null;
}) {
  const workMode = job.work_mode
    ? (WORK_MODE_WORDS[job.work_mode] ?? readableCode(job.work_mode))
    : null;
  return (
    <Section title="Posting">
      <Card>
        <CardContent className="flex flex-col gap-6">
          <div
            data-testid="posting-badges"
            className="flex flex-wrap items-center gap-2"
          >
            <StatusBadge status={job.status} />
            <FitBadge fit={job.fit} overridden={job.fit_overridden} />
            <Badge variant="outline">{contractWord(job.contract_type)}</Badge>
            {workMode ? (
              <BadgeHint hint={WORDING.workMode}>
                <Badge variant="outline">{workMode}</Badge>
              </BadgeHint>
            ) : null}
          </div>
          {job.posting_text?.trim() ? (
            <PostingText text={job.posting_text} />
          ) : (
            <p className="max-w-prose text-sm text-muted-foreground">
              No posting text was saved for this job.
              {job.description ? ` Summary: ${job.description}` : ""}
            </p>
          )}
          <PostingTerms
            label="Competencies"
            terms={job.competencies}
            tone="have"
          />
          <PostingTerms label="Gaps" terms={job.gaps} tone="gap" />
          {job.url ? (
            <p data-testid="posting-link" className="text-sm">
              <span className="text-muted-foreground">Original posting: </span>
              {link ? (
                <a
                  href={link}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-medium underline underline-offset-4"
                >
                  {hostOf(link)}
                  <ExternalLink aria-hidden="true" className="size-3.5" />
                  <span className="sr-only">(opens in a new tab)</span>
                </a>
              ) : (
                <span className="break-all">{job.url}</span>
              )}
            </p>
          ) : null}
        </CardContent>
      </Card>
    </Section>
  );
}

/** Bold markdown as emphasis; every piece is React text, never markup from the posting. */
function Inline({ text }: { text: string }) {
  return inlineParts(text).map((part, index) =>
    part.kind === "strong" ? (
      <strong key={index} className="font-semibold text-foreground">
        {part.text}
      </strong>
    ) : (
      <span key={index}>{part.text}</span>
    ),
  );
}

function Block({ block }: { block: PostingBlock }) {
  switch (block.kind) {
    case "heading":
      return (
        <h3 className="pt-2 text-sm font-semibold text-foreground first:pt-0">
          <Inline text={block.text} />
        </h3>
      );
    case "list": {
      const List = block.ordered ? "ol" : "ul";
      return (
        <List className="flex flex-col gap-1.5 pl-1">
          {block.items.map((item, index) => (
            <li key={index} className="flex gap-2">
              <span
                aria-hidden={block.ordered ? undefined : true}
                className="shrink-0 text-muted-foreground tabular-nums"
              >
                {block.ordered ? item.marker : "\u2022"}
              </span>
              <span className="min-w-0">
                <Inline text={item.text} />
              </span>
            </li>
          ))}
        </List>
      );
    }
    case "rule":
      return <Separator />;
    default:
      return (
        <p className="whitespace-pre-line">
          <Inline text={block.text} />
        </p>
      );
  }
}

/** The posting's text as the page it came from reads (jobs J50): a measure of about 70
 * characters, a heading above each section, lists with their marks. */
function PostingText({ text }: { text: string }) {
  return (
    <div
      data-testid="posting-text"
      className="flex max-w-[70ch] flex-col gap-3 text-sm leading-relaxed break-words text-foreground/90"
    >
      {postingBlocks(text).map((block, index) => (
        <Block key={index} block={block} />
      ))}
    </div>
  );
}
