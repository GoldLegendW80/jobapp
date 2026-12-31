import type { Meta, StoryObj } from "@storybook/react-vite";
import {
  CircleAlert,
  Ellipsis,
  List,
  PlusIcon,
  SearchIcon,
  SearchX,
  Send,
} from "lucide-react";
import { MemoryRouter } from "react-router";

import { Button } from "@/components/ui/button";

import { Brand } from "@/components/blocks/brand";
import { CopyCommand } from "@/components/blocks/copy-command";
import { CountBadge } from "@/components/blocks/count-badge";
import { EmptyState } from "@/components/blocks/empty-state";
import { Fact, Facts } from "@/components/blocks/facts";
import { LazyPart } from "@/components/blocks/lazy-part";
import { LoadError } from "@/components/blocks/load-error";
import { PageBroken } from "@/components/blocks/page-status";
import { PageTabs } from "@/components/blocks/page-tabs";
import { Section } from "@/components/blocks/section";
import { Card, CardContent } from "@/components/ui/card";
import { PageHeader } from "@/components/blocks/page-header";
import { PillNav, PillNavLink } from "@/components/blocks/pill-nav";
import { BarChart } from "@/components/blocks/bar-chart";
import { KeyFigure } from "@/components/blocks/key-figure";
import { ProgressBar } from "@/components/blocks/progress-bar";
import { StatusPill } from "@/components/blocks/status-pill";
import { TitledCard } from "@/components/blocks/titled-card";

const meta = {
  title: "Components/Blocks",
  tags: ["autodocs"],
  parameters: {
    docs: {
      description: {
        component:
          "The few shared pieces pages are built from, above the shadcn components: the header of every page, its views, its sections, the empty and failed states, the app's navigation and its mark. How they make a page: Patterns, Page structure.",
      },
    },
  },
  decorators: [
    (Story) => (
      <MemoryRouter initialEntries={["/jobs"]}>
        <div className="rounded-xl bg-background p-6">
          <Story />
        </div>
      </MemoryRouter>
    ),
  ],
} satisfies Meta;

export default meta;
type Story = StoryObj<typeof meta>;

/** The top of every page: its only h1, one line on what the page is for, and its actions, the primary one first. */
export const PageHeaderTypical: Story = {
  name: "Page header",
  render: () => (
    <PageHeader
      title="Jobs"
      description="240 postings from 6 websites, scored against your profile"
      actions={
        <>
          <Button>
            <SearchIcon />
            Find jobs
          </Button>
          <Button variant="secondary">
            <PlusIcon />
            Add a posting
          </Button>
        </>
      }
    />
  ),
};

/** A page with nothing to do from its header: the title alone. A long title wraps. */
export const PageHeaderTitleOnly: Story = {
  name: "Page header, title only",
  render: () => (
    <PageHeader title="Data platform engineer, streaming and real time pricing at Atelier Brume" />
  ),
};

/** Sections side by side in one white pill, the current one black (the public pages' navigation). A count after a label (`CountBadge`) is yellow, its words read in the link's name: the applications that wait for the person, the workflow runs under way. */
export const Navigation: Story = {
  render: () => (
    <PillNav label="Main" className="w-fit">
      <PillNavLink to="/jobs">Jobs</PillNavLink>
      <PillNavLink to="/discover">Discover</PillNavLink>
      <PillNavLink to="/applications">
        Applications
        <CountBadge count={3} words="waiting for you" />
      </PillNavLink>
      <PillNavLink to="/profile">Profile</PillNavLink>
      <PillNavLink to="/activity">
        Activity
        <CountBadge count={2} words="under way" />
      </PillNavLink>
    </PillNav>
  ),
};

/** The mark and name, a link home. */
export const BrandMark: Story = {
  name: "Brand",
  render: () => <Brand to="/jobs" />,
};

/** A page below another one: the breadcrumb of the pages above, each a link, then this page. */
export const PageHeaderWithBreadcrumb: Story = {
  name: "Page header, with a breadcrumb",
  render: () => (
    <PageHeader
      trail={[{ to: "/jobs", label: "Jobs" }]}
      title="Senior data engineer"
      description="Lumen Freight, Lyon, France"
      actions={<Button>Apply</Button>}
    />
  ),
};

const DEEP_TRAIL = [
  { to: "/jobs", label: "Jobs" },
  {
    to: "/jobs/posting-1",
    label: "Data platform engineer, streaming and real time pricing",
  },
];

/** Two pages above, and long names: each ends in an ellipsis on one line, whole on hover; the h1 wraps. */
export const PageHeaderDeepTrail: Story = {
  name: "Page header, two pages above and long names",
  render: () => (
    <PageHeader
      trail={DEEP_TRAIL}
      title="CV for Data platform engineer, streaming and real time pricing at Atelier Brume"
    />
  ),
};

/** On a phone, only the way up: the last page above, with an arrow. */
export const PageHeaderOnAPhone: Story = {
  name: "Page header, with a breadcrumb, on a phone",
  globals: { viewport: { value: "mobile2", isRotated: false } },
  render: () => (
    <PageHeader
      trail={DEEP_TRAIL}
      title="CV for Data platform engineer, streaming and real time pricing at Atelier Brume"
    />
  ),
};

/** The views of one area, each at its own address: arrows move between them, Enter opens one. */
export const Views: Story = {
  render: () => (
    <PageTabs
      label="Jobs views"
      tabs={[
        { to: "/jobs", label: "List" },
        { to: "/jobs/map", label: "Map" },
      ]}
    >
      <p className="text-sm text-muted-foreground">The open view's content.</p>
    </PageTabs>
  ),
};

/** A part of a page: its h2, what it holds, its own action, then its content on one surface. */
export const SectionStacked: Story = {
  name: "Section",
  render: () => (
    <Section
      title="Invites"
      description="One-time links to create an account or reset a password."
      actions={<Button size="sm">Invite someone</Button>}
    >
      <Card>
        <CardContent className="text-sm">
          noor.haddad@example.org, expires in 7 days
        </CardContent>
      </Card>
    </Section>
  ),
};

/** Settings: what a group does on the left, its controls on the right (stacked on a phone). */
export const SectionSide: Story = {
  name: "Section, side heading",
  render: () => (
    <Section
      layout="side"
      title="Pause"
      description="While paused, the app submits nothing for you."
    >
      <Card>
        <CardContent className="text-sm">
          Pause automatic applications
        </CardContent>
      </Card>
    </Section>
  ),
};

/** Something could not be loaded: what, why, and Retry, which spins while it tries again. */
export const LoadFailed: Story = {
  name: "Load error",
  render: () => (
    <LoadError
      query={{
        error: new Error("The server did not answer."),
        isFetching: false,
        refetch: () => undefined,
      }}
    >
      The postings could not be loaded.
    </LoadError>
  ),
};

/** A page that failed while it was drawn, in place of the whole app, with its one way on. */
export const PageThatFailed: Story = {
  name: "Page that could not be opened",
  render: () => <PageBroken missing={false} onReload={() => undefined} />,
};

function Unavailable(): never {
  throw new Error("This story's part cannot be drawn");
}

/** A part whose code could not be loaded says so in its place; the rest of the page stays. */
export const PartThatFailed: Story = {
  name: "Part that could not be loaded",
  render: () => (
    <Section title="Fit" description="How your postings spread.">
      <LazyPart
        failed={
          <p role="alert" className="text-sm text-muted-foreground">
            The chart could not be loaded. Reload the page to try again.
          </p>
        }
      >
        <Unavailable />
      </LazyPart>
    </Section>
  ),
};

/** Nothing to show: what is missing, what to do, and the action that does it. */
export const NothingYet: Story = {
  name: "Empty state",
  render: () => (
    <EmptyState
      icon={SearchX}
      title="No posting matches"
      description="Clear a filter or search for something else."
      actions={<Button variant="outline">Clear the filters</Button>}
    />
  ),
};

/** Facts about one thing, a small label over each value: a posting's dates, a run's figures. */
export const FactsGrid: Story = {
  name: "Facts",
  render: () => (
    <Facts className="max-w-sm">
      <Fact label="Found">1 Nov 2026</Fact>
      <Fact label="Published">20 Oct 2026</Fact>
      <Fact label="Model">claude-sonnet-5-5</Fact>
      <Fact label="Duration">42 s</Fact>
    </Facts>
  ),
};

/** A command inline in a sentence, with Copy after it: the subscription token's `claude setup-token` in Model access. */
export const CommandToCopy: Story = {
  name: "Copy command",
  render: () => (
    <p className="text-sm text-muted-foreground">
      In a terminal with Claude Code installed, run{" "}
      <CopyCommand command="claude setup-token" />, sign in, and paste the token
      it prints.
    </p>
  ),
};

/** The figures a page leads with: a label, the value large, an icon, and a delta pill whose words say the change; its tint only helps the eye. */
export const KeyFigures: Story = {
  name: "Key figures",
  render: () => (
    <div className="grid gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
      <KeyFigure
        label="Postings"
        value="1,204"
        icon={List}
        delta={{ text: "+42 new", tone: "good" }}
        note="from this morning"
      />
      <KeyFigure
        label="Applications sent"
        value="9"
        icon={Send}
        delta={{ text: "+3 sent", tone: "good" }}
        note="since yesterday"
      />
      <KeyFigure
        label="Waiting for you"
        value="2"
        icon={CircleAlert}
        delta={{ text: "2 need you", tone: "bad" }}
        note="forms the assistant could not finish"
      />
      <KeyFigure label="Searches" value="3" note="the next one tomorrow" />
    </div>
  ),
};

/** A card with a title and an optional action at its right: a link, a menu or a round icon button. */
export const TitledCards: Story = {
  name: "Titled card",
  render: () => (
    <div className="grid gap-4 lg:grid-cols-2">
      <TitledCard
        title="Best matches"
        action={
          <Button variant="link" className="px-0">
            See all
          </Button>
        }
      >
        <div className="flex flex-col gap-4">
          <ProgressBar
            label="Data platform engineer"
            detail="Atelier Brume, Paris, fit 91"
            value={88}
          />
          <ProgressBar
            label="Analytics engineer"
            detail="Kestrel Health, remote, fit 84"
            value={81}
          />
        </div>
      </TitledCard>
      <TitledCard
        title="Applications under way"
        description="The newest first"
        action={
          <Button variant="ghost" size="icon" aria-label="More actions">
            <Ellipsis />
          </Button>
        }
      >
        <ul className="flex flex-col gap-3">
          {(
            [
              [
                "Senior data engineer",
                "Lumen Freight",
                "Writing documents",
                "warning",
              ],
              [
                "Machine learning engineer",
                "Orpheo Maps",
                "Needs you",
                "danger",
              ],
              ["Product analyst", "Example Robotics", "Sent", "success"],
            ] as const
          ).map(([title, company, state, tone]) => (
            <li key={title} className="flex items-center gap-3">
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-[15px] font-semibold">
                  {title}
                </span>
                <span className="text-[13px] text-muted-foreground">
                  {company}
                </span>
              </span>
              <StatusPill tone={tone}>{state}</StatusPill>
            </li>
          ))}
        </ul>
      </TitledCard>
    </div>
  ),
};

/** A state in words on a soft tint: dark text on every tone, so it always reads. */
export const StatusPills: Story = {
  name: "Status pills",
  render: () => (
    <div className="flex flex-wrap gap-2">
      <StatusPill>In the queue</StatusPill>
      <StatusPill tone="accent">New</StatusPill>
      <StatusPill tone="warning">Writing documents</StatusPill>
      <StatusPill tone="info">Full auto</StatusPill>
      <StatusPill tone="danger">Needs you</StatusPill>
      <StatusPill tone="success">Sent</StatusPill>
    </div>
  ),
};

/** A value as a rounded bar on a light track, the value always written beside it. */
export const ProgressBars: Story = {
  name: "Progress bars",
  render: () => (
    <div className="flex max-w-md flex-col gap-4">
      <ProgressBar label="Profile" detail="7 of 9 parts filled" value={78} />
      <ProgressBar
        label="Applications this week"
        value={4}
        max={10}
        valueText="4 of 10"
      />
    </div>
  ),
};

/** Rounded bars on a light track, the accent for the value and a darker share for its part; the highlighted bar shows its figures in a dark tooltip, and a screen reader reads them as a list. */
export const BarChartBlock: Story = {
  name: "Bar chart",
  render: () => (
    <TitledCard title="Postings found per search">
      <BarChart
        label="Postings found per search"
        valueName="Found"
        partName="Of which new"
        highlight={3}
        bars={[
          { label: "Mon", value: 38, part: 12 },
          { label: "Tue", value: 74, part: 40 },
          { label: "Wed", value: 92, part: 35 },
          { label: "Thu", value: 160, part: 88 },
          { label: "Fri", value: 81, part: 52 },
          { label: "Sat", value: 120, part: 97 },
        ]}
      />
    </TitledCard>
  ),
};
