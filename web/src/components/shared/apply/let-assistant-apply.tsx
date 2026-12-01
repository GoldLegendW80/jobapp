import { Button } from "@/components/ui/button";
import { useLetAssistantApply } from "@/features/apply/api/use-let-assistant-apply";

/** What the assistant does after the click, said beside the button. */
export const LET_ASSISTANT_SAYS =
  "The assistant opens the posting, finds the form and fills it. If the site asks you to sign in, it waits for you in the live view. You then check what it filled and confirm.";

/**
 * "Let the assistant apply" (A37): the primary way on for an application whose form the
 * assistant could not fill at all. It hands the application to Review first's apply agent; the
 * person's Confirm still sends it.
 */
export function LetAssistantApply({
  applicationId,
  said = true,
}: {
  applicationId: string;
  said?: boolean;
}) {
  const act = useLetAssistantApply(applicationId);
  return (
    <>
      <Button
        className="w-full sm:w-fit"
        disabled={act.pending}
        onClick={act.start}
      >
        Let the assistant apply
      </Button>
      {said ? (
        <p className="basis-full text-sm text-muted-foreground sm:order-last">
          {LET_ASSISTANT_SAYS}
        </p>
      ) : null}
      {act.error ? (
        <p role="alert" className="basis-full text-sm text-destructive">
          {act.error}
        </p>
      ) : null}
    </>
  );
}
