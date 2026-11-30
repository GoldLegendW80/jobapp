import { expect, type APIRequestContext } from "@playwright/test";

import { CSRF } from "./documents-helpers";

/**
 * The person's own browser session (purpose `look`, browserd's `takeover`, tier 0), taken while
 * an application's fill holds the browser. It takes the whole browser when the fill ends, before
 * the submit lease the apply tick asks for after the decision, so a Cancel lands while the item is
 * still `held`. Repeated until 201: each call renews its place in the queue (TICKET_TTL_S 60 s).
 */
export async function takeOwnBrowser(request: APIRequestContext) {
  await expect
    .poll(
      async () =>
        (
          await request.post("/api/browser/sessions", {
            headers: CSRF,
            data: { purpose: "look" },
          })
        ).status(),
      { timeout: 420_000, intervals: [3_000] },
    )
    .toBe(201);
}

export async function giveBackBrowser(request: APIRequestContext) {
  const ended = await request.delete("/api/browser/sessions/current", {
    headers: CSRF,
  });
  expect([204, 404]).toContain(ended.status());
}
