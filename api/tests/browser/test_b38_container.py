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


class Agent:
    """An agent's lease on a given profile, driven through browserd's tool API from `client`."""

    def __init__(self, stack: Stack, profile: str, uid: int) -> None:
        self.stack = stack
        body = {"user_id": f"u{uid}", "profile_id": profile, "uid": uid,
                "purpose": "apply_fill", "hosts": ["pages"], "submit_selectors": []}  # fmt: skip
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
    first = Agent(stack, P3, UID_3)
    assert "Signed out" in first.shows(SITE)
    joined = Agent(stack, P3, UID_3)
    assert "Signed in as e2e-b38-joined" in joined.shows(f"{SITE}?login=e2e-b38-joined")
    # The site is down while the local storage goes back: a write that sent a request fails.
    stack.run("stop", "pages")
    try:
        joined.end()
        tabs = first.tool("browser_tabs")
        assert tabs["ok"], tabs
        assert len(tabs["tabs"]) == 1, tabs  # the first slot's own tab, its view undisturbed
        seen = first.tool("browser_snapshot")
        assert "Signed out" in seen["snapshot"], seen
    finally:
        stack.run("start", "pages")
    first.end()
    logs = stack.run("logs", "--no-color", "browser", check=False)
    for line in ("not given back", "outside the allow list"):
        assert line not in logs, line
    text = read_site(stack, P3, UID_3)
    assert "Signed in as e2e-b38-joined" in text
    assert "session cookie: yes, lasting cookie: yes, storage: yes" in text
