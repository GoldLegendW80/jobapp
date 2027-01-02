const BROWSERS: [RegExp, string][] = [
  [/Edg/, "Edge"],
  [/OPR\//, "Opera"],
  [/SamsungBrowser/, "Samsung Internet"],
  [/Firefox|FxiOS/, "Firefox"],
  [/Chrom|CriOS/, "Chrome"],
  [/Safari/, "Safari"],
];
const SYSTEMS: [RegExp, string][] = [
  [/iPhone|iPod/, "iPhone"],
  [/iPad/, "iPad"],
  [/Android/, "Android"],
  [/Windows/, "Windows"],
  [/CrOS/, "ChromeOS"],
  [/Macintosh/, "Mac"],
  [/Linux/, "Linux"],
];

/** "Chrome on Android", from what the browser said at sign in. */
export function deviceName(userAgent: string | null): string {
  const of = (names: [RegExp, string][]) =>
    names.find(([says]) => says.test(userAgent ?? ""))?.[1];
  const browser = of(BROWSERS);
  const system = of(SYSTEMS);
  // The installed app of an iPhone does not say Safari.
  if (browser && system) return `${browser} on ${system}`;
  return browser ?? system ?? "Another browser";
}
