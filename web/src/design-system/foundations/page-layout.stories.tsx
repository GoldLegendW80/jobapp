import type { Meta, StoryObj } from "@storybook/react-vite";

import { FitPanel } from "@/components/blocks/fit-panel";
import { Page } from "@/components/blocks/page";
import { PageHeader } from "@/components/blocks/page-header";
import { Section } from "@/components/blocks/section";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
} from "@/components/ui/table";

const meta = {
  title: "Foundations/Page layout",
  tags: ["autodocs"],
  parameters: {
    docs: {
      description: {
        component:
          "No page scrolls (owner, 2026-12-26): on a window of 1280 by 640 or more (the `fit:` variant, `useFitsScreen`) the white panel of the shell does not scroll. The page takes the height the panel leaves, its header and actions stay in view, and only its long parts scroll, each in a panel of its own. A page never shrinks below the floors of its blocks: data longer than the stories scrolls the panel rather than run under the footer. Below that size the page flows and the panel scrolls it; a phone scrolls the window. web/e2e/screen-fit-routes.spec.ts checks every route at 1280 by 720 and 1512 by 778: the panel does not scroll and nothing runs under the footer.",
      },
    },
  },
} satisfies Meta;

export default meta;
type Story = StoryObj<typeof meta>;

const BLOCKS = [
  [
    "Page fill",
    "The page takes the height the panel leaves; PageTabs fill passes it to the open tab.",
  ],
  [
    "FitPanel",
    "The one scrolling block: takes the height its column leaves and scrolls what it holds, out of the flow. A tab stop only while it overflows; Section headings stick at its top.",
  ],
  [
    "Section fill",
    "A Section whose content is a FitPanel under its heading and actions; scrolls={false} leaves the scrolling to the content.",
  ],
  [
    "PageBody fill",
    "A main column and a side rail that each scroll on their own; stacked in a narrow body, the body scrolls in its box.",
  ],
  [
    "FitArea, FitTabs",
    "The room under the header for figures above panels, and views without an address whose open panel scrolls.",
  ],
  ["Parts", "A long page as a list of parts and the open part, in a FitPanel."],
] as const;

/** The blocks a page fits the screen with, and what each one is for. */
export const Blocks: Story = {
  render: () => (
    <Table className="max-w-3xl">
      <TableBody>
        {BLOCKS.map(([name, use]) => (
          <TableRow key={name} className="align-top">
            <TableHead scope="row" className="w-40 font-medium">
              <code>{name}</code>
            </TableHead>
            <TableCell className="whitespace-normal text-muted-foreground">
              {use}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  ),
};

const RUNS = Array.from({ length: 24 }, (_, index) => ({
  id: index,
  title: `Search run ${String(index + 1)}`,
  words: "Found 12 postings at Example Robotics and Example Labs.",
}));

/**
 * A page in a box the height of a laptop's panel: the header and its action stay in view, the
 * long list scrolls in its own panel, and the box itself never scrolls.
 */
export const APageThatFits: Story = {
  render: () => (
    <div className="flex h-[32rem] flex-col overflow-hidden rounded-[1.375rem] border bg-background p-5">
      <Page fill>
        <PageHeader
          title="Activity"
          description="What runs now first, then what ended."
          actions={<Button>Run a search</Button>}
        />
        <Section
          fill
          title="Ended runs"
          description="The list scrolls here; the heading and the page stay."
          actions={
            <Button variant="outline" size="sm">
              Clear
            </Button>
          }
        >
          {RUNS.map((run) => (
            <Card key={run.id}>
              <CardContent className="flex flex-col gap-0.5">
                <span className="font-medium">{run.title}</span>
                <span className="text-muted-foreground">{run.words}</span>
              </CardContent>
            </Card>
          ))}
        </Section>
      </Page>
    </div>
  ),
};

/** A FitPanel on its own, named, in a column of a fixed height. */
export const AScrollingPanel: Story = {
  render: () => (
    <div className="flex h-72 max-w-md flex-col gap-3 rounded-xl border p-4">
      <p className="text-sm font-medium">Stays in view</p>
      <FitPanel fit label="Runs" className="flex flex-col gap-2">
        {RUNS.map((run) => (
          <p key={run.id} className="text-sm">
            {run.title}
          </p>
        ))}
      </FitPanel>
    </div>
  ),
};
