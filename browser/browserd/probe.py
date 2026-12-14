"""The development and test path into the current lease's Chromium, run inside the container
only: `docker compose exec -T browser python -m browserd.probe <action> [args]`. It reads the
CDP port from browserd's root only state file; nothing of it is reachable from the network and
no agent ever runs it (SPEC-browser: CDP never leaves the container). It prints one JSON line.

  snapshot <url>           the AI snapshot through browserd.pages.snapshot_for_ai
  navigate <url> <secs>    browserd.pages.navigate with that timeout
  sandbox                  the text of chrome://sandbox
  env <url>                navigator.languages, the user agent, the client hints, WebGL, zone
  front <url>              a second tab opened by the page, then the first acted on: its
                           visibility and focus after pages.front
  webrtc <url> <servers>   on that page, an RTCPeerConnection with the ICE servers given as
                           JSON, an offer, the gathering to its end: the candidates gathered
  policy                   per policy of ours, the rows of chrome://policy that show it
                           applied (status OK); how often the WebRTC value shows
"""

import asyncio
import json
import sys

from browserd import config as c
from browserd import pages


def cdp_port() -> int:
    with open(f"{c.STATE_DIR}/current.json") as handle:
        return json.load(handle)["port"]


async def body_text(page) -> str:
    try:
        return (await page.inner_text("body", timeout=5000))[:2000]
    except Exception:
        return ""


async def persisted_pages(browser, context) -> list:
    """The tabs of the person's persisted context, Chromium's default one: a connection of its
    own files a tab of a context it did not make (a joined slot's) under its default context."""
    cdp = await browser.new_browser_cdp_session()
    try:
        default = (await cdp.send("Target.getBrowserContexts")).get("defaultBrowserContextId")
    finally:
        await cdp.detach()
    if default is None:
        return list(context.pages)
    kept = []
    for page in context.pages:
        try:  # a tab closed meanwhile is not the persisted context's any more
            session = await context.new_cdp_session(page)
            try:
                found = (await session.send("Target.getTargetInfo"))["targetInfo"]
            finally:
                await session.detach()
        except Exception:  # noqa: S112 - a dev path: the tab is left out
            continue
        if found.get("browserContextId") == default:
            kept.append(page)
    return kept


async def run(action: str, args: list[str]) -> dict:
    from playwright.async_api import async_playwright

    port = cdp_port()
    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        context = browser.contexts[0]
        persisted = await persisted_pages(browser, context)
        page = persisted[0] if persisted else await context.new_page()
        if action == "snapshot":
            await pages.navigate(page, args[0])
            return {"snapshot": await pages.snapshot_for_ai(page)}
        if action == "navigate":
            result = await pages.navigate(page, args[0], float(args[1]))
            return {**result, "text": await body_text(page)}
        if action == "sandbox":
            await page.goto("chrome://sandbox")
            return {"text": await page.inner_text("body")}
        if action == "env":
            result = await pages.navigate(page, args[0])
            echoed = json.loads(await body_text(page) or "{}")
            return {
                "navigate": result,
                "accept_language": echoed.get("accept-language", ""),
                **await page.evaluate(
                    """async () => {
                      const hints = navigator.userAgentData
                        ? await navigator.userAgentData.getHighEntropyValues(
                            ["architecture", "platform"])
                        : {};
                      const canvas = document.createElement("canvas");
                      return {
                        languages: navigator.languages, userAgent: navigator.userAgent,
                        architecture: hints.architecture, platform: hints.platform,
                        webgl: !!canvas.getContext("webgl"),
                        zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
                        webdriver: navigator.webdriver,
                      };
                    }"""
                ),
            }
        if action == "front":
            first = page
            await pages.navigate(first, args[0])
            # A tab the page opens itself (window.open): the first one goes to the background.
            async with context.expect_page() as opened:
                await first.evaluate("url => window.open(url)", args[0])
            second = await opened.value
            await second.wait_for_load_state()
            await pages.front(first)
            after = await first.evaluate("[document.visibilityState, document.hasFocus()]")
            await second.close()
            return {"visibility": after[0], "focus": after[1]}
        if action == "webrtc":
            await pages.navigate(page, args[0])
            return await page.evaluate(
                """async servers => {
                  const pc = new RTCPeerConnection({iceServers: servers});
                  const candidates = [];
                  const errors = [];
                  pc.onicecandidate = e => e.candidate && candidates.push(e.candidate.candidate);
                  pc.onicecandidateerror = e => errors.push(`${e.errorCode} ${e.url}`);
                  const done = new Promise(resolve => {
                    pc.onicegatheringstatechange = () =>
                      pc.iceGatheringState === "complete" && resolve(true);
                    setTimeout(() => resolve(false), 15000);
                  });
                  pc.createDataChannel("probe");
                  await pc.setLocalDescription(await pc.createOffer());
                  const complete = await done;
                  pc.close();
                  return {complete, candidates, errors};
                }""",
                json.loads(args[1]),
            )
        if action == "policy":
            await page.goto("chrome://policy")
            # The page is built of shadow roots, which inner_text does not enter and locators
            # do. An unset policy keeps a hidden row, which no role query finds: each policy
            # gets the number of shown rows that name it with the status OK.
            await page.get_by_text("WebRtcIPHandling").first.wait_for(timeout=10000)
            names = ["WebRtcIPHandling", "QuicAllowed", "URLBlocklist", "URLAllowlist",
                     "PolicyTestPageEnabled", "ExtensionInstallBlocklist", "PasswordManagerEnabled",
                     "CommandLineFlagSecurityWarningsEnabled"]  # fmt: skip
            ok = page.get_by_role("row").filter(has=page.get_by_role("cell", name="OK", exact=True))
            shown = {n: await ok.filter(has=page.get_by_text(n, exact=True)).count() for n in names}
            value = page.get_by_text("disable_non_proxied_udp", exact=True)
            return {**shown, "disable_non_proxied_udp": await value.count()}
        raise SystemExit(f"unknown action {action}")


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run(sys.argv[1], sys.argv[2:]))))
