import { Separator } from "@/components/ui/separator";
import { cn } from "@/lib/utils";

import {
  inlineParts,
  postingBlocks,
  type PostingBlock,
} from "@/features/jobs/helpers/posting-blocks";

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
                {block.ordered ? item.marker : "•"}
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

/** A posting's text as the page it came from reads (jobs J50): a heading above each section,
 * lists with their marks, paragraphs. The job page and the deck's posting sheet both show it. */
export function PostingBlocks({
  text,
  className,
  testId,
}: {
  text: string;
  className?: string;
  testId?: string;
}) {
  return (
    <div
      data-testid={testId}
      className={cn("flex flex-col gap-3 break-words", className)}
    >
      {postingBlocks(text).map((block, index) => (
        <Block key={index} block={block} />
      ))}
    </div>
  );
}
