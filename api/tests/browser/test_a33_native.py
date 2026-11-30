"""A33 on real Chromium in the browser container: the apply agent follows an aggregator's Apply,
a click redirect on the aggregator's own `/api/v1/go/<slug>` path, to the employer's form on
another host, on the invented pages of tests/browser_pages/a33/ (the pages server's A33_GO).

The cause, seen on 2026-11-30 on two applications: the aggregator's "Continue without signing in"
opens its redirect in a new tab (`window.open` with noopener), and so does a link's
`target=_blank`. That tab's first request comes before its frame exists, Playwright raised on
`request.frame` inside browserd's navigation guard (`Tab._guard`), the request never went on, and
Playwright threw the kept error at its next call: the click's own `page_error` ("The page did not
let this action finish"), or the next tool's `navigation_failed`. Neither the `/api/` path nor
the redirect to another host was ever refused (the same tab follows it on main's code too).

- Followed: the redirect opened by browser_navigate, by a link in the same tab, by a link to a
  new tab and by "Continue without signing in" lands on the employer's form, the agent types into
  it, and its next navigation goes on.
- Still refused, the same three ways on the apply agent's lease: a redirect to the app's own
  service on the `browsing` network (`client`, never reached: its log stays empty), to a private
  address (the egress proxy's own 403), and to a `file:` address (Chromium's unsafe redirect).
- A lease with a host list: a new tab off its list is stopped at its first request and never
  reaches the off list host; one whose redirect leaves the list is closed, as in the same tab.

Needs an existing BROWSER_TEST_IMAGE; never builds or pulls one."""

import json
import os
import secrets
import uuid

import pytest

from tests.browser.test_b5_container import Lease, reached, ref
from tests.browser.test_browser_container import ROOT, Stack

pytestmark = pytest.mark.docker
POSTING = "http://pages:8080/a33/posting.html"
FORM = "http://elsewhere:8080/a33/form.html?utm_source=jobboard.example"
WAYS = ["navigate", "link", "new_tab", "continue"]
NEW_TABS = ["new_tab", "continue"]
POLLS = 15  # tab lists read, each after a wait of a second, before a new tab counts as missing


@pytest.fixture(scope="module")
def a33(tmp_path_factory):
    image = os.environ.get("BROWSER_TEST_IMAGE")
    assert image, "Provide an existing BROWSER_TEST_IMAGE, this test never builds or pulls."
    override = tmp_path_factory.mktemp("a33") / "a33.yml"
    mounted = {"volumes": [f"{ROOT}/browser/browserd:/opt/browserd/browserd:ro"]}
    override.write_text(json.dumps({"services": {"browser": {"pull_policy": "never", **mounted}}}))
    stack = Stack("a33-native-" + uuid.uuid4().hex[:8], image)
    stack.redactions = [stack.secret]
    stack.compose[8:8] = ["-f", str(override)]
    try:
        stack.run("up", "-d", "--wait", "--wait-timeout", "120", "--no-build", "--pull", "never")
        yield stack
    finally:
        stack.run("down", "-v", "--remove-orphans", "--timeout", "0", check=False)


def go(slug: str) -> str:
    return f"http://pages:8080/api/v1/go/{slug}?src=web"


def apply_by(lease: Lease, way: str, slug: str, query: str = "") -> dict:
    """The aggregator's Apply, one way: the act's answer."""
    if way == "navigate":
        return lease.tool("browser_navigate", url=go(slug))
    assert lease.tool("browser_navigate", url=f"{POSTING}?slug={slug}{query}")["ok"]
    shot = lease.snapshot()
    if way == "link":
        return lease.tool("browser_click", ref=ref(shot, "link", "Open the employer's page"))
    if way == "new_tab":
        return lease.tool("browser_click", ref=ref(shot, "link", "in a new tab"))
    # The aggregator's Apply is a button, a submit to the agent's rule: sent with the capability,
    # as the api sends it once it read the emergency stop off.
    gate = lease.tool("browser_click", lease.capability, ref=ref(shot, "button", "Apply"))
    assert gate["ok"], gate
    return lease.tool("browser_click", ref=ref(lease.snapshot(), "button", "Continue without"))


def tab_urls(lease: Lease) -> list[str]:
    listed = lease.tool("browser_tabs", action="list")
    assert listed["ok"], listed
    return [t["url"] for t in listed["tabs"]]


def new_tab(lease: Lease, url: str) -> int:
    """The index of the tab at `url`, once the page's new tab got there."""
    for _ in range(POLLS):
        urls = tab_urls(lease)
        if url in urls[1:]:
            return urls.index(url, 1)
        lease.tool("browser_wait_for", time=1)
    raise AssertionError(f"no tab at {url}: {tab_urls(lease)}")


def every_view(lease: Lease) -> list[str]:
    """The snapshot of every tab the lease lists, each selected in turn, but a blank one."""
    views = []
    for index, url in enumerate(tab_urls(lease)):
        if url != "about:blank":
            assert lease.tool("browser_tabs", action="select", index=index)["ok"]
            views.append(lease.snapshot())
    return views


@pytest.mark.parametrize("way", WAYS)
def test_the_agent_follows_the_redirect_to_the_employers_form(a33, way: str) -> None:
    lease = Lease(a33, "apply_agent")
    a33.redactions += [lease.token, lease.capability]
    try:
        answer = apply_by(lease, way, "a33-robot-arm-engineer")
        assert answer["ok"], answer
        if way in NEW_TABS:
            selected = lease.tool("browser_tabs", action="select", index=new_tab(lease, FORM))
            assert selected["ok"], selected
        shot = lease.tool("browser_snapshot")
        assert shot["ok"], shot
        assert shot["url"] == FORM, shot
        name = f"e2e-a33-{secrets.token_hex(3)}"
        box = ref(shot["snapshot"], "textbox", "Full name")
        assert lease.tool("browser_type", ref=box, text=name)["ok"]
        assert name in lease.snapshot()
        # Nothing kept from the new tab is thrown at a later call.
        assert lease.tool("browser_navigate", url=POSTING)["ok"]
    finally:
        lease.end()


@pytest.mark.parametrize("way", ["navigate", *NEW_TABS])
@pytest.mark.parametrize("slug", ["a33-app", "a33-private", "a33-file"])
def test_what_the_guard_refuses_stays_refused(a33, slug: str, way: str) -> None:
    lease = Lease(a33, "apply_agent")
    a33.redactions += [lease.token, lease.capability]
    try:
        answer = apply_by(lease, way, slug)
        if slug == "a33-file" and way == "navigate":  # never a web page's redirect to a file
            assert "ERR_UNSAFE_REDIRECT" in answer.get("detail", ""), answer
        elif way == "navigate":  # the egress proxy's own refusal of a non public address
            assert answer["ok"], answer
            assert answer["status"] == 403, answer
        else:
            assert answer["ok"], answer
        lease.tool("browser_wait_for", time=2)
        views = every_view(lease)
        assert not any(url.startswith("file:") for url in tab_urls(lease))
        assert not any("Directory listing" in v or "root:" in v for v in views), views
        if slug == "a33-private" and way in NEW_TABS:
            private = new_tab(lease, "http://10.0.0.1:8080/")
            assert lease.tool("browser_tabs", action="select", index=private)["ok"]
            assert "Forbidden" in lease.snapshot()
        assert lease.tool("browser_navigate", url=POSTING)["ok"]
    finally:
        lease.end()
    # The app's own service, which answers every request on `browsing`, logs none.
    assert "HTTP/1." not in a33.run("logs", "client"), slug


@pytest.mark.parametrize("hop", [False, True])
def test_a_new_tab_off_a_leases_list_is_stopped(a33, hop: bool) -> None:
    """A lease with a host list (Review first's): a new tab straight off it never reaches the off
    list host; one whose redirect leaves the list is closed, and nothing of it is answered, as in
    the same tab (Tab._hop: a redirect is seen after it is sent)."""
    lease = Lease(a33, "apply_fill", ["#never-on-this-page"])
    a33.redactions += [lease.token]
    try:
        before = reached(lease)
        query = "" if hop else "&away=1"
        answer = apply_by(lease, "new_tab", "a33-off-list", query)
        assert answer["ok"] or answer["error"] == "host_not_allowed", answer
        for _ in range(3):
            lease.tool("browser_wait_for", time=1)
        assert tab_urls(lease) == [f"{POSTING}?slug=a33-off-list{query}"]
        assert "Elsewhere" not in lease.snapshot()
        if not hop:
            assert reached(lease).get("a33-tab", 0) == before.get("a33-tab", 0)
        assert lease.tool("browser_navigate", url=POSTING)["ok"]
    finally:
        lease.end()
