import { X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import { useSavedSearches } from "@/features/jobs/api/use-saved-searches";
import { activeFilterChips } from "@/features/jobs/helpers/filter-chips";
import {
  EMPTY_FILTERS,
  hasFilters,
  type FilterProps,
} from "@/features/jobs/helpers/filters";
import { searchNameOf } from "@/features/jobs/helpers/saved-searches";

/** One chip per active filter, so the view is readable at a glance and each part removable. A
 * search filter names its search, read only while one is set. `row`: from `sm` up, on one line
 * that takes the width its row leaves, the chips scrolling sideways and Clear filters kept in view
 * at its end (the Jobs toolbar). */
export function FilterChips({
  filters,
  onChange,
  row = false,
}: FilterProps & { row?: boolean }) {
  const searches = useSavedSearches({ enabled: filters.search !== null });
  if (!hasFilters(filters)) return null;
  const nameOf = searchNameOf(searches.data?.items);
  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-2",
        row && "w-full sm:w-auto sm:min-w-0 sm:flex-1 sm:flex-nowrap",
      )}
    >
      <ul
        aria-label="Active filters"
        className={cn(
          "flex min-w-0 flex-wrap gap-2",
          row &&
            "sm:flex-nowrap sm:overflow-x-auto sm:py-1 sm:[scrollbar-width:thin]",
        )}
      >
        {activeFilterChips(filters, nameOf).map((chip) => (
          <li
            key={chip.key}
            className={cn(
              "inline-flex max-w-full items-center gap-1 rounded-full border bg-secondary py-0.5 pr-1 pl-3 text-xs text-secondary-foreground",
              row && "sm:max-w-60 sm:shrink-0",
            )}
          >
            <span className="truncate">{chip.text}</span>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              aria-label={`Remove filter ${chip.text}`}
              onClick={() => {
                onChange(chip.without);
              }}
              className="size-5 rounded-full"
            >
              <X aria-hidden="true" />
            </Button>
          </li>
        ))}
      </ul>
      <Button
        variant="ghost"
        size="sm"
        className="h-7 shrink-0"
        onClick={() => {
          onChange({ ...EMPTY_FILTERS, sort: filters.sort });
        }}
      >
        Clear filters
      </Button>
    </div>
  );
}
