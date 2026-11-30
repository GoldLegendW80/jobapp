import { render, screen, within } from "@testing-library/react";
import { Send } from "lucide-react";
import { describe, expect, it } from "vitest";

import { BarChart } from "@/components/blocks/bar-chart";
import { KeyFigure } from "@/components/blocks/key-figure";
import { ProgressBar } from "@/components/blocks/progress-bar";
import { StatusPill } from "@/components/blocks/status-pill";
import { TitledCard } from "@/components/blocks/titled-card";
import { Button } from "@/components/ui/button";

describe("the blocks of the new look", () => {
  it("names a titled card by its title, with its line and its action", () => {
    render(
      <TitledCard
        title="Applications under way"
        description="The newest first"
        action={<Button variant="link">See all</Button>}
      >
        <p>Three applications</p>
      </TitledCard>,
    );
    const card = screen.getByRole("region", { name: "Applications under way" });
    expect(within(card).getByRole("heading", { level: 2 })).toHaveTextContent(
      "Applications under way",
    );
    expect(card).toHaveTextContent("The newest first");
    expect(within(card).getByRole("button", { name: "See all" })).toBeVisible();
  });

  it("writes a key figure's delta in words, its tone only a tint", () => {
    render(
      <KeyFigure
        label="Applications sent"
        value="14"
        icon={Send}
        delta={{ text: "+5 sent", tone: "good" }}
        note="since yesterday"
      />,
    );
    expect(screen.getByText("Applications sent")).toBeVisible();
    expect(screen.getByText("14")).toBeVisible();
    const pill = screen.getByText("+5 sent");
    expect(pill).toHaveAttribute("data-tone", "success");
    expect(pill.parentElement).toHaveTextContent("+5 sentsince yesterday");
  });

  it("tints a status pill by its tone and keeps its words", () => {
    render(<StatusPill tone="danger">Needs you</StatusPill>);
    const pill = screen.getByText("Needs you");
    expect(pill).toHaveAttribute("data-tone", "danger");
    expect(pill.className).toContain("bg-destructive/15");
    expect(pill.className).toContain("text-foreground");
  });

  it("names a progress bar by its label and says its value in words", () => {
    render(
      <ProgressBar
        label="Applied AI engineer"
        detail="Example Robotics, Lyon"
        value={4}
        max={8}
        valueText="4 of 8"
      />,
    );
    const bar = screen.getByRole("progressbar", {
      name: "Applied AI engineer",
    });
    expect(bar).toHaveAttribute("aria-valuenow", "50");
    expect(bar).toHaveAttribute("aria-valuetext", "4 of 8");
  });

  it("reads a bar chart's figures as a list, the part named", () => {
    render(
      <BarChart
        label="Postings found per search"
        valueName="Found"
        partName="Of which new"
        highlight={1}
        bars={[
          { label: "Mon", value: 43, part: 13 },
          { label: "Tue", value: 90, part: 65 },
        ]}
      />,
    );
    const chart = screen.getByRole("figure", {
      name: "Postings found per search",
    });
    expect(
      within(chart)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual([
      "Mon: 43 found, 13 of which new",
      "Tue: 90 found, 65 of which new",
    ]);
  });
});
