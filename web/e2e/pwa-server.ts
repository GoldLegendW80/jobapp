import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { createServer, type Server, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DIST = fileURLToPath(new URL("../dist", import.meta.url));
const TYPES: Record<string, string> = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".woff2": "font/woff2",
  ".webmanifest": "application/manifest+json",
};

const USER = {
  id: "00000000-0000-4000-8000-000000000001",
  email: "e2e-pwa@example.org",
  name: "Robin Example",
  role: "admin",
  created_at: "2026-10-08T10:00:00Z",
  last_login_at: null,
};

/**
 * The build as caddy/Caddyfile serves it (hashed files kept for a year, a missing one a 404, any
 * other address index.html, never kept), with a signed in admin and an api that knows nothing
 * else. `deploy` replaces the build by the same one under new names, as a new version has.
 */
export class PwaServer {
  private server: Server | null = null;
  private port = 0;
  private suffix = "";
  /** Answers every page load with this status, as a proxy whose server is gone. */
  failing: number | null = null;
  /** Page loads get no answer at all. */
  silent = false;
  /** Every request for a file or a page, by path. */
  readonly served: string[] = [];

  get url(): string {
    // localhost: a secure context, as service workers need.
    return `http://localhost:${this.port}`;
  }

  async start(): Promise<void> {
    const server = createServer((request, response) => {
      this.answer(new URL(request.url ?? "/", this.url).pathname, response);
    });
    await new Promise<void>((resolve) => {
      server.listen(this.port, "localhost", resolve);
    });
    this.port = (server.address() as AddressInfo).port;
    this.server = server;
  }

  async stop(): Promise<void> {
    const server = this.server;
    this.server = null;
    if (!server) return;
    await new Promise<void>((resolve) => {
      server.close(() => {
        resolve();
      });
      server.closeAllConnections();
    });
  }

  deploy(name: string): void {
    this.suffix = `-${name}`;
  }

  /** index.html of the version deployed: its entry script has a name of its own. */
  private html(): string {
    const html = readFileSync(path.join(DIST, "index.html"), "utf8");
    return html.replace(
      /(<script type="module"[^>]* src="\/assets\/[^"]+)\.js"/,
      `$1${this.suffix}.js"`,
    );
  }

  private worker(): string {
    const code = readFileSync(path.join(DIST, "sw.js"), "utf8");
    if (!this.suffix) return code;
    const html = this.html();
    return code
      .replace(
        /"version":"[^"]+"/,
        `"version":"${createHash("sha256").update(html).digest("hex")}"`,
      )
      .replace(/("entry":"[^"]+)\.js"/, `$1${this.suffix}.js"`);
  }

  private answer(pathname: string, response: ServerResponse): void {
    const send = (status: number, type: string, body: string | Buffer) => {
      response.writeHead(status, {
        "Content-Type": type,
        "Cache-Control": pathname.startsWith("/assets/")
          ? "public, max-age=31536000, immutable"
          : "no-cache",
      });
      response.end(body);
    };
    if (pathname.startsWith("/api/")) {
      const known =
        pathname === "/api/auth/me"
          ? USER
          : pathname === "/api/health"
            ? { status: "ok" }
            : null;
      send(
        known ? 200 : 404,
        "application/json",
        JSON.stringify(known ?? { detail: "Not here." }),
      );
      return;
    }
    this.served.push(pathname);
    if (pathname === "/sw.js") {
      send(200, "text/javascript", this.worker());
      return;
    }
    const extension = path.extname(pathname);
    const type = TYPES[extension];
    if (type) {
      const file = pathname.replace(`${this.suffix}.js`, ".js");
      try {
        send(200, type, readFileSync(path.join(DIST, path.normalize(file))));
      } catch {
        send(404, "text/plain", "404 Not Found");
      }
      return;
    }
    if (this.silent) return;
    if (this.failing !== null) {
      send(this.failing, "text/plain", "The server is gone");
      return;
    }
    send(200, "text/html", this.html());
  }
}
