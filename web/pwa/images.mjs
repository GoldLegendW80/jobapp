/**
 * Draws the images of the installed app into public/: the icons, the launch images of iPhones and
 * iPads, and the screenshots of the install dialog. Run by hand when the mark or a page changes:
 *
 *   pnpm exec storybook build -o storybook-static --quiet   # for the screenshots, invented data
 *   node pwa/images.mjs
 */
import { readFile, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";
import { __iconData as briefcase } from "lucide-react/dist/esm/icons/briefcase-business.mjs";
import { __iconData as compass } from "lucide-react/dist/esm/icons/compass.mjs";
import { __iconData as send } from "lucide-react/dist/esm/icons/send.mjs";

const web = fileURLToPath(new URL("..", import.meta.url));
const out = (name) => path.join(web, "public", name);
const YELLOW = "#ffd60a";
const DARK = "#151515";

const drawing = (icon) =>
  icon.node
    .map(([tag, { key: _, ...attributes }]) => {
      const list = Object.entries(attributes).map(([k, v]) => `${k}="${v}"`);
      return `<${tag} ${list.join(" ")}/>`;
    })
    .join("");

/** The mark: the briefcase on yellow. `glyph`: its share of the width; `corner`: of the square's. */
const mark = ({
  width,
  height = width,
  tile,
  glyph,
  corner,
  icon = briefcase,
  ground,
}) => {
  const x = (width - tile) / 2;
  const y = (height - tile) / 2;
  const size = tile * glyph;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">${
    ground ? `<rect width="${width}" height="${height}" fill="${ground}"/>` : ""
  }<rect x="${x}" y="${y}" width="${tile}" height="${tile}" rx="${tile * corner}" fill="${YELLOW}"/><g transform="translate(${(width - size) / 2} ${(height - size) / 2}) scale(${size / 24})" fill="none" stroke="${DARK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${drawing(icon)}</g></svg>`;
};

const browser = await chromium.launch();

async function png(name, svg, width, height = width) {
  const page = await browser.newPage({ viewport: { width, height } });
  await page.setContent(
    `<style>body{margin:0}svg{display:block}</style>${svg}`,
  );
  await page.screenshot({ path: out(name), omitBackground: true });
  await page.close();
}

await writeFile(
  out("favicon.svg"),
  `${mark({ width: 32, tile: 32, glyph: 0.62, corner: 0.22 })}\n`,
);
for (const size of [192, 512]) {
  await png(
    `icons/icon-${size}.png`,
    mark({ width: size, tile: size, glyph: 0.58, corner: 0.22 }),
    size,
  );
  // The system cuts its own shape: the ground fills the square, the drawing stays in the middle.
  await png(
    `icons/maskable-${size}.png`,
    mark({ width: size, tile: size, glyph: 0.46, corner: 0 }),
    size,
  );
}
await png(
  "icons/apple-touch-icon.png",
  mark({ width: 180, tile: 180, glyph: 0.56, corner: 0 }),
  180,
);
// Beside a notification on Android: the system reads its shape alone, and paints it.
await png(
  "icons/badge.png",
  `<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${drawing(briefcase)}</svg>`,
  96,
);
for (const [name, icon] of Object.entries({
  jobs: briefcase,
  discover: compass,
  applications: send,
}))
  await png(
    `icons/shortcut-${name}.png`,
    mark({ width: 96, tile: 96, glyph: 0.54, corner: 0.5, icon }),
    96,
  );

const sizes = JSON.parse(
  await readFile(new URL("launch-sizes.json", import.meta.url), "utf8"),
);
for (const [w, h, ratio] of sizes) {
  const [width, height] = [w * ratio, h * ratio];
  await png(
    `launch/${width}x${height}.png`,
    mark({
      width,
      height,
      tile: 112 * ratio,
      glyph: 0.58,
      corner: 0.22,
      ground: DARK,
    }),
    width,
    height,
  );
}

const root = path.join(web, "storybook-static");
const TYPES = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".svg": "image/svg+xml",
  ".json": "application/json",
  ".wasm": "application/wasm",
};
const server = createServer((request, response) => {
  const file = path.join(
    root,
    path.normalize(new URL(request.url, "http://x").pathname),
  );
  readFile(file).then(
    (body) => {
      response.setHeader(
        "Content-Type",
        TYPES[path.extname(file)] ?? "application/octet-stream",
      );
      response.end(body);
    },
    () => response.writeHead(404).end(),
  );
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const shots = [
  [
    "overview-wide",
    "pages-overview-overview--see-what-needs-you",
    1280,
    720,
    1,
  ],
  ["jobs-wide", "pages-jobs-jobs--browse-postings", 1280, 720, 1],
  [
    "overview-phone",
    "pages-overview-overview--see-what-needs-you",
    390,
    844,
    2,
  ],
  ["jobs-phone", "pages-jobs-jobs--browse-on-my-phone", 390, 844, 2],
  [
    "discover-phone",
    "pages-discover-discover--discover-on-a-phone",
    390,
    844,
    2,
  ],
];
for (const [name, story, width, height, deviceScaleFactor] of shots) {
  const page = await browser.newPage({
    viewport: { width, height },
    deviceScaleFactor,
    reducedMotion: "reduce",
  });
  await page.goto(
    `http://127.0.0.1:${server.address().port}/iframe.html?id=${story}&viewMode=story`,
  );
  await page.getByRole("heading", { level: 1 }).first().waitFor();
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(1000);
  await page.screenshot({ path: out(`screenshots/${name}.png`) });
  await page.close();
}
server.close();
await browser.close();
