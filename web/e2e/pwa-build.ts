import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

/** The production build in dist/, which pwa-server.ts serves. */
export default function build(): void {
  execFileSync("pnpm", ["exec", "vite", "build", "--logLevel", "warn"], {
    cwd: fileURLToPath(new URL("..", import.meta.url)),
    stdio: "inherit",
  });
}
