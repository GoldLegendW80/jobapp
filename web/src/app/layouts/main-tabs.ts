import {
  Activity,
  Briefcase,
  Compass,
  LayoutGrid,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  ClipboardCheck,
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
  /** Current anywhere under this path when the link opens one page of a wider area. */
  section?: string;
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

/** The sidebar's navigation on a wide screen, in two groups; Admin ends the second for an admin. */
export const NAV_GROUPS: readonly {
  label: string;
  items: readonly NavItem[];
}[] = [
  {
    label: "Search",
    items: [OVERVIEW, JOBS, DISCOVER, APPLICATIONS, ACTIVITY],
  },
  {
    label: "Settings",
    items: [
      PROFILE,
      {
        to: "/settings/search",
        label: "Search settings",
        icon: SlidersHorizontal,
      },
      {
        to: "/settings/applications",
        label: "Applying",
        icon: ClipboardCheck,
      },
    ],
  },
];

export const ADMIN: NavItem = {
  to: "/admin/users",
  section: "/admin",
  label: "Admin",
  icon: ShieldCheck,
};

/** The phone's bottom tab bar: five pages at most; Profile, the settings and Admin are in the
 * account menu. */
export const PHONE_TABS: readonly NavItem[] = [
  OVERVIEW,
  JOBS,
  DISCOVER,
  APPLICATIONS,
  ACTIVITY,
];

/** Whether `item` is the page at `pathname`, or the area it opens. */
export function isCurrent(item: NavItem, pathname: string): boolean {
  const section = item.section ?? item.to;
  return pathname === section || pathname.startsWith(`${section}/`);
}
