import {
  expect,
  test as base,
  type BrowserContext,
  type Page,
  type Worker,
} from "@playwright/test";

import { PwaServer } from "./pwa-server";

const test = base.extend<{ app: PwaServer }>({
  // eslint-disable-next-line no-empty-pattern -- Playwright reads the fixtures from the pattern.
  app: async ({}, run) => {
    const app = new PwaServer();
    await app.start();
    await run(app);
    await app.stop();
  },
});

const heading = (page: Page) =>
  page.getByRole("heading", { level: 1, name: /^Welcome back/ });

/** Opens the app and waits until its files are on the device and the worker answers the page. */
async function openInstalled(page: Page, app: PwaServer): Promise<void> {
  await page.goto(`${app.url}/overview`);
  await expect(heading(page)).toBeVisible();
  await page.waitForFunction(
    () => navigator.serviceWorker.controller?.state === "activated",
  );
}

/** The worker's own note: the names of the active version's cache and of the one before it. */
const RECORD = "jobapp-versions";

/** Every address kept on the device, by version. */
const kept = (page: Page) =>
  page.evaluate(async (record) => {
    const all: Record<string, string[]> = {};
    for (const name of await caches.keys()) {
      if (name === record) continue;
      const requests = await (await caches.open(name)).keys();
      all[name] = requests.map((request) => new URL(request.url).pathname);
    }
    return all;
  }, RECORD);

const recorded = (page: Page) =>
  page.evaluate(async (record) => {
    const cache = await caches.open(record);
    const requests = await cache.keys();
    const response = await cache.match("/versions");
    return {
      paths: requests.map((request) => new URL(request.url).pathname),
      versions: (await response?.json()) as {
        current: string;
        previous?: string;
      },
    };
  }, RECORD);

/** Puts a version online and has the browser look for it, as it does on a page load, until its
 * worker is the active one. The page stays open. */
async function deployed(
  page: Page,
  app: PwaServer,
  name: string,
): Promise<void> {
  const before = (await recorded(page)).versions.current;
  app.deploy(name);
  await page.evaluate(async () => {
    await (await navigator.serviceWorker.getRegistration())?.update();
  });
  await expect
    .poll(async () => (await recorded(page)).versions.current)
    .not.toBe(before);
  await page.waitForFunction(
    () => navigator.serviceWorker.controller?.state === "activated",
  );
}

const entry = (page: Page) =>
  page.locator('script[type="module"][src]').first();
const applications = (page: Page) =>
  page.getByRole("heading", { level: 1, name: "Applications" });

test("Chromium finds nothing that stops the install, and every image is as announced", async ({
  page,
  app,
}) => {
  await openInstalled(page, app);
  const devtools = await page.context().newCDPSession(page);
  const { installabilityErrors } = await devtools.send(
    "Page.getInstallabilityErrors",
  );
  // A test's browser window is always a private one.
  expect(
    installabilityErrors
      .map((error) => error.errorId)
      .filter((id) => id !== "in-incognito"),
  ).toEqual([]);
  const read = await devtools.send("Page.getAppManifest");
  expect(read.errors).toEqual([]);
  interface Image {
    src: string;
    sizes: string;
  }
  const manifest = JSON.parse(read.data ?? "{}") as {
    icons: Image[];
    screenshots: Image[];
    shortcuts: { url: string; icons: Image[] }[];
  };
  const links = await page
    .locator('link[rel="apple-touch-startup-image"]')
    .evaluateAll((all) =>
      all.map((link) => {
        const src = link.getAttribute("href") ?? "";
        const media = link.getAttribute("media") ?? "";
        const [width, height, ratio] = [
          /device-width: (\d+)/,
          /device-height: (\d+)/,
          /ratio: (\d+)/,
        ].map((part) => Number(part.exec(media)?.[1]));
        return { src, sizes: `${width! * ratio!}x${height! * ratio!}` };
      }),
    );
  expect(links).toHaveLength(15);
  const images = [
    ...manifest.icons,
    ...manifest.screenshots,
    ...manifest.shortcuts.flatMap((one) => one.icons),
    ...links,
    { src: "/icons/apple-touch-icon.png", sizes: "180x180" },
  ];
  const real = await page.evaluate(
    (all) =>
      Promise.all(
        all.map(async ({ src }) => {
          const image = new Image();
          image.src = src;
          await image.decode();
          return { src, sizes: `${image.naturalWidth}x${image.naturalHeight}` };
        }),
      ),
    images,
  );
  expect(real).toEqual(images.map(({ src, sizes }) => ({ src, sizes })));
});

test("the device keeps the app's files only: no api answer, no address opened", async ({
  page,
  app,
}) => {
  await openInstalled(page, app);
  await page.goto(`${app.url}/invite/planted-token-4711`);
  await page.goto(`${app.url}/jobs?q=planted-words-4711`);
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
  const caches = await kept(page);
  expect(Object.keys(caches)).toHaveLength(1);
  const paths = Object.values(caches).flat();
  expect(paths).toContain("/");
  expect(
    paths.filter((one) => one !== "/" && !one.startsWith("/assets/")),
  ).toEqual([]);
  // Beside them, the name of the version and nothing else.
  expect(await recorded(page)).toEqual({
    paths: ["/versions"],
    versions: { current: Object.keys(caches)[0] },
  });
});

test("without a network the app opens, says so, and goes on by itself once back", async ({
  page,
  context,
  app,
}) => {
  await openInstalled(page, app);
  await context.setOffline(true);
  await expect(page.getByText("You are offline")).toBeVisible();
  // A page never opened before, on a fresh load: its code is on the device.
  await page.goto(`${app.url}/applications`);
  await expect(
    page.getByRole("heading", { level: 1, name: "You are offline" }),
  ).toBeVisible();
  await context.setOffline(false);
  await expect(
    page.getByRole("heading", { level: 1, name: "Applications" }),
  ).toBeVisible();
  await expect(
    page.getByText("You are back online.", { exact: true }),
  ).toBeVisible();
});

test("the kept page opens when the server is stopped, failing or silent", async ({
  page,
  app,
}) => {
  await openInstalled(page, app);
  await app.stop();
  await page.goto(`${app.url}/overview`);
  await expect(
    page.getByRole("heading", { name: "jobapp cannot reach its server" }),
  ).toBeVisible();
  await app.start();
  app.failing = 502;
  await page.goto(`${app.url}/overview`);
  await expect(heading(page)).toBeVisible();
  app.failing = null;
  app.silent = true;
  await page.goto(`${app.url}/overview`);
  await expect(heading(page)).toBeVisible();
});

test("a page left open across a deploy keeps working and offers to reload", async ({
  page,
  app,
}) => {
  await openInstalled(page, app);
  const before = Object.keys(await kept(page));
  app.deploy("next");
  app.served.length = 0;
  await page.evaluate(async () => {
    await (await navigator.serviceWorker.getRegistration())?.update();
  });
  await expect(
    page.getByText("A new version of jobapp is ready"),
  ).toBeVisible();
  // The files both versions share were copied, not downloaded again.
  expect(app.served.filter((one) => one.endsWith(".css"))).toEqual([]);
  // The files of the open version are still there, beside those of the new one.
  const after = Object.keys(await kept(page));
  expect(after).toHaveLength(2);
  expect(after).toEqual(expect.arrayContaining(before));

  await expect(entry(page)).not.toHaveAttribute("src", /-next\.js$/);
  // A page never opened before: the server no longer has its code, the device does.
  app.served.length = 0;
  await page.getByRole("link", { name: "Applications", exact: true }).click();
  await expect(applications(page)).toBeVisible();
  await expect(entry(page)).not.toHaveAttribute("src", /-next\.js$/);
  expect(app.served.filter((one) => one.endsWith(".js"))).toEqual([]);

  await page.getByRole("button", { name: "Reload" }).click();
  await expect(entry(page)).toHaveAttribute("src", /-next\.js$/);
  await expect(applications(page)).toBeVisible();
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await expect(heading(page)).toBeVisible();
  await expect(page.getByText("A new version of jobapp is ready")).toBeHidden();

  // The version after it drops the first one.
  app.deploy("later");
  await page.evaluate(async () => {
    await (await navigator.serviceWorker.getRegistration())?.update();
  });
  await expect(
    page.getByText("A new version of jobapp is ready"),
  ).toBeVisible();
  const last = Object.keys(await kept(page));
  expect(last).toHaveLength(2);
  expect(last).not.toEqual(expect.arrayContaining(before));
});

test("a page load after a deploy opens the new version at once, with nothing to reload", async ({
  page,
  app,
}) => {
  await openInstalled(page, app);
  app.deploy("next");
  await page.goto(`${app.url}/overview`);
  await expect(entry(page)).toHaveAttribute("src", /-next\.js$/);
  await expect(heading(page)).toBeVisible();
  await expect.poll(async () => Object.keys(await kept(page)).length).toBe(2);
  await expect(page.getByText("A new version of jobapp is ready")).toBeHidden();
});

test("after a rollback the files of the version that was active stay, not of the last one installed", async ({
  page,
  app,
}) => {
  await openInstalled(page, app);
  const [first] = Object.keys(await kept(page));
  await deployed(page, app, "next");
  const second = Object.keys(await kept(page)).find((one) => one !== first);
  await deployed(page, app, "");
  expect((await recorded(page)).versions).toEqual({
    current: first,
    previous: second,
  });
  await deployed(page, app, "later");
  // The page open since the first version finds its code.
  const names = Object.keys(await kept(page));
  expect(names).toHaveLength(2);
  expect(names).toContain(first);
  expect(names).not.toContain(second);
  await page.getByRole("link", { name: "Applications", exact: true }).click();
  await expect(applications(page)).toBeVisible();
  await expect(entry(page)).not.toHaveAttribute("src", /-later\.js$/);
});

test("the same version activated again keeps the files of the one before it", async ({
  page,
  app,
}) => {
  await openInstalled(page, app);
  await deployed(page, app, "next");
  const before = await kept(page);
  const { versions } = await recorded(page);
  expect(Object.keys(before)).toHaveLength(2);
  // Without its worker, the next page load installs and activates the same version once more.
  await page.evaluate(async () => {
    await (await navigator.serviceWorker.getRegistration())?.unregister();
  });
  await openInstalled(page, app);
  expect((await recorded(page)).versions).toEqual(versions);
  expect(Object.keys(await kept(page)).sort()).toEqual(
    Object.keys(before).sort(),
  );
});

test("an action asked offline fails at once and is not sent once back", async ({
  page,
  context,
  app,
}) => {
  await openInstalled(page, app);
  await page.goto(`${app.url}/settings/account`);
  await page.getByRole("button", { name: "Signing in" }).click();
  const form = page.getByRole("form", { name: "Profile name" });
  await form.getByRole("textbox", { name: "Name" }).fill("Robin Offline");
  await context.setOffline(true);
  await expect(page.getByText("You are offline")).toBeVisible();
  const save = form.getByRole("button", { name: "Save name" });
  await save.click();
  await expect(form.getByRole("alert")).toBeVisible();
  await expect(save).toBeEnabled();
  await context.setOffline(false);
  await expect(
    page.getByText("You are back online.", { exact: true }),
  ).toBeVisible();
  // Asked again by the person, it is sent: the first one never was.
  await save.click();
  await expect(page.getByText("Name saved.", { exact: true })).toBeVisible();
  expect(app.asked.filter((one) => !one.startsWith("GET "))).toEqual([
    "PATCH /api/auth/me",
  ]);
});

test.describe("notifications", () => {
  /** Sends the worker a message as the browser's push service would: none is ever asked. */
  async function push(page: Page, app: PwaServer, data: string): Promise<void> {
    const devtools = await page.context().newCDPSession(page);
    const registration = new Promise<string>((resolve) => {
      devtools.on(
        "ServiceWorker.workerRegistrationUpdated",
        ({ registrations }) => {
          const [one] = registrations;
          if (one) resolve(one.registrationId);
        },
      );
    });
    await devtools.send("ServiceWorker.enable");
    await devtools.send("ServiceWorker.deliverPushMessage", {
      origin: app.url,
      registrationId: await registration,
      data,
    });
    await devtools.detach();
  }

  /** The app's service worker, which writes down what it shows: a test's browser window is always
   * a private one, where nothing may be shown. */
  async function recording(context: BrowserContext): Promise<Worker> {
    const [worker] = context.serviceWorkers();
    if (!worker) throw new Error("no service worker");
    await worker.evaluate(() => {
      const scope = self as unknown as {
        shown: unknown[];
        registration: ServiceWorkerRegistration;
      };
      scope.shown = [];
      scope.registration.showNotification = (title, options) => {
        scope.shown.push({ title, ...options });
        return Promise.resolve();
      };
    });
    return worker;
  }

  const shown = (worker: Worker) =>
    worker.evaluate(() => (self as unknown as { shown: unknown[] }).shown);

  test("a message is shown with its page, and one that cannot be read is shown too", async ({
    page,
    context,
    app,
  }) => {
    await openInstalled(page, app);
    const worker = await recording(context);
    const { path, ...message } = {
      title: "Ready for your approval",
      body: "Platform engineer at Example Robotics: check the form, then approve it.",
      tag: "wait:1:ready",
      path: "/applications",
    };
    const images = { icon: "/icons/icon-192.png", badge: "/icons/badge.png" };
    // Silent while the app is on the screen; a second message of a tag is heard otherwise.
    const sound = { renotify: true, silent: true };
    await push(page, app, JSON.stringify({ ...message, path }));
    await expect
      .poll(() => shown(worker))
      .toEqual([{ ...message, ...images, ...sound, data: path }]);
    await push(page, app, "not a message");
    await expect
      .poll(async () => (await shown(worker)).slice(1))
      .toEqual([
        {
          title: "jobapp",
          body: "Open the app to see what is new.",
          tag: "jobapp",
          ...images,
          ...sound,
          data: "/",
        },
      ]);
    for (const image of Object.values(images))
      expect((await page.request.get(app.url + image)).status()).toBe(200);
    // Nothing of it stays on the device.
    expect(Object.values(await kept(page)).flat()).not.toContain(path);
  });

  test("a click opens the page in the window already open, without a reload, or in a new one", async ({
    page,
    context,
    app,
  }) => {
    await openInstalled(page, app);
    const worker = await recording(context);
    await page.evaluate(() => {
      (window as unknown as { kept: boolean }).kept = true;
    });
    // A test cannot click a notification of the system: this is what the click runs.
    const click = (data: string) =>
      worker.evaluate(async (path) => {
        const scope = self as unknown as {
          pathOf: (data: unknown) => string;
          open: (path: string) => Promise<void>;
          clients: { openWindow: (path: string) => Promise<null> };
        };
        const opened: string[] = [];
        scope.clients.openWindow = (one) => {
          opened.push(one);
          return Promise.resolve(null);
        };
        // A window takes the focus after a real click only.
        await scope.open(scope.pathOf(path)).catch(() => undefined);
        return opened;
      }, data);
    expect(await click("/applications")).toEqual([]);
    await expect(applications(page)).toBeVisible();
    expect(
      await page.evaluate(() => (window as unknown as { kept?: boolean }).kept),
    ).toBe(true);
    // Another site is never opened, whatever the message says.
    expect(await click("https://example.org/elsewhere")).toEqual([]);
    await expect(heading(page)).toBeVisible();
    await page.goto("about:blank");
    expect(await click("/jobs?sweep=1")).toEqual(["/jobs?sweep=1"]);
  });
});

test.describe("without a service worker", () => {
  test.use({ serviceWorkers: "block" });

  test("a page whose code is gone after a deploy opens in the new version", async ({
    page,
    app,
  }) => {
    await page.goto(`${app.url}/overview`);
    await expect(heading(page)).toBeVisible();
    app.deploy("next");
    await page.getByRole("link", { name: "Applications", exact: true }).click();
    await expect(applications(page)).toBeVisible();
    await expect(entry(page)).toHaveAttribute("src", /-next\.js$/);
    // A second deploy within the minute: said, and the person reloads.
    app.deploy("later");
    await page.getByRole("link", { name: "Discover", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "This page could not be opened" }),
    ).toBeVisible();
    await expect(entry(page)).toHaveAttribute("src", /-next\.js$/);
    await page.getByRole("button", { name: "Reload" }).click();
    await expect(entry(page)).toHaveAttribute("src", /-later\.js$/);
    await expect(page.getByRole("main")).toBeVisible();
  });
});
