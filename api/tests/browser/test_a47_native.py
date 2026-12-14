"""A47 on real Chromium in the browser container: a posting's Apply opens the form in a new tab,
and the apply agent's tools follow it, on the invented posting of tests/ats_forms/a47/ (served by
the fake ATS forms server, tests/ats_forms_stub.py, under invented `.test` hosts).

- "Postuler en ligne": a link with target=_blank.
- "Postuler": the page's window.open in the click.
- "Candidater sur le site de l'employeur": a link with target=_blank to another host.

Each time the click's answer, or the read right after it, says the new tab is selected; the
agent types into the form there; nothing is sent until its Send, which the lease's `sent` sees;
the posting's tab is one select away.

Needs an existing BROWSER_TEST_IMAGE; never builds or pulls one."""

import json
import os
import uuid
from typing import Any

import pytest

from tests.browser.test_b5_container import Lease, ref
from tests.browser.test_browser_container import ROOT, Stack

pytestmark = pytest.mark.docker
NAMES = ["careers.a47-robotics.test", "jobs.a47-hire.test"]
POSTING = "http://careers.a47-robotics.test:8080/forms/a47/posting.html"
FORM = "/forms/a47/apply.html?via="
OTHER = "http://jobs.a47-hire.test:8080"
STUB = ["python", "-I", "/fake/ats_forms_stub.py"]
WAYS = [
    ("blank", "link", "Postuler en ligne"),
    ("open", "button", "Postuler"),
    ("other", "link", "Candidater sur le site de l'employeur"),
]


@pytest.fixture(scope="module")
def a47(tmp_path_factory):
    image = os.environ.get("BROWSER_TEST_IMAGE")
    assert image, "Provide an existing BROWSER_TEST_IMAGE, this test never builds or pulls."
    override = tmp_path_factory.mktemp("a47") / "a47.yml"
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
    stack = Stack("a47-native-" + uuid.uuid4().hex[:8], image)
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
def agent(a47):
    lease = Lease(a47, "apply_agent")
    a47.redactions.append(lease.token)
    assert lease.capability
    a47.redactions.append(lease.capability)
    yield lease
    lease.end()


def act(lease: Lease, name: str, **args: Any) -> dict[str, Any]:
    """An act as the api sends it: without the capability, then with it on `submit_permit`."""
    done = lease.tool(name, **args)
    if done.get("error") == "submit_permit":
        done = lease.tool(name, lease.capability, **args)
    assert done["ok"], done
    return done


@pytest.mark.parametrize(("way", "role", "name"), WAYS)
def test_the_agent_follows_the_tab_its_apply_opened(a47, agent, way: str, role: str, name: str):
    before = len(submissions(a47))
    assert agent.tool("browser_navigate", url=POSTING)["ok"]
    clicked = act(agent, "browser_click", ref=ref(agent.snapshot(), role, name))
    shot = agent.tool("browser_snapshot")
    assert shot["ok"], shot
    opened = clicked.get("tab_opened") or shot.get("tab_opened")
    assert opened, (clicked, shot)
    assert FORM + way in opened["url"]
    assert FORM + way in shot["url"]
    assert shot["url"].startswith(OTHER) is (way == "other")

    typed = act(
        agent, "browser_type", ref=ref(shot["snapshot"], "textbox", "Prénom"), text="Camille"
    )
    assert typed.get("sent") is not True
    assert len(submissions(a47)) == before  # a tab switch sends nothing

    listed = agent.tool("browser_tabs", action="list")["tabs"]
    assert [t["current"] for t in listed] == [False, True]
    assert agent.tool("browser_tabs", action="select", index=0)["ok"]
    assert agent.tool("browser_snapshot")["url"] == POSTING
    assert agent.tool("browser_tabs", action="select", index=1)["ok"]

    shot = agent.snapshot()
    act(agent, "browser_type", ref=ref(shot, "textbox", "E-mail"), text="e2e-a47@example.org")
    sent = act(agent, "browser_click", ref=ref(shot, "button", "Envoyer ma candidature"))
    assert sent["sent"] is True
    assert len(submissions(a47)) == before + 1
