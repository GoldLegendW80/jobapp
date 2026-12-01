"""A35 on real Chromium in the browser container: whether an act of the apply agent with the
capability sent anything (`sent`, browserd's tools/sends.py), on the invented pages of
tests/browser_pages/a33/ and a35/.

- Nothing sent: A33's posting, whose Apply opens a sign in offer and its "Continue without
  signing in" the employer's page in a new tab; Apply buttons that open the employer's page in a
  new tab or in the same tab with GET. Every later answer still says nothing was sent.
- Sent: the employer's form posted by its button (A33's form.html), a form submitted with GET by
  its button, by a script's `form.submit()` or into a new tab, a script's POST, and a beacon sent
  a moment after the click, which the next answer says.

Needs an existing BROWSER_TEST_IMAGE; never builds or pulls one."""

import json
import os
import uuid

import pytest

from tests.browser.test_a33_native import FORM, POSTING, new_tab
from tests.browser.test_b5_container import Lease, ref
from tests.browser.test_browser_container import ROOT, Stack

pytestmark = pytest.mark.docker
PAGE = "http://pages:8080/a35/apply.html"
OPENS = ["Apply on the employer's site", "Apply here"]
SENDS = ["Apply with a form", "Apply by script", "Apply in a new tab", "Apply by post"]


@pytest.fixture(scope="module")
def a35(tmp_path_factory):
    image = os.environ.get("BROWSER_TEST_IMAGE")
    assert image, "Provide an existing BROWSER_TEST_IMAGE, this test never builds or pulls."
    override = tmp_path_factory.mktemp("a35") / "a35.yml"
    mounted = {"volumes": [f"{ROOT}/browser/browserd:/opt/browserd/browserd:ro"]}
    override.write_text(json.dumps({"services": {"browser": {"pull_policy": "never", **mounted}}}))
    stack = Stack("a35-native-" + uuid.uuid4().hex[:8], image)
    stack.redactions = [stack.secret]
    stack.compose[8:8] = ["-f", str(override)]
    try:
        stack.run("up", "-d", "--wait", "--wait-timeout", "120", "--no-build", "--pull", "never")
        yield stack
    finally:
        stack.run("down", "-v", "--remove-orphans", "--timeout", "0", check=False)


def agent(stack: Stack) -> Lease:
    lease = Lease(stack, "apply_agent")
    stack.redactions += [lease.token, lease.capability]
    return lease


def press(lease: Lease, url: str, name: str) -> dict:
    """The button `name` on `url`, refused without the capability, then sent with it as the api
    sends it once it read the emergency stop off."""
    assert lease.tool("browser_navigate", url=url)["ok"]
    button = ref(lease.snapshot(), "button", name)
    refused = lease.tool("browser_click", ref=button)
    assert refused["error"] == "submit_permit", refused
    assert "sent" not in refused, refused
    clicked = lease.tool("browser_click", lease.capability, ref=button)
    assert clicked["ok"], clicked
    assert clicked["submit_clicked"] is True, clicked
    return clicked


def test_the_aggregators_apply_that_opens_the_employers_page_sent_nothing(a35) -> None:
    lease = agent(a35)
    try:
        assert press(lease, POSTING, "Apply")["sent"] is False
        opened = lease.tool(
            "browser_click", ref=ref(lease.snapshot(), "button", "Continue without")
        )
        assert opened == {**opened, "ok": True, "sent": False}, opened
        assert lease.tool("browser_tabs", action="select", index=new_tab(lease, FORM))["ok"]
        assert lease.tool("browser_tabs", action="list")["sent"] is False
    finally:
        lease.end()


@pytest.mark.parametrize("name", OPENS)
def test_an_apply_that_opens_a_page_with_get_sent_nothing(a35, name: str) -> None:
    lease = agent(a35)
    try:
        assert press(lease, PAGE, name)["sent"] is False
        if name == OPENS[0]:
            new_tab(lease, FORM)
        lease.tool("browser_wait_for", time=2)
        assert lease.tool("browser_tabs", action="list")["sent"] is False
    finally:
        lease.end()


def test_the_employers_form_posted_by_its_button_sent_it(a35) -> None:
    lease = agent(a35)
    try:
        assert press(lease, FORM, "Send my application")["sent"] is True
    finally:
        lease.end()


@pytest.mark.parametrize("name", SENDS)
def test_a_form_or_a_post_sent_something(a35, name: str) -> None:
    lease = agent(a35)
    try:
        clicked = press(lease, PAGE, name)
        listed = lease.tool("browser_tabs", action="list")
        assert clicked["sent"] is True, clicked
        assert listed["sent"] is True, listed
    finally:
        lease.end()


def test_a_beacon_after_the_act_is_said_by_the_next_answer(a35) -> None:
    lease = agent(a35)
    try:
        assert press(lease, PAGE, "Apply in a moment")["sent"] is False
        lease.tool("browser_wait_for", time=3)
        assert lease.tool("browser_tabs", action="list")["sent"] is True
    finally:
        lease.end()
