import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { WizardAside } from "../components/wizard/wizard-aside";
import { STEP_IDS, STEP_NAMES } from "../helpers/steps";
import { STEP_PURPOSE } from "../helpers/words";

describe("what comes next, beside the open step", () => {
  it("names the next step, what it is for, and how many are left", () => {
    render(<WizardAside index={2} />);
    expect(
      screen.getByRole("heading", { name: "Up next" }),
    ).toBeInTheDocument();
    expect(screen.getByText(STEP_NAMES[STEP_IDS[3]])).toBeInTheDocument();
    expect(screen.getByText(STEP_PURPOSE[STEP_IDS[3]])).toBeInTheDocument();
    expect(
      screen.getByText("7 steps left after this one."),
    ).toBeInTheDocument();
  });

  it("says what Start does on the last step", () => {
    render(<WizardAside index={STEP_IDS.length - 1} />);
    expect(
      screen.getByRole("heading", { name: "Last step" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Start ends the setup/)).toBeInTheDocument();
  });
});
