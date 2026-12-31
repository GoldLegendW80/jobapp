import { lazy, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { LazyPart } from "@/components/blocks/lazy-part";
import type { SavedSearch } from "@/features/jobs/api/searches-api";

// Loaded on the first opening: the shell's sidebar holds this control on every page.
const ScheduleDialog = lazy(() =>
  import("./schedule-dialog").then((m) => ({ default: m.ScheduleDialog })),
);

/**
 * Opens the schedule of one search in place (`ScheduleDialog`), the main one's or a saved one's,
 * as the list of searches holds it. `children` draws the control that opens it.
 */
export function ScheduleSearch({
  search,
  children,
}: {
  search: SavedSearch;
  children: (open: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      {children(() => {
        setOpen(true);
      })}
      {open ? (
        <LazyPart
          onFail={() => {
            setOpen(false);
            toast.error(
              "The schedule could not be opened. Reload the page to try again.",
            );
          }}
        >
          <ScheduleDialog
            state={search.main ? search.schedule : undefined}
            search={search.main ? undefined : search}
            onClose={() => {
              setOpen(false);
            }}
          />
        </LazyPart>
      ) : null}
    </>
  );
}
