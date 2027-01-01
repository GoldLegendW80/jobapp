import { SlidersHorizontal } from "lucide-react";
import { lazy, useState } from "react";

import { LazyPart } from "@/components/blocks/lazy-part";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";

import type { FitBucket } from "@/features/jobs/api/jobs-api";
import { useJobFacets } from "@/features/jobs/api/use-job-facets";
import { useSavedSearches } from "@/features/jobs/api/use-saved-searches";
import {
  activeFilterCount,
  EMPTY_FILTERS,
  hasFilters,
  toggleFitRange,
  type JobFilters,
} from "@/features/jobs/helpers/filters";
import { plural } from "@/features/jobs/helpers/selection";
import { CompanyField } from "./company-field";
import { FilterChips } from "./filter-chips";
import { FitRange } from "./fit-range";
import {
  ApplicationMenu,
  CriteriaFilter,
  ListingFilter,
  FilterPresets,
  PayFilter,
  PlaceFilter,
  PublishedFilter,
  SearchFilter,
  WebsiteMenu,
  WorkModeMenu,
} from "./more-filters";
import { SearchField } from "./search-field";
import { SortField } from "./sort-field";
import { StatusFilter } from "./status-filter";
import { StatusMenu } from "./status-menu";
import { TypeMenu } from "./type-menu";

// Recharts (the chart) and react-day-picker (the calendar) are heavy: they load when the Filters
// sheet first opens, not with the page.
const FitHistogram = lazy(() =>
  import("./fit-histogram").then((module) => ({
    default: module.FitHistogram,
  })),
);
const DateRange = lazy(() =>
  import("./date-range").then((module) => ({ default: module.DateRange })),
);

function NotLoaded({ what }: { what: string }) {
  return (
    <p role="alert" className="text-sm text-muted-foreground">
      {what} could not be loaded. Reload the page to try again.
    </p>
  );
}

/** What the list api says of the current filters: the counts, the fit spread and the total. */
export interface FiltersSummary {
  counts_by_status: Record<string, number>;
  fit_histogram: { buckets: FitBucket[]; unscored: number };
  total: number;
}

/**
 * The toolbar of both Jobs views, List and Map, on the row of their tabs: the search box and a
 * Filters button, then one chip per active filter (the status toggles are `FiltersStatuses`). The button counts the filters set
 * in its sheet (the search shows itself) and opens them, in the order a person narrows a list:
 * two presets, the search that added the postings (offered once the person has a saved search, or
 * while it is set), place, work mode, contract, criteria, posting page, website, published, pay,
 * the fit range with its histogram, application, status, the found dates, company, then the
 * sort. Every change applies at once, as the URL changes; the sheet's last button only closes it,
 * naming how many postings the view now holds.
 */
export function FiltersToolbar({
  filters,
  onChange,
  summary,
}: {
  filters: JobFilters;
  onChange: (next: JobFilters) => void;
  /** Undefined while the first answer loads. */
  summary: FiltersSummary | undefined;
}) {
  const [open, setOpen] = useState(false);
  const set = activeFilterCount({ ...filters, q: "" });
  const histogram = summary?.fit_histogram;
  const facets = useJobFacets(filters, open);
  const searches = useSavedSearches({
    enabled: open || filters.search !== null,
  });
  const listed = searches.data?.items ?? [];
  const bySearch = listed.some((one) => !one.main) || filters.search !== null;
  return (
    <div
      role="search"
      aria-label="Filter postings"
      // From sm the rest of the tabs' row, so the chips stay on it; under 28rem it wraps below the tabs.
      className="flex w-full flex-wrap items-center gap-2 sm:w-auto sm:min-w-[28rem] sm:flex-[1_1_0%] sm:flex-nowrap"
    >
      <SearchField
        filters={filters}
        onChange={onChange}
        className="min-w-0 flex-1 bg-card sm:w-80 sm:flex-none"
      />
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetTrigger asChild>
          <Button variant="outline">
            <SlidersHorizontal aria-hidden="true" />
            Filters
            {set ? (
              <>
                <span
                  aria-hidden="true"
                  className="inline-flex min-w-5 items-center justify-center rounded-full bg-primary px-1.5 text-xs font-semibold text-primary-foreground tabular-nums"
                >
                  {set}
                </span>
                <span className="sr-only">, {set} set</span>
              </>
            ) : null}
          </Button>
        </SheetTrigger>
        <SheetContent className="w-full gap-0 bg-card sm:max-w-md">
          <SheetHeader className="border-b">
            <SheetTitle>Filters</SheetTitle>
            <SheetDescription>
              Each change shows in the view at once.
            </SheetDescription>
          </SheetHeader>
          <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-4">
            <FilterPresets filters={filters} onChange={onChange} />
            {bySearch ? (
              <SearchFilter
                filters={filters}
                onChange={onChange}
                searches={listed}
              />
            ) : null}
            <PlaceFilter
              filters={filters}
              onChange={onChange}
              facets={facets.data?.places}
              loading={facets.isPending}
            />
            <WorkModeMenu filters={filters} onChange={onChange} />
            <TypeMenu filters={filters} onChange={onChange} />
            <CriteriaFilter filters={filters} onChange={onChange} />
            <ListingFilter filters={filters} onChange={onChange} />
            <WebsiteMenu
              filters={filters}
              onChange={onChange}
              facets={facets.data?.sources}
              loading={facets.isPending}
            />
            <PublishedFilter filters={filters} onChange={onChange} />
            <PayFilter filters={filters} onChange={onChange} />
            <div className="flex flex-col gap-3">
              <FitRange filters={filters} onChange={onChange} />
              <LazyPart
                loading={<Skeleton className="h-52 w-full rounded-lg" />}
                failed={<NotLoaded what="The chart" />}
              >
                <FitHistogram
                  buckets={histogram?.buckets ?? EMPTY_BUCKETS}
                  unscored={histogram?.unscored ?? 0}
                  fitMin={filters.fitMin}
                  fitMax={filters.fitMax}
                  loading={!histogram}
                  onSelect={(low, high) => {
                    onChange(toggleFitRange(filters, low, high));
                  }}
                />
              </LazyPart>
            </div>
            <ApplicationMenu filters={filters} onChange={onChange} />
            <StatusMenu filters={filters} onChange={onChange} />
            <LazyPart
              loading={<Skeleton className="h-16 w-80 rounded-lg" />}
              failed={<NotLoaded what="The date filter" />}
            >
              <DateRange filters={filters} onChange={onChange} />
            </LazyPart>
            <CompanyField filters={filters} onChange={onChange} labelled />
            <SortField filters={filters} onChange={onChange} />
          </div>
          <SheetFooter className="flex-row justify-end border-t">
            {hasFilters(filters) ? (
              <Button
                variant="ghost"
                onClick={() => {
                  onChange({ ...EMPTY_FILTERS, sort: filters.sort });
                }}
              >
                Clear filters
              </Button>
            ) : null}
            <SheetClose asChild>
              <Button>
                {summary
                  ? `Show ${plural(summary.total, "posting")}`
                  : "Show postings"}
              </Button>
            </SheetClose>
          </SheetFooter>
        </SheetContent>
      </Sheet>
      <FilterChips filters={filters} onChange={onChange} row />
    </div>
  );
}

/**
 * The row under the Jobs views' tabs: one toggle per status with its count, on one line that
 * scrolls sideways when it does not fit.
 */
export function FiltersStatuses({
  filters,
  onChange,
  summary,
  unavailable = false,
}: {
  filters: JobFilters;
  onChange: (next: JobFilters) => void;
  /** Undefined while the first answer loads. */
  summary: FiltersSummary | undefined;
  /** The counts could not be loaded. */
  unavailable?: boolean;
}) {
  return (
    // A phone: edge to edge (the shell's padding is 1rem).
    <div className="-mx-4 w-[calc(100%+2rem)] overflow-x-auto px-4 [scrollbar-width:none] sm:mx-0 sm:w-auto sm:max-w-full sm:px-0">
      <StatusFilter
        filters={filters}
        onChange={onChange}
        counts={summary?.counts_by_status}
        loading={!summary && !unavailable}
        unavailable={unavailable}
      />
    </div>
  );
}

const EMPTY_BUCKETS: FitBucket[] = Array.from({ length: 10 }, (_, i) => ({
  low: i * 10,
  high: i === 9 ? 100 : i * 10 + 9,
  count: 0,
}));
