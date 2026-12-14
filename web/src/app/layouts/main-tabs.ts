import {
  Activity,
  Briefcase,
  Compass,
  LayoutGrid,
  Send,
  Settings,
  UserRound,
  type LucideIcon,
} from "lucide-react";

export type TabCount = "applications" | "activity";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** The counts after the label (`TabCounts`): Applications, how many wait for the person and
   * the dot of those that need them; Activity, how many workflow runs are under way. */
  counts?: TabCount;
  /** Current anywhere under these paths when the link opens one page of a wider area. */
  sections?: readonly string[];
}

const OVERVIEW: NavItem = {
  to: "/overview",
  label: "Overview",
  icon: LayoutGrid,
};
const JOBS: NavItem = { to: "/jobs", label: "Jobs", icon: Briefcase };
const DISCOVER: NavItem = { to: "/discover", label: "Discover", icon: Compass };
const APPLICATIONS: NavItem = {
  to: "/applications",
  label: "Applications",
  icon: Send,
  counts: "applications",
};
const ACTIVITY: NavItem = {
  to: "/activity",
  label: "Activity",
  icon: Activity,
  counts: "activity",
};
const PROFILE: NavItem = { to: "/profile", label: "Profile", icon: UserRound };

/** Settings, one entry for its tabs: Search, Applying, Account, and Admin for an admin. */
export const SETTINGS: NavItem = {
  to: "/settings",
  sections: ["/settings", "/admin"],
  label: "Settings",
  icon: Settings,
};

/** The sidebar's navigation on a wide screen, in two groups: the search, then who you are
 * (Profile) and how the app works for you (Settings). */
export const NAV_GROUPS: readonly {
  label: string;
  items: readonly NavItem[];
}[] = [
  {
    label: "Search",
    items: [OVERVIEW, JOBS, DISCOVER, APPLICATIONS, ACTIVITY],
  },
  {
    label: "You",
    items: [PROFILE, SETTINGS],
  },
];

/** The phone's bottom tab bar: five pages at most; Profile and Settings are in the account menu. */
export const PHONE_TABS: readonly NavItem[] = [
  OVERVIEW,
  JOBS,
  DISCOVER,
  APPLICATIONS,
  ACTIVITY,
];

/** Whether `item` is the page at `pathname`, or the area it opens. */
export function isCurrent(item: NavItem, pathname: string): boolean {
  return (item.sections ?? [item.to]).some(
    (section) => pathname === section || pathname.startsWith(`${section}/`),
  );
}
