import { RotateCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { plural } from "@/features/jobs/helpers/selection";

import { LIMIT_LINE, relaunchLabel } from "../helpers/relaunch-state";

/**
 * The selection of applications to relaunch (apply A40): its count, Clear, and the one primary
 * "Relaunch N applications", which opens the confirmation. It stays in sight while the page
 * scrolls; `cut` says Select all stopped at the bound of one click.
 */
export function RelaunchBar({
  count,
  cut,
  onClear,
  onRelaunch,
}: {
  count: number;
  cut: boolean;
  onClear: () => void;
  onRelaunch: () => void;
}) {
  return (
    <div
      role="region"
      aria-label="Selected applications"
      className="sticky top-2 z-10 flex flex-col gap-2 rounded-xl border bg-card p-3 shadow-sm sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex flex-col gap-0.5">
        <p className="text-sm font-medium" aria-live="polite">
          {plural(count, "application")} selected
        </p>
        {cut ? (
          <p className="text-sm text-muted-foreground">{LIMIT_LINE}</p>
        ) : null}
      </div>
      <div className="flex flex-col gap-2 sm:flex-row">
        <Button variant="outline" onClick={onClear}>
          Clear
        </Button>
        <Button onClick={onRelaunch}>
          <RotateCw aria-hidden="true" />
          {relaunchLabel(count)}
        </Button>
      </div>
    </div>
  );
}
