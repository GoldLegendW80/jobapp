"""A41 on real Chromium in the browser container: Review first's lease (`apply_review`) on the
invented three step form of tests/ats_forms/a41/ with no step indicator. Each Next is refused to
the agent (A39), the gate's click with the capability shows the next step, and the page the lease
then reads proves a new step (`hand_back.new_step`); the last Submit application sends once and
its confirmation is no step. A form that sends on its Next and shows itself again is no step.

Needs an existing BROWSER_TEST_IMAGE (test_a19_native.py's stack); never builds or pulls one.
"""

from typing import Any

import pytest

from app.apply import hand_back
from tests.browser.test_a19_native import a19, act, review, sent  # noqa: F401
from tests.browser.test_b5_container import Lease, ref

pytestmark = pytest.mark.docker
BASE = "http://careers.a19-robotics.test:8080/forms/a41/"


def named(lease: Lease, name: str) -> dict[str, Any]:
    """The agent's snapshot as `apply_ready` keeps it, the control refused to the agent first."""
    shot = lease.tool("browser_snapshot")
    assert shot["ok"], shot
    refused = lease.tool("browser_click", ref=ref(shot["snapshot"], "button", name))
    assert refused["error"] == "submit_permit", refused
    return {"page": shot["snapshot"], "url": shot["url"], "cut": shot["cut"]}


def gate_click(lease: Lease, before: dict[str, Any], name: str, text: str) -> dict[str, Any]:
    control = ref(before["page"], "button", name)
    clicked = lease.tool("browser_click", lease.capability, ref=control, element=name)
    assert clicked["ok"], clicked
    assert lease.tool("browser_wait_for", text=text)["ok"]
    return lease.tool("browser_snapshot")


def test_the_wizard_walks_to_its_send_through_the_hand_back(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "wizard.html")
    assert opened["ok"], opened
    page = opened["page"]
    for label, text in (("Full name", "Adaline Example"), ("Email", "e2e-a41@example.org")):
        typed = act(review, "browser_type", ref=ref(page, "textbox", label), text=text)
        assert typed["ok"], (label, typed)
        page = typed["page"]
    before = named(review, "Next")
    after = gate_click(review, before, "Next", "Step 2 of 3")
    assert hand_back.new_step(before, after) == ""
    for label, text in (("notice period", "One month"), ("Why Example", "Your robots.")):
        typed = act(review, "browser_type", ref=ref(after["snapshot"], "textbox", label), text=text)
        assert typed["ok"], (label, typed)
    before = named(review, "Next")
    after = gate_click(review, before, "Next", "Step 3 of 3")
    assert hand_back.new_step(before, after) == ""
    assert sent(a19, "a41-wizard") == []
    picked = act(
        review, "browser_select_option",
        ref=ref(after["snapshot"], "combobox", "Country"), values=["France"],
    )  # fmt: skip
    assert picked["ok"], picked
    before = named(review, "Submit application")
    after = gate_click(review, before, "Submit application", "Thank you for applying")
    assert hand_back.new_step(before, after) == "no_fields"
    [one] = sent(a19, "a41-wizard")
    assert one["fields"]["email"] == "e2e-a41@example.org", one["fields"]


def test_a_form_shown_again_after_its_send_is_no_step(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "again.html")
    assert opened["ok"], opened
    page = opened["page"]
    for label, text in (("Full name", "Adaline Example"), ("Email", "e2e-a41@example.org")):
        typed = act(review, "browser_type", ref=ref(page, "textbox", label), text=text)
        assert typed["ok"], (label, typed)
        page = typed["page"]
    before = named(review, "Next")
    after = gate_click(review, before, "Next", "Step 1 of 2")
    assert len(sent(a19, "a41-again")) == 1
    assert hand_back.new_step(before, after) == "same_fields"
