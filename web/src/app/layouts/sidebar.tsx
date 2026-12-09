import { CalendarClock, Search } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { Brand } from "@/components/blocks/brand";
import { ScheduleSearch } from "@/components/shared/jobs/schedule-search";
import { Button } from "@/components/ui/button";
import {
  InputGroup,
  InputGroupAddon,
  InputGroupInput,
} from "@/components/ui/input-group";
import { Kbd } from "@/components/ui/kbd";
import { useSavedSearches } from "@/features/jobs/api/use-saved-searches";
import { nextSearch } from "@/features/overview/helpers/next-search";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

import { TabCounts } from "./bottom-nav";
import { ADMIN, isCurrent, NAV_GROUPS, type NavItem } from "./main-tabs";

/** Focus on the dark: a yellow ring, with a dark gap so it shows on the yellow pill too. */
const FOCUS =
  "outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:ring-offset-2 focus-visible:ring-offset-sidebar";

/**
 * The dark sidebar of a wide screen: the app's mark, the search of postings, the navigation in
 * its groups (the current page a yellow pill, the counts after their label), Admin for an admin,
 * and at its foot the search that runs next.
 */
export function Sidebar({ admin }: { admin: boolean }) {
  const { pathname } = useLocation();
  return (
    <div className="flex h-full flex-col gap-5 px-3 py-4 text-sidebar-foreground">
      <Brand
        to="/overview"
        className={cn(
          "bg-transparent px-1.5 text-lg text-sidebar-foreground",
          FOCUS,
        )}
      />
      <SidebarSearch />
      <nav aria-label="Main" className="flex flex-col gap-5">
        {NAV_GROUPS.map((group) => (
          <NavGroup
            key={group.label}
            label={group.label}
            items={admin ? withAdmin(group.label, group.items) : group.items}
            pathname={pathname}
          />
        ))}
      </nav>
      <NextSearchCard />
    </div>
  );
}

function withAdmin(label: string, items: readonly NavItem[]) {
  return label === "Settings" ? [...items, ADMIN] : items;
}

function NavGroup({
  label,
  items,
  pathname,
}: {
  label: string;
  items: readonly NavItem[];
  pathname: string;
}) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id} className="flex flex-col gap-1">
      <span
        id={id}
        className="px-3 py-1 text-[11px] font-medium tracking-[0.1em] text-sidebar-muted-foreground uppercase"
      >
        {label}
      </span>
      <ul className="flex flex-col gap-1">
        {items.map((item) => (
          <li key={item.to}>
            <SidebarLink item={item} current={isCurrent(item, pathname)} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function SidebarLink({ item, current }: { item: NavItem; current: boolean }) {
  const Icon = item.icon;
  return (
    <Link
      to={item.to}
      aria-current={current ? "page" : undefined}
      className={cn(
        "group flex h-11 items-center gap-3 rounded-lg px-3.5 text-[15px] text-sidebar-foreground transition-colors hover:bg-sidebar-muted",
        current &&
          "bg-sidebar-accent font-medium text-sidebar-accent-foreground hover:bg-sidebar-accent [&_[data-slot=count-badge]]:bg-sidebar [&_[data-slot=count-badge]]:text-sidebar-foreground",
        FOCUS,
      )}
    >
      <Icon aria-hidden="true" className="size-[18px] shrink-0" />
      <span className="min-w-0 flex-1 truncate">{item.label}</span>
      {item.counts ? <TabCounts of={item.counts} /> : null}
    </Link>
  );
}

const SHORTCUT_MAC =
  typeof navigator !== "undefined" &&
  /Mac|iPhone|iPad/.test(navigator.platform);

/** Searches postings: it opens the Jobs list with the words, as the list's own search field does. ⌘K or Ctrl K reaches it. */
function SidebarSearch() {
  const navigate = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const [words, setWords] = useState("");
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== "k") return;
      if (!(event.metaKey || event.ctrlKey) || event.altKey) return;
      event.preventDefault();
      input.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  }, []);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const q = words.trim();
        void navigate(q ? `/jobs?${new URLSearchParams({ q })}` : "/jobs");
        setWords("");
      }}
    >
      <InputGroup className="h-11 rounded-xl border-0 bg-sidebar-muted text-sidebar-muted-foreground shadow-none dark:bg-sidebar-muted has-[[data-slot=input-group-control]:focus-visible]:border-0 has-[[data-slot=input-group-control]:focus-visible]:ring-2 has-[[data-slot=input-group-control]:focus-visible]:ring-sidebar-ring">
        <InputGroupAddon className="text-sidebar-muted-foreground">
          <Search aria-hidden="true" />
        </InputGroupAddon>
        <InputGroupInput
          ref={input}
          type="search"
          value={words}
          onChange={(event) => {
            setWords(event.target.value);
          }}
          aria-label="Search jobs"
          aria-keyshortcuts="Meta+K Control+K"
          placeholder="Search jobs"
          className="text-sm text-sidebar-foreground placeholder:text-sidebar-muted-foreground"
        />
        <InputGroupAddon align="inline-end">
          <Kbd
            aria-hidden="true"
            className="bg-sidebar-border px-1.5 text-sidebar-foreground"
          >
            {SHORTCUT_MAC ? "⌘K" : "Ctrl K"}
          </Kbd>
        </InputGroupAddon>
      </InputGroup>
    </form>
  );
}

/** The foot card: the search that runs next and when, or that none is scheduled; it opens that
 * search's schedule in place, or the main search's when none is scheduled. */
function NextSearchCard() {
  const id = useId();
  const searches = useSavedSearches();
  if (!searches.data) return null;
  const next = nextSearch(searches.data.items);
  const scheduled = next?.search ?? searches.data.items.find((one) => one.main);
  return (
    <section
      aria-labelledby={id}
      className="mt-auto flex flex-col gap-2 rounded-xl bg-sidebar-muted p-3.5"
    >
      <span
        id={id}
        className="text-[11px] font-medium tracking-[0.1em] text-sidebar-muted-foreground uppercase"
      >
        Next search
      </span>
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 flex-col">
          <span className="truncate text-base font-semibold">
            {next ? next.name : "None scheduled"}
          </span>
          <span className="text-[13px] text-sidebar-muted-foreground">
            {next ? formatDateTime(next.at) : "Searches run when you ask"}
          </span>
        </div>
        {scheduled ? (
          <ScheduleSearch search={scheduled}>
            {(open) => (
              <Button
                type="button"
                size="icon-lg"
                aria-haspopup="dialog"
                aria-label={
                  next
                    ? `Change the schedule of ${next.name}`
                    : "Schedule a search"
                }
                onClick={open}
                className={cn(
                  "shrink-0 rounded-full bg-sidebar-accent text-sidebar-accent-foreground hover:bg-sidebar-accent/90",
                  FOCUS,
                )}
              >
                <CalendarClock aria-hidden="true" className="size-4" />
              </Button>
            )}
          </ScheduleSearch>
        ) : null}
      </div>
    </section>
  );
}
