import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";

import { FiltersToolbar } from "@/components/shared/jobs/filters/filters-toolbar";
import { ScheduleSearch } from "@/components/shared/jobs/schedule-search";
import { Toaster } from "@/components/ui/sonner";
import { fakeFacets } from "@/design-system/fixtures/job-filters";
import { MAIN_SEARCH } from "@/design-system/fixtures/saved-searches";
import { EMPTY_FILTERS } from "@/features/jobs/helpers/filters";
import { renderWithQuery } from "@/test/render";
import { fakeSearches } from "@/test/searches";

// The chunks a deploy removed from the server.
vi.mock("@/components/shared/jobs/schedule-dialog", () => {
  throw new Error("gone");
});
vi.mock("@/components/shared/jobs/filters/fit-histogram", () => {
  throw new Error("gone");
});
vi.mock("@/components/shared/jobs/filters/date-range", () => {
  throw new Error("gone");
});

beforeEach(() => {
  // React prints the errors these tests throw.
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  fakeSearches({ saved: [] });
});

it("Filters opens without its chart and its dates, and says so", async () => {
  fakeFacets();
  renderWithQuery(
    <MemoryRouter>
      <FiltersToolbar
        filters={EMPTY_FILTERS}
        onChange={vi.fn()}
        summary={undefined}
      />
    </MemoryRouter>,
  );
  await userEvent.click(screen.getByRole("button", { name: /^Filters/ }));
  expect(
    await screen.findByText(/^The chart could not be loaded/),
  ).toBeInTheDocument();
  expect(
    await screen.findByText(/^The date filter could not be loaded/),
  ).toBeInTheDocument();
  expect(screen.getByRole("dialog")).toBeInTheDocument();
});

it("a schedule that cannot open is said, and the page stays", async () => {
  renderWithQuery(
    <>
      <ScheduleSearch search={MAIN_SEARCH}>
        {(open) => <button onClick={open}>Schedule</button>}
      </ScheduleSearch>
      <Toaster />
    </>,
  );
  await userEvent.click(screen.getByRole("button", { name: "Schedule" }));
  expect(
    await screen.findByText(/^The schedule could not be opened/),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Schedule" })).toBeInTheDocument();
});
