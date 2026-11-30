import type { ApplySettings } from "@/features/apply/api/settings-api";
import { useApplySettings } from "@/features/apply/api/use-apply-settings";
import { useRecentApplications } from "@/features/apply/api/use-recent-applications";
import { applyWaits, linkedInOf } from "@/features/apply/helpers/apply-offer";
import { phaseOf, type Phase } from "@/features/apply/helpers/apply-state";
import { useLinkedIn } from "@/features/browser/api/use-linkedin";
import type { JobListItem } from "@/features/jobs/api/jobs-api";
import { isListed, LISTED_WAITS } from "@/features/jobs/helpers/listed-words";

/** What Apply shows on a posting of a list: where an application stands, nothing, or the button. */
export type ApplyOffer =
  | { kind: "under-way"; phase: Phase }
  | { kind: "hidden" }
  | {
      kind: "offer";
      /** Why the button waits, or null when it can be clicked. */
      waits: string | null;
      settings: ApplySettings | undefined;
    };

/**
 * The conditions of Apply on a posting of a list, shared by the Jobs list's rows and the
 * Overview's matches: an application under way shows where it stands; LinkedIn must be read and
 * allowed; a posting seen only in a list waits for its text; the apply settings and the person's
 * applications must be read.
 */
export function useApplyOffer(job: JobListItem): ApplyOffer {
  const recent = useRecentApplications();
  const settings = useApplySettings();
  const { onLinkedIn } = linkedInOf(job.url);
  const linkedin = useLinkedIn({ enabled: onLinkedIn });
  const latest =
    recent.data?.find((item) => item.posting_id === job.id) ?? null;
  const phase = phaseOf(latest);
  if (recent.data && phase !== "idle") return { kind: "under-way", phase };
  // The posting page offers no Apply on LinkedIn until LinkedIn is read and allowed.
  if (onLinkedIn && !linkedin.data?.allowed) return { kind: "hidden" };
  const waits = isListed(job)
    ? LISTED_WAITS
    : recent.data
      ? applyWaits(settings)
      : recent.isError
        ? "Your applications could not be read. Open the posting to apply."
        : "Reading your applications";
  return { kind: "offer", waits, settings: settings.data };
}
