"""A45 on real Chromium in the browser container: the apply agent reaches the form behind Apply
buttons that hold no link, on the invented posting of tests/ats_forms/a45/ (served by the fake
ATS forms server, tests/ats_forms_stub.py, under invented `.test` hosts).

The cause, seen from 2026-12-02 to 2026-12-07 on a public volunteering board: the agent clicked
both Apply buttons, once and twice, and no form, tab or window appeared. browserd starts
Chromium itself and attaches over CDP, so it lacked the `--disable-popup-blocking` that
Playwright's own launch passes: Chromium's pop up blocker dropped, without a trace, a
`window.open` made outside the click (here, by the employer's widget framed from another host).

- "Postuler": the page's `window.open` in the click itself opens the form in a new tab.
- "Postuler sur le site de l'employeur": the widget's `window.open`, outside the click: it opens
  on some runs only in the container, an open point of tasks/apply/todo.md, A45.
- "Candidater": no link and no window, the page asks its server and goes to the form in the same
  tab.

Each time the agent's tools select the form's tab and type into it; nothing is sent.

Needs an existing BROWSER_TEST_IMAGE; never builds or pulls one."""

import json
import os
import uuid
from typing import Any

import pytest

from tests.browser.test_b5_container import Lease, ref
from tests.browser.test_browser_container import ROOT, Stack

pytestmark = pytest.mark.docker
NAMES = ["careers.a45-robotics.test", "jobs.a45-hire.test"]
POSTING = "http://careers.a45-robotics.test:8080/forms/a45/posting.html"
FORM = "http://careers.a45-robotics.test:8080/forms/a45/apply.html?via="
STUB = ["python", "-I", "/fake/ats_forms_stub.py"]
POLLS = 15  # tab lists read, each after a wait of a second, before the form's tab counts missing
WAYS = [
    ("open", "Postuler", True),
    # Open point: in the container's Chromium this window opens on some runs only (none: no CDP
    # target at all), while Playwright's own Chromium on a Mac opens it each time.
    pytest.param("widget", "site de l'employeur", True, marks=pytest.mark.xfail(strict=False)),
    ("handler", "Candidater", False),
]


@pytest.fixture(scope="module")
def a45(tmp_path_factory):
    image = os.environ.get("BROWSER_TEST_IMAGE")
    assert image, "Provide an existing BROWSER_TEST_IMAGE, this test never builds or pulls."
    override = tmp_path_factory.mktemp("a45") / "a45.yml"
    stub = {
        "image": image,
        "pull_policy": "never",
        "user": "1000:1000",
        "command": [*STUB, "--host", "0.0.0.0", "--port", "8080"],  # noqa: S104
        "read_only": True,
        "cap_drop": ["ALL"],
        "volumes": [f"{ROOT}/tests:/fake:ro"],
        "networks": {"egress": {"aliases": ["atsforms", *NAMES]}},
    }
    browser = {
        "pull_policy": "never",
        "volumes": [f"{ROOT}/browser/browserd:/opt/browserd/browserd:ro"],
        "environment": {"BROWSER_PROXY_ALLOW_PRIVATE": ",".join(["pages", "atsforms", *NAMES])},
    }
    services = {
        "browser": browser,
        "client": {"pull_policy": "never"},
        "pages": {"pull_policy": "never"},
        "atsforms": stub,
    }
    override.write_text(json.dumps({"services": services}))
    stack = Stack("a45-native-" + uuid.uuid4().hex[:8], image)
    stack.redactions = [stack.secret]
    stack.compose[8:8] = ["-f", str(override)]
    try:
        stack.run("up", "-d", "--wait", "--wait-timeout", "120", "--no-build", "--pull", "never")
        yield stack
    finally:
        stack.run("down", "-v", "--remove-orphans", "--timeout", "0", check=False)


def submissions(stack: Stack) -> list[Any]:
    code = (
        "import urllib.request; print(urllib.request.urlopen("
        "'http://atsforms:8080/_stub/submissions').read().decode())"
    )
    return [s for s in json.loads(stack.execute("browser", "python", "-I", "-c", code))]


@pytest.fixture
def agent(a45):
    lease = Lease(a45, "apply_agent")
    a45.redactions.append(lease.token)
    assert lease.capability
    a45.redactions.append(lease.capability)
    yield lease
    lease.end()


def tab_urls(lease: Lease) -> list[str]:
    listed = lease.tool("browser_tabs", action="list")
    assert listed["ok"], listed
    return [t["url"] for t in listed["tabs"]]


def form_tab(lease: Lease, url: str) -> int:
    """The index of the tab showing `url`, once the page got there."""
    for _ in range(POLLS):
        urls = tab_urls(lease)
        if url in urls:
            return urls.index(url)
        lease.tool("browser_wait_for", time=1)
    raise AssertionError(f"no tab at {url}: {tab_urls(lease)}")


@pytest.mark.parametrize(("way", "name", "new_tab"), WAYS)
def test_the_agent_reaches_the_form_behind_an_apply_button_without_a_link(
    a45, agent, way: str, name: str, new_tab: bool
) -> None:
    before = len(submissions(a45))
    assert agent.tool("browser_navigate", url=POSTING)["ok"]
    button = ref(agent.snapshot(), "button", name)
    # A submit word to the agent's rule: sent with the capability, as the api sends it once it
    # read the emergency stop off.
    clicked = agent.tool("browser_click", agent.capability, ref=button)
    assert clicked["ok"], clicked
    index = form_tab(agent, FORM + way)
    assert (index > 0) is new_tab
    assert agent.tool("browser_tabs", action="select", index=index)["ok"]
    shown = agent.snapshot()
    typed = agent.tool("browser_type", ref=ref(shown, "textbox", "Prénom"), text="Camille")
    assert typed["ok"], typed
    assert "Envoyer ma candidature" in agent.snapshot()
    assert len(submissions(a45)) == before
