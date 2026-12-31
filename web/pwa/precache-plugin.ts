import { createHash } from "node:crypto";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { transformWithOxc, type Plugin } from "vite";

const SOURCE = fileURLToPath(new URL("./service-worker.ts", import.meta.url));

/** Kept at install: every script and style, and the app's own font. The rest (Discover's
 * animations, the fonts of the CV templates) is kept the first time a page uses it. */
function keptAtInstall(file: string): boolean {
  return /^assets\/(.+\.(js|css)|outfit-.+\.woff2)$/.test(file);
}

/** Writes /sw.js after the app's build: service-worker.ts, with the list of what this build made. */
export function serviceWorker(): Plugin {
  return {
    name: "jobapp:service-worker",
    apply: "build",
    async writeBundle({ dir }, bundle) {
      // Storybook builds with this config too, and has no index.html.
      if (!dir || !("index.html" in bundle)) return;
      const html = await readFile(path.join(dir, "index.html"));
      const entry = /<script type="module"[^>]* src="([^"]+)"/.exec(
        html.toString(),
      )?.[1];
      if (!entry) throw new Error("index.html loads no entry script");
      const precache = {
        version: createHash("sha256").update(html).digest("hex"),
        entry,
        assets: Object.keys(bundle)
          .filter(keptAtInstall)
          .sort()
          .map((file) => `/${file}`),
      };
      const { code } = await transformWithOxc(
        await readFile(SOURCE, "utf8"),
        SOURCE,
        { sourcemap: false },
      );
      await writeFile(
        path.join(dir, "sw.js"),
        `const PRECACHE = ${JSON.stringify(precache)};\n${code}`,
      );
    },
  };
}
