import { cn } from "@/lib/utils";

import type { Place } from "@/features/jobs/api/map/places-api";
import { STATUS_LABELS, STATUSES } from "@/features/jobs/helpers/labels";
import { dominantStatus } from "@/features/jobs/helpers/map/geometry";
import { STATUS_FILL } from "@/features/jobs/helpers/map/format";

/**
 * What the pins' colours mean: the dominant statuses of `places`, in the statuses' order. Under
 * the map, or at the foot of the places beside it when the map takes the height the page leaves.
 */
export function PinLegend({
  places,
  className,
}: {
  places: readonly Place[];
  className?: string;
}) {
  const legend = STATUSES.filter((status) =>
    places.some((place) => dominantStatus(place.counts_by_status) === status),
  );
  if (!legend.length) return null;
  return (
    <ul
      aria-label="Pin colours: the status most postings of a place have"
      className={cn(
        "flex flex-wrap gap-x-3 gap-y-1 px-3 py-3 text-xs text-muted-foreground",
        className,
      )}
    >
      {legend.map((status) => (
        <li key={status} className="flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className={cn("size-2.5 rounded-full", STATUS_FILL[status])}
          />
          {STATUS_LABELS[status]}
        </li>
      ))}
    </ul>
  );
}
