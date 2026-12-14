import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { InputGroup } from "@/components/ui/input-group";
import { NativeSelect } from "@/components/ui/native-select";
import { Toggle } from "@/components/ui/toggle";
import { cn } from "@/lib/utils";

const indexCss = readFileSync(
  path.join(path.dirname(fileURLToPath(import.meta.url)), "../../index.css"),
  "utf8",
);
const OVERRIDES = ["h-auto p-0", "size-12", "h-8", "h-11", "size-6", "px-2"];
const RESPONSIVE_SIZE = /(^|\s)sm:(h|size|px|min-w)-/;

function classOf(element: Element | null): string {
  if (!element) throw new Error("element not rendered");
  return element.getAttribute("class") ?? "";
}

const CONTROLS = {
  Button: (override?: string) =>
    classOf(
      render(<Button className={override}>Go</Button>).container
        .firstElementChild,
    ),
  "Button icon": (override?: string) =>
    classOf(
      render(<Button size="icon" className={override} aria-label="Go" />)
        .container.firstElementChild,
    ),
  "Button lg": (override?: string) =>
    classOf(
      render(
        <Button size="lg" className={override}>
          Go
        </Button>,
      ).container.firstElementChild,
    ),
  "Button icon-lg": (override?: string) =>
    classOf(
      render(<Button size="icon-lg" className={override} aria-label="Go" />)
        .container.firstElementChild,
    ),
  Input: (override?: string) =>
    classOf(
      render(
        <Input className={override} aria-label="Name" />,
      ).container.querySelector("input"),
    ),
  NativeSelect: (override?: string) =>
    classOf(
      render(
        <NativeSelect className={override} aria-label="Pick">
          <option>One</option>
        </NativeSelect>,
      ).container.querySelector("select"),
    ),
  InputGroup: (override?: string) =>
    classOf(
      render(<InputGroup className={override} />).container.firstElementChild,
    ),
  Toggle: (override?: string) =>
    classOf(
      render(<Toggle className={override} aria-label="Bold" />).container
        .firstElementChild,
    ),
} satisfies Record<string, (override?: string) => string>;
type Control = keyof typeof CONTROLS;

// The value a custom property takes in index.css, outside and inside its sm block.
function controlVar(name: string): { phone: string; sm: string } {
  const block = indexCss.match(
    /:root \{\s*--control-h:[\s\S]*?@variant sm \{([\s\S]*?)\}/,
  );
  if (!block) throw new Error("control density block missing from index.css");
  const [base = "", smPart = ""] = [block[0].split("@variant sm")[0], block[1]];
  const read = (text: string) =>
    text.match(new RegExp(`${name}:\\s*([^;]+);`))?.[1]?.trim() ?? "";
  return { phone: read(base), sm: read(smPart) };
}

describe("control density", () => {
  it.each(Object.keys(CONTROLS) as Control[])(
    "%s: a call site's size override leaves no sm: size class",
    (name) => {
      for (const override of OVERRIDES) {
        const classes = CONTROLS[name](override);
        expect(classes, `${name} with ${override}`).not.toMatch(
          RESPONSIVE_SIZE,
        );
        for (const token of override.split(" "))
          expect(classes.split(" ")).toContain(token);
      }
    },
  );

  it("an unprefixed height or size override replaces the density height", () => {
    for (const override of ["h-auto p-0", "size-12", "h-8"]) {
      const classes = cn(buttonVariants(), override);
      expect(classes).not.toContain("h-(--control-h)");
      expect(classes).not.toMatch(RESPONSIVE_SIZE);
    }
    expect(cn(buttonVariants(), "h-auto p-0")).not.toContain(
      "px-(--control-px)",
    );
  });

  it("the defaults carry the density variables", () => {
    for (const name of [
      "Button",
      "Input",
      "NativeSelect",
      "InputGroup",
      "Toggle",
    ] as const) {
      expect(CONTROLS[name]().split(" "), name).toContain("h-(--control-h)");
    }
    expect(CONTROLS["Button icon"]().split(" ")).toContain(
      "size-(--control-h)",
    );
    expect(CONTROLS["Button lg"]().split(" ")).toContain("h-(--control-lg-h)");
    expect(CONTROLS["Button icon-lg"]().split(" ")).toContain(
      "size-(--control-lg-h)",
    );
  });

  it("controls are 40 px (44 large) on a phone and 36 px (40 large) from sm", () => {
    expect(controlVar("--control-h")).toEqual({
      phone: "2.5rem",
      sm: "2.25rem",
    });
    expect(controlVar("--control-lg-h")).toEqual({
      phone: "2.75rem",
      sm: "2.5rem",
    });
  });
});
