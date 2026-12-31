import { expect, test as base, type Page } from "@playwright/test";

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

/** Every address kept on the device, by cache. */
const kept = (page: Page) =>
  page.evaluate(async () => {
    const all: Record<string, string[]> = {};
    for (const name of await caches.keys()) {
      const requests = await (await caches.open(name)).keys();
      all[name] = requests.map((request) => new URL(request.url).pathname);
    }
    return all;
  });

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

  const entry = page.locator('script[type="module"][src]').first();
  await expect(entry).not.toHaveAttribute("src", /-next\.js$/);
  await page.getByRole("button", { name: "Reload" }).click();
  await expect(entry).toHaveAttribute("src", /-next\.js$/);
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
  await expect(
    page.locator('script[type="module"][src]').first(),
  ).toHaveAttribute("src", /-next\.js$/);
  await expect(heading(page)).toBeVisible();
  await expect.poll(async () => Object.keys(await kept(page)).length).toBe(2);
  await expect(page.getByText("A new version of jobapp is ready")).toBeHidden();
});
