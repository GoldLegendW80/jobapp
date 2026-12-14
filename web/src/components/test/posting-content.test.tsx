import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PostingContent } from "@/components/shared/jobs/posting/posting-content";
import { TooltipProvider } from "@/components/ui/tooltip";
import { makeDetail } from "@/test/jobs";

function show(posting_text: string) {
  render(
    <TooltipProvider>
      <PostingContent job={makeDetail({ posting_text })} link={null} />
    </TooltipProvider>,
  );
  return screen.getByTestId("posting-text");
}

describe("PostingContent's text", () => {
  it("shows the posting's headings, lists and paragraphs", () => {
    const text = show(
      [
        "Example Robotics builds painting robots.",
        "",
        "Requirements:",
        "- Five years of **Python**",
        "- Some SQL",
        "",
        "Steps",
        "1. A call",
        "2. A visit",
      ].join("\n"),
    );
    expect(
      within(text)
        .getAllByRole("heading", { level: 3 })
        .map((h) => h.textContent),
    ).toEqual(["Requirements:", "Steps"]);
    const [bullets, steps] = within(text).getAllByRole("list");
    expect(bullets!.tagName).toBe("UL");
    expect(
      within(bullets!)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["•Five years of Python", "•Some SQL"]);
    expect(within(bullets!).getByText("Python").tagName).toBe("STRONG");
    expect(steps!.tagName).toBe("OL");
    expect(within(steps!).getByText("2.")).toBeVisible();
    expect(text.querySelector("p")).toHaveTextContent(
      "Example Robotics builds painting robots.",
    );
  });

  it("keeps the text in a measure of about 70 characters", () => {
    expect(show("We build example robots.")).toHaveClass("max-w-[70ch]");
  });

  it("renders markup and links of the posting as text, never as elements", () => {
    const text = show(
      [
        "**<img src=x onerror=window.__xss=1>**",
        "- <script>window.__xss = 2</script>",
        "[click](javascript:alert(1)) and [site](https://jobs.example.org/1)",
      ].join("\n"),
    );
    expect(text.querySelector("img, script, a, iframe")).toBeNull();
    expect(
      within(text).getByText("<img src=x onerror=window.__xss=1>"),
    ).toBeInTheDocument();
    expect(
      within(text).getByText("<script>window.__xss = 2</script>"),
    ).toBeInTheDocument();
    expect(
      within(text).getByText(
        "[click](javascript:alert(1)) and site (https://jobs.example.org/1)",
      ),
    ).toBeInTheDocument();
  });
});
