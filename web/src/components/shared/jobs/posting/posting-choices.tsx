import { Heart, X } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "@/lib/utils";

import { useApplySettings } from "@/features/apply/api/use-apply-settings";
import { useLikePostings } from "@/features/apply/api/use-like-postings";
import type { JobListItem } from "@/features/jobs/api/jobs-api";
import { usePassPosting } from "@/features/jobs/api/use-pass-posting";
import { canChoose } from "@/features/jobs/helpers/jobs-list";

/** What a Like will do, said before the click, in the mode the person's settings give it. */
const LIKE_WORDS: Record<string, { name: string; title: string }> = {
  full_auto: {
    name: "Like and apply",
    title:
      "In Full auto, your Like is your approval: the app fills the form and submits it as soon as every check passes.",
  },
  review: {
    name: "Like and prepare for review",
    title:
      "In Review first, your Like prepares the application: the app fills the form, then waits for your approval.",
  },
};

type Chosen = Pick<JobListItem, "id" | "title" | "company" | "status">;

/**
 * Like and Pass on one posting, as on Discover, without leaving the list or the posting's page: a
 * Like is the person's approval in Full auto and otherwise puts the application in Review first; a
 * Pass makes it Skipped, with Undo in its toast. Nothing once the posting is past the point where
 * either means something (applied, rejected, closed, skipped). `compact` draws round icon buttons
 * for a row of the list, with the posting named for a screen reader.
 */
export function PostingChoices({
  job,
  compact = false,
  focusable = true,
  className,
}: {
  job: Chosen;
  compact?: boolean;
  /** In a list row, only the row that has the focus puts its buttons in the tab order. */
  focusable?: boolean;
  className?: string;
}) {
  const navigate = useNavigate();
  const likePostings = useLikePostings();
  const [liking, setLiking] = useState(false);
  const pass = usePassPosting();
  const mode = useApplySettings().data?.mode_after_like;
  if (!canChoose(job.status)) return null;
  const named = `${job.title} at ${job.company}`;

  const likeWords = LIKE_WORDS[mode ?? ""];
  const likeName = likeWords ? `${likeWords.name}: ${named}` : `Like ${named}`;

  const like = async () => {
    setLiking(true);
    const { liked, fullAuto, refused } = await likePostings([job.id]);
    setLiking(false);
    if (liked > 0)
      toast.success(
        fullAuto > 0
          ? `Liked ${named}. In Full auto, your Like is your approval: the app fills the form and submits it as soon as every check passes.`
          : `Liked ${named}. The assistant fills the form, then waits for your approval in Applications.`,
        {
          duration: 10_000,
          action: {
            label: "Open Applications",
            onClick: () => {
              void navigate("/applications");
            },
          },
        },
      );
    for (const why of refused.keys()) toast.error(`Not liked: ${why}`);
  };

  const passIt = () => {
    pass.mutate({ id: job.id, named });
  };

  const tabIndex = focusable ? 0 : -1;
  return (
    <span className={cn("inline-flex items-center gap-1.5", className)}>
      <Button
        type="button"
        variant={compact ? "secondary" : "outline"}
        size={compact ? "icon-sm" : "default"}
        className={compact ? "rounded-full" : undefined}
        tabIndex={tabIndex}
        disabled={liking}
        aria-label={likeName}
        title={likeWords?.title}
        onClick={() => {
          void like();
        }}
      >
        {liking ? (
          <Spinner aria-hidden="true" role={undefined} />
        ) : (
          <Heart aria-hidden="true" />
        )}
        {compact ? null : "Like"}
      </Button>
      <Button
        type="button"
        variant={compact ? "secondary" : "outline"}
        size={compact ? "icon-sm" : "default"}
        className={compact ? "rounded-full" : undefined}
        tabIndex={tabIndex}
        disabled={pass.isPending}
        aria-label={compact ? `Pass ${named}` : undefined}
        onClick={passIt}
      >
        {pass.isPending ? (
          <Spinner aria-hidden="true" role={undefined} />
        ) : (
          <X aria-hidden="true" />
        )}
        {compact ? null : "Pass"}
      </Button>
    </span>
  );
}
