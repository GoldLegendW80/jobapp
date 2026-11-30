import { CalendarClock, Gauge, MapPin, Search } from "lucide-react";

import { KeyFigure } from "@/components/blocks/key-figure";

import type { Search as SavedSearch } from "../api/profile-api";
import { describeSchedule } from "../helpers/schedule";

/** "a, b and 3 more": the first two names, then how many are left. */
function firstNames(terms: string[]): string {
  const shown = terms.slice(0, 2).join(", ");
  const left = terms.length - 2;
  return left > 0 ? `${shown} and ${String(left)} more` : shown;
}

/**
 * The top of Search settings: what the main search uses now, as saved (never the unsaved
 * typing below it): the job titles, the places, the minimum fit and the automatic search.
 */
export function SearchSummary({ search }: { search: SavedSearch }) {
  const titles = search.title_include.terms;
  const places = search.location.terms;
  const schedule = search.sweep_schedule;
  return (
    <section
      aria-label="Your search at a glance"
      className="grid grid-cols-2 gap-2 sm:gap-4 lg:grid-cols-4 [&_[data-slot=key-figure]>span]:text-2xl"
    >
      <KeyFigure
        label="Job titles"
        value={titles.length}
        icon={Search}
        note={titles.length ? firstNames(titles) : "None yet: add one below"}
      />
      <KeyFigure
        label="Places"
        value={places.length ? places.length : "Anywhere"}
        icon={MapPin}
        note={places.length ? firstNames(places) : "No place set"}
      />
      <KeyFigure
        label="Minimum fit"
        value={search.min_fit}
        icon={Gauge}
        note="Out of 100, for the shortlist"
      />
      <KeyFigure
        label="Automatic search"
        value={schedule.enabled ? "On" : "Off"}
        icon={CalendarClock}
        note={
          schedule.enabled
            ? describeSchedule(schedule).replace(/^on, /, "")
            : "Set it in Jobs"
        }
      />
    </section>
  );
}
