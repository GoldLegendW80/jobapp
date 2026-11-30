/// <reference types="node" />
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

/*
 * The colour pairs of the design system, measured from the tokens of src/index.css as the
 * browser paints them: every text token on every ground it sits on reads at 4.5:1 or more, light
 * and dark; a field's border and a focus ring at 3:1 (WCAG 1.4.11). Storybook's Foundations,
 * Color shows the same pairs live.
 */

const css = readFileSync(
  path.join(path.dirname(fileURLToPath(import.meta.url)), "../../index.css"),
  "utf8",
);

type Rgba = [number, number, number, number];

function block(after: string): Map<string, string> {
  const start = css.indexOf(after);
  if (start < 0) throw new Error(`no block after ${after}`);
  const body = css.slice(start + after.length, css.indexOf("}", start));
  const tokens = new Map<string, string>();
  for (const [, name, value] of body.matchAll(/--([\w-]+):\s*([^;]+);/g))
    if (name && value) tokens.set(name, value.trim());
  return tokens;
}

const LIGHT = block(":root {\n  color-scheme: light;");
const DARK = new Map([...LIGHT, ...block("@variant dark {")]);

const encode = (linear: number) => {
  const c = Math.min(1, Math.max(0, linear));
  return c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055;
};
const decode = (channel: number) =>
  channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;

/** A token's value as gamma encoded sRGB (0 to 1) with its alpha: hex or oklch, as index.css writes them. */
function parse(value: string): Rgba {
  const hex = /^#([0-9a-f]{6})$/i.exec(value);
  if (hex?.[1]) {
    const n = Number.parseInt(hex[1], 16);
    return [(n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255, 1];
  }
  const ok = /^oklch\(([\d.]+) ([\d.]+) ([\d.]+)(?: \/ ([\d.]+)(%?))?\)$/.exec(
    value,
  );
  if (!ok) throw new Error(`cannot read ${value}`);
  const [L, C, H] = [Number(ok[1]), Number(ok[2]), Number(ok[3])];
  const alpha = ok[4] ? Number(ok[4]) / (ok[5] ? 100 : 1) : 1;
  const a = C * Math.cos((H * Math.PI) / 180);
  const b = C * Math.sin((H * Math.PI) / 180);
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    encode(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
    encode(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
    encode(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s),
    alpha,
  ];
}

/** `top` painted over `ground` at `share` of its own alpha, as `bg-x/10` paints. */
function over(top: Rgba, ground: Rgba, share = 1): Rgba {
  const alpha = top[3] * share;
  return [0, 1, 2].map(
    (i) => top[i]! * alpha + ground[i]! * (1 - alpha),
  ) as unknown as Rgba;
}

function luminance([r, g, b]: Rgba) {
  return 0.2126 * decode(r) + 0.7152 * decode(g) + 0.0722 * decode(b);
}

function ratio(a: Rgba, b: Rgba) {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light! + 0.05) / (dark! + 0.05);
}

/** The contrast of token `text` on token `ground`, the ground itself painted on `under`. */
function pair(
  tokens: Map<string, string>,
  text: string,
  ground: string,
  options: { under?: string; tint?: number } = {},
) {
  const read = (name: string) => {
    const value = tokens.get(name);
    if (!value) throw new Error(`no token --${name}`);
    return parse(value);
  };
  const base = read(options.under ?? "background");
  const surface = over(read(ground), base, options.tint ?? 1);
  return ratio(over(read(text), surface), surface);
}

const TEXT_PAIRS: [text: string, ground: string][] = [
  ["foreground", "background"],
  ["foreground", "canvas"],
  ["card-foreground", "card"],
  ["popover-foreground", "popover"],
  ["primary-foreground", "primary"],
  ["secondary-foreground", "secondary"],
  ["muted-foreground", "muted"],
  ["muted-foreground", "background"],
  ["muted-foreground", "card"],
  ["muted-foreground", "secondary"],
  ["accent-foreground", "accent"],
  ["brand-foreground", "brand"],
  ["highlight-foreground", "highlight"],
  ["sidebar-foreground", "sidebar"],
  ["sidebar-foreground", "sidebar-muted"],
  ["sidebar-muted-foreground", "sidebar"],
  ["sidebar-muted-foreground", "sidebar-muted"],
  ["sidebar-accent-foreground", "sidebar-accent"],
  ["brand-foreground", "sidebar-accent"],
  ["sidebar-foreground", "sidebar-border"],
  ...(["success", "warning", "info", "destructive"] as const).flatMap(
    (tone): [string, string][] => [
      [tone, "background"],
      [tone, "card"],
      [`${tone}-foreground`, tone],
    ],
  ),
];

/** The status pill and the delta pill: dark text on a tone's 15% tint over the panel. */
const TINTS = ["success", "warning", "info", "destructive", "brand"] as const;

describe.each([
  ["light", LIGHT],
  ["dark", DARK],
])("the %s theme", (_, tokens) => {
  it.each(TEXT_PAIRS)("reads %s on %s at 4.5:1", (text, ground) => {
    expect(pair(tokens, text, ground)).toBeGreaterThanOrEqual(4.5);
  });

  it.each(TINTS)("reads the foreground on a 15%% tint of %s", (tone) => {
    expect(
      pair(tokens, "foreground", tone, { tint: 0.15 }),
    ).toBeGreaterThanOrEqual(4.5);
  });

  it.each(["success", "warning", "info", "destructive"])(
    "reads %s on its own 10%% tint",
    (tone) => {
      expect(
        ratio(
          over(parse(tokens.get(tone)!), parse(tokens.get("background")!)),
          over(parse(tokens.get(tone)!), parse(tokens.get("background")!), 0.1),
        ),
      ).toBeGreaterThanOrEqual(4.5);
    },
  );

  it("shows a field's border and the focus rings at 3:1", () => {
    expect(pair(tokens, "input", "background")).toBeGreaterThanOrEqual(3);
    expect(pair(tokens, "ring", "background")).toBeGreaterThanOrEqual(3);
    expect(pair(tokens, "sidebar-ring", "sidebar")).toBeGreaterThanOrEqual(3);
  });

  it("parts the frame from the ground around it", () => {
    expect(pair(tokens, "frame", "canvas")).toBeGreaterThan(1.05);
  });
});

describe("the parser", () => {
  it("reads oklch as the browser does", () => {
    // oklch(0.22 0 0) is #1b1b1b, oklch(1 0 0) white.
    expect(
      parse("oklch(1 0 0)")
        .slice(0, 3)
        .map((c) => Math.round(c * 255)),
    ).toEqual([255, 255, 255]);
    expect(
      parse("oklch(0.22 0 0)")
        .slice(0, 3)
        .map((c) => Math.round(c * 255)),
    ).toEqual([27, 27, 27]);
  });

  it("fails a pair under 4.5:1", () => {
    expect(ratio(parse("#ffd60a"), parse("#ffffff"))).toBeLessThan(4.5);
  });
});
