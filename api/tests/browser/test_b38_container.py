"""Browser B38 in the real container (the stack of test_browser_container.py): a sign in made in
an agent's lease stays in the profile, and two slots of one person never sign it out.

What runs, on B7's fixture site (tests/browser_pages/b7/site.html: a cookie without an expiry
date, a cookie of 30 days and a local storage entry): a sign in made by an agent's lease that
ends a moment later (Browser.close over CDP, then every process of the uid reaped) is in the
next lease, then after the container is recreated (a deploy, a restart of browserd); a lease
that joined the person's Chromium in the other slot and only kept its copy of the session does
not write it back over the one the first slot renewed meanwhile; a sign in made in the joined
slot goes to the profile at its end, its local storage written without a request (the site is
down then) and the first slot's tab left as it was. Marked `docker`.
"""

import json
import uuid
from typing import Any

import pytest

from tests.browser.test_b5_container import TOOL_CALL
from tests.browser.test_b7_container import SITE, read_site
from tests.browser.test_browser_container import Stack, no_lease_left, stack

__all__ = ["no_lease_left", "stack"]

pytestmark = [pytest.mark.docker]

P1, UID_1 = str(uuid.uuid4()), 20381
P2, UID_2 = str(uuid.uuid4()), 20382
P3, UID_3 = str(uuid.uuid4()), 20383
# From the client: the first lease's snapshots, one after another, until the joined lease's
# end (its DELETE, which writes its local storage back) has answered; at least one after it.
READS_DURING_END = """
import http.client, json, sys, threading
secret, first, first_token, joined, joined_token = sys.argv[1:6]
def call(method, path, token, body=b""):
    conn = http.client.HTTPConnection("browser", 9300, timeout=120)
    conn.request(method, path, body, {"Authorization": "Bearer " + secret,
        "X-Lease-Token": token, "Content-Type": "application/json"})
    answer = conn.getresponse()
    out = answer.read()
    return answer.status, json.loads(out) if out else None
ended = {}
def end():
    ended["status"] = call("DELETE", "/leases/" + joined, joined_token)[0]
thread = threading.Thread(target=end)
thread.start()
reads = []
while True:
    done = not thread.is_alive()
    status, body = call("POST", "/leases/" + first + "/tools/browser_snapshot", first_token, b"{}")
    reads.append({k: v for k, v in body.items() if k != "snapshot"} if status == 200 else body)
    if done:
        break
thread.join()
print(json.dumps({"ended": ended.get("status"), "reads": reads}))
"""


class Agent:
    """An agent's lease on a given profile, driven through browserd's tool API from `client`."""

    def __init__(self, stack: Stack, profile: str, uid: int, purpose: str = "apply_fill") -> None:
        self.stack = stack
        body = {"user_id": f"u{uid}", "profile_id": profile, "uid": uid,
                "purpose": purpose, "hosts": ["pages"], "submit_selectors": []}  # fmt: skip
        answer = stack.call("POST", "/leases", body)
        assert answer["status"] == 201, answer
        self.id, self.token = answer["body"]["lease_id"], answer["body"]["lease_token"]
        self.slot = answer["body"]["slot"]

    def tool(self, name: str, **args: Any) -> dict[str, Any]:
        headers = {"X-Lease-Token": self.token, "Content-Type": "application/json"}
        out = self.stack.execute(
            "client", "python", "-I", "-c", TOOL_CALL, "POST", f"/leases/{self.id}/tools/{name}",
            self.stack.secret, json.dumps(headers), json.dumps(args), "",
        )  # fmt: skip
        answer = json.loads(out)
        assert answer["status"] == 200, answer
        return answer["body"]

    def shows(self, address: str) -> str:
        assert self.tool("browser_navigate", url=address)["ok"]
        result = self.tool("browser_snapshot")
        assert result["ok"], result
        return result["snapshot"]

    def end(self) -> None:
        assert self.stack.call("DELETE", f"/leases/{self.id}")["status"] == 200


def test_a_sign_in_ended_at_once_is_in_the_next_lease_and_after_a_recreate(stack: Stack) -> None:
    agent = Agent(stack, P1, UID_1)
    assert "Signed in as e2e-b38-one" in agent.shows(f"{SITE}?login=e2e-b38-one")
    agent.end()
    kept = "session cookie: yes, lasting cookie: yes, storage: yes"
    text = read_site(stack, P1, UID_1)
    assert "Signed in as e2e-b38-one" in text
    assert kept in text
    stack.run("up", "-d", "--force-recreate", "--wait", "--no-build", "browser")
    assert kept in read_site(stack, P1, UID_1)


def test_a_joined_slot_never_writes_its_old_copy_over_a_renewed_sign_in(stack: Stack) -> None:
    first = Agent(stack, P2, UID_2)
    assert "Signed in as e2e-b38-old" in first.shows(f"{SITE}?login=e2e-b38-old")
    joined = Agent(stack, P2, UID_2)
    assert (first.slot, joined.slot) == (0, 1)
    assert "Signed in as e2e-b38-old" in joined.shows(SITE)  # its copy of the session
    assert "Signed in as e2e-b38-new" in first.shows(f"{SITE}?login=e2e-b38-new")
    joined.end()
    assert "Signed in as e2e-b38-new" in first.shows(SITE)
    first.end()
    assert "Signed in as e2e-b38-new" in read_site(stack, P2, UID_2)


def test_a_sign_in_made_in_the_joined_slot_goes_to_the_profile(stack: Stack) -> None:
    first = Agent(stack, P3, UID_3, "apply_agent")  # A47: it follows a tab its context opens
    assert "Signed out" in first.shows(SITE)
    joined = Agent(stack, P3, UID_3)
    assert "Signed in as e2e-b38-joined" in joined.shows(f"{SITE}?login=e2e-b38-joined")
    # The site is down while the local storage goes back: a write that sent a request fails.
    stack.run("stop", "pages")
    try:
        # The first slot's agent reads its tab over and over while the joined slot ends.
        out = stack.execute(
            "client", "python", "-I", "-c", READS_DURING_END, stack.secret,
            first.id, first.token, joined.id, joined.token,
        )  # fmt: skip
        reads = json.loads(out)
        assert reads["ended"] == 200, reads
        assert reads["reads"], reads
        for read in reads["reads"]:
            assert read.get("ok"), read
            assert "tab_opened" not in read, read
            assert "error" not in read, read
            assert read["url"] == SITE, read
        tabs = first.tool("browser_tabs")
        assert tabs["ok"], tabs
        assert len(tabs["tabs"]) == 1, tabs  # the first slot's own tab, its view undisturbed
        seen = first.tool("browser_snapshot")
        assert "Signed out" in seen["snapshot"], seen
        assert "tab_opened" not in seen, seen
        assert "error" not in seen, seen
    finally:
        stack.run("start", "pages")
    first.end()
    logs = stack.run("logs", "--no-color", "browser", check=False)
    for line in ("not given back", "outside the allow list"):
        assert line not in logs, line
    text = read_site(stack, P3, UID_3)
    assert "Signed in as e2e-b38-joined" in text
    assert "session cookie: yes, lasting cookie: yes, storage: yes" in text


# In the browser container, browserd's own write (Chromium._write_storage, marked by _on_page)
# on a Chromium of the image whose profile holds a site's service worker. The site is served on
# 127.0.0.1 there (a service worker needs a secure origin; http://pages is not one), its worker
# answers every request it handles by fetching it from the network and serving a page that
# writes local storage. `bypass` 0 is the control: the write's CDP session asks for no bypass.
SERVICE_WORKER = r"""
import asyncio, json, secrets, subprocess, sys, tempfile, threading, types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, "/opt/browserd")
from playwright.async_api import async_playwright
from browserd import chromium, config
from browserd.leases import Request

PAGE = (b"<html><body>site<script>navigator.serviceWorker.register('/sw.js')"
        b".then(() => navigator.serviceWorker.ready).then(() => { document.title = 'ready' })"
        b"</script></body></html>")
WORKER = (b"self.addEventListener('install', e => self.skipWaiting());"
          b"self.addEventListener('activate', e => e.waitUntil(clients.claim()));"
          b"self.addEventListener('fetch', e => e.respondWith(fetch(e.request.url + '?by=sw')"
          b".then(() => new Response('<script>localStorage.setItem(\"by_sw\", \"1\")</script>',"
          b" {headers: {'content-type': 'text/html'}}))));")
SEEN = []

class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN.append(self.path)
        worker = self.path.startswith("/sw.js")
        self.send_response(200)
        self.send_header("content-type", "text/javascript" if worker else "text/html")
        self.end_headers()
        self.wfile.write(WORKER if worker else PAGE)
    def log_message(self, *_):
        pass

class Session:
    def __init__(self, real, bypass):
        self.real, self.bypass = real, bypass
    async def send(self, method, params=None):
        if method == "Network.setBypassServiceWorker" and not self.bypass:
            return {}
        return await self.real.send(method, params)

async def main(bypass):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://localhost:{server.server_port}"
    profile = tempfile.mkdtemp()
    proc = subprocess.Popen(["/usr/lib/chromium/chromium", "--headless=new", "--no-sandbox",
        "--remote-debugging-port=9399", f"--user-data-dir={profile}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with async_playwright() as pw:
            for _ in range(100):
                try:
                    browser = await pw.chromium.connect_over_cdp("http://127.0.0.1:9399")
                    break
                except Exception:
                    await asyncio.sleep(0.1)
            request = Request.parse({"user_id": "e2e-b38", "uid": 20384, "purpose": "apply_agent",
                "profile_id": "1b38c0de-0000-4000-8000-00000000b038", "hosts": ["pages"]})
            made = chromium.Chromium(request, "b38-sw", pw, config.Config(secret=b"s"))
            made.browser, made.cdp = browser, await browser.new_browser_cdp_session()
            persisted = made._persisted = browser.contexts[0]
            persisted.on("page", made._on_page)
            slot_tab = persisted.pages[0]
            await slot_tab.goto(origin + "/")
            await slot_tab.wait_for_function("document.title === 'ready'")
            await slot_tab.goto("about:blank")
            opened = persisted.new_cdp_session
            async def session(page):
                return Session(await opened(page), bypass)
            persisted.new_cdp_session = session
            token = secrets.token_hex(8)
            SEEN.clear()
            await made._write_storage(persisted, {origin: [("b38", token)]})
            state = await persisted.storage_state()
            items = {i["name"]: i["value"] for o in state["origins"] if o["origin"] == origin
                     for i in o["localStorage"]}
            print(json.dumps({"seen": SEEN, "written": items.get("b38") == token,
                              "by_sw": "by_sw" in items, "tabs": len(persisted.pages),
                              "slot_tab": slot_tab.url}))
            await browser.close()
    finally:
        proc.kill()
        server.shutdown()

asyncio.run(main(sys.argv[1] == "1"))
"""


def write_with_worker(stack: Stack, bypass: str) -> dict[str, Any]:
    out = stack.execute("browser", "python", "-I", "-c", SERVICE_WORKER, bypass)
    return json.loads(out.strip().splitlines()[-1])


@pytest.mark.xfail(strict=True, reason="open: the service worker still answers (SPEC-browser)")
def test_the_write_bypasses_the_service_worker_of_the_site(stack: Stack) -> None:
    written = write_with_worker(stack, "1")
    assert written == {"seen": [], "written": True, "by_sw": False, "tabs": 1,
                       "slot_tab": "about:blank"}  # fmt: skip
    control = write_with_worker(stack, "0")
    assert control["seen"], control  # the worker answers without the bypass
    assert control["by_sw"], control
