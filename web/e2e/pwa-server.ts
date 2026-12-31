import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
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
 * else. `deploy` replaces the build by the same one whose scripts all have new names, as after a
 * change every script depends on: the names of the version before answer 404.
 */
export class PwaServer {
  private server: Server | null = null;
  private port = 0;
  private suffix = "";
  private scripts: Set<string> | null = null;
  /** Answers every page load with this status, as a proxy whose server is gone. */
  failing: number | null = null;
  /** Page loads get no answer at all. */
  silent = false;
  /** Every request for a file or a page that got one, by path. */
  readonly served: string[] = [];
  /** Every request to the api, as "PATCH /api/auth/me". */
  readonly asked: string[] = [];

  get url(): string {
    // localhost: a secure context, as service workers need.
    return `http://localhost:${this.port}`;
  }

  async start(): Promise<void> {
    const server = createServer((request, response) => {
      const { pathname } = new URL(request.url ?? "/", this.url);
      if (pathname.startsWith("/api/"))
        this.asked.push(`${request.method} ${pathname}`);
      this.answer(pathname, response);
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

  /** Puts another version online; "" is the first one again. */
  deploy(name: string): void {
    this.suffix = name && `-${name}`;
  }

  /** A file of the build as the version deployed has it: its scripts under their names there. */
  private read(file: string): Buffer {
    const content = readFileSync(path.join(DIST, path.normalize(file)));
    if (!this.suffix || !/\.(html|js)$/.test(file)) return content;
    this.scripts ??= new Set(
      readdirSync(path.join(DIST, "assets")).filter((one) =>
        one.endsWith(".js"),
      ),
    );
    const scripts = this.scripts;
    return Buffer.from(
      content
        .toString()
        .replace(/[\w.-]+\.js\b/g, (name) =>
          scripts.has(name) ? name.replace(/\.js$/, `${this.suffix}.js`) : name,
        ),
    );
  }

  private worker(): string {
    const version = createHash("sha256").update(this.read("index.html"));
    return this.read("sw.js")
      .toString()
      .replace(/"version":"[^"]+"/, `"version":"${version.digest("hex")}"`);
  }

  /** The file of the build behind this address, or null: a script of another version is gone. */
  private file(pathname: string): string | null {
    if (!pathname.startsWith("/assets/") || !pathname.endsWith(".js"))
      return pathname;
    const end = `${this.suffix}.js`;
    return pathname.endsWith(end)
      ? `${pathname.slice(0, -end.length)}.js`
      : null;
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
    if (pathname === "/sw.js") {
      send(200, "text/javascript", this.worker());
      return;
    }
    const extension = path.extname(pathname);
    const type = TYPES[extension];
    if (type) {
      const file = this.file(pathname);
      try {
        if (file === null) throw new Error("of another version");
        const content = this.read(file);
        this.served.push(pathname);
        send(200, type, content);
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
    this.served.push(pathname);
    send(200, "text/html", this.read("index.html"));
  }
}
