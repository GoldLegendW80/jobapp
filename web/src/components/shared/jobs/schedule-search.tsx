import { useState, type ReactNode } from "react";

import type { SavedSearch } from "@/features/jobs/api/searches-api";
import { useSchedule } from "@/features/jobs/api/use-schedule";

import { ScheduleDialog } from "./schedule-dialog";

/**
 * Opens the schedule of one search in place (`ScheduleDialog`): a saved search's own, or the main
 * search's when `search` is the main one or absent. `children` draws the control that opens it.
 */
export function ScheduleSearch({
  search,
  children,
}: {
  search?: SavedSearch;
  children: (open: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const main = useSchedule();
  return (
    <>
      {children(() => {
        setOpen(true);
      })}
      {open ? (
        <ScheduleDialog
          state={main}
          search={search && !search.main ? search : undefined}
          onClose={() => {
            setOpen(false);
          }}
        />
      ) : null}
    </>
  );
}
