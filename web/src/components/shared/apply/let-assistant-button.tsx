import { useId } from "react";

import { Button } from "@/components/ui/button";

import {
  LET_ASSISTANT,
  LET_ASSISTANT_SENTENCE,
} from "@/features/apply/helpers/let-assistant";

/**
 * "Let the assistant apply" (A37), the primary button of an application the site's form could
 * not be filled for, with one sentence of what it does. The sentence names the button as its
 * description; `className` places the button, `full` puts the sentence on its own line.
 */
export function LetAssistantButton({
  busy,
  onClick,
  className = "w-full @sm:w-fit",
  full = true,
  subject,
}: {
  busy: boolean;
  onClick: () => void;
  className?: string;
  full?: boolean;
  /** Read after the label by a screen reader, when the button sits in a list of postings. */
  subject?: string;
}) {
  const sentence = useId();
  return (
    <>
      <Button
        className={className}
        disabled={busy}
        aria-describedby={full ? sentence : undefined}
        onClick={onClick}
      >
        {LET_ASSISTANT}
        {subject ? <span className="sr-only">: {subject}</span> : null}
      </Button>
      {full ? (
        <p
          id={sentence}
          className="basis-full text-sm text-muted-foreground @sm:order-last"
        >
          {LET_ASSISTANT_SENTENCE}
        </p>
      ) : null}
    </>
  );
}
