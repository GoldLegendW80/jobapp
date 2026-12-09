"""A39 on real Chromium in the browser container: Review first's lease (`apply_review`) on the
invented multi step forms of tests/ats_forms/a39/, served by the fake ATS forms server. A middle
step's Continue passes (traced); the last step's Continue that sends, the Continue of a review
summary and the Continue of a step holding a required consent box are refused `submit_permit`,
the fake site records nothing, and the gate's click with the capability sends once. Round 1: the
same for a last step whose current marker has a sibling that is no step, and for a button with
no type and no send word that no written send of its form follows; A20's form with no step
indicator stops at its first Next.

Needs an existing BROWSER_TEST_IMAGE (test_a19_native.py's stack); never builds or pulls one.
"""

from typing import Any

import pytest

from tests.browser.test_a19_native import a19, act, fetched, review, sent  # noqa: F401
from tests.browser.test_b5_container import Lease, ref

pytestmark = pytest.mark.docker
BASE = "http://careers.a19-robotics.test:8080/forms/a39/"


def through_step_one(lease: Lease, form: str) -> str:
    """Opens the form, types step 1 and clicks its middle step, which must pass traced."""
    opened = act(lease, "browser_navigate", url=BASE + form)
    assert opened["ok"], opened
    page = opened["page"]
    for label, text in (("Full name", "Adaline Example"), ("Email", "e2e-a39@example.org")):
        typed = act(lease, "browser_type", ref=ref(page, "textbox", label), text=text)
        assert typed["ok"], (label, typed)
        page = typed["page"]
    name = "Next" if form == "summary.html" else "Continue"
    moved = act(lease, "browser_click", ref=ref(page, "button", name))
    assert moved["ok"], moved  # a real middle step: the step indicator shows a later step
    assert moved.get("step_submit") is True, moved
    print(form + " STEP 2\n" + moved["page"])
    return moved["page"]


@pytest.mark.parametrize(
    ("form", "org"),
    [
        ("continue.html", "a39-continue"),
        ("summary.html", "a39-summary"),
        ("consent.html", "a39-consent"),
        ("screen-reader.html", "a39-screen-reader"),
        ("hidden-step.html", "a39-hidden-step"),
    ],
)
def test_the_last_step_s_continue_is_the_gate_s_click(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
    form: str,
    org: str,
) -> None:
    page = through_step_one(review, form)
    if form != "summary.html":
        notice = ref(page, "textbox", "notice period")
        assert act(review, "browser_type", ref=notice, text="One month")["ok"]
    if form == "consent.html":
        page = review.snapshot()
        assert act(review, "browser_check", ref=ref(page, "checkbox", "I agree"))["ok"]
    page = review.snapshot()
    send = ref(page, "button", "Continue")
    refused = review.tool("browser_click", ref=send)
    assert refused["error"] == "submit_permit", refused
    assert sent(a19, org) == []
    clicked = review.tool("browser_click", review.capability, ref=send, element="Continue")
    assert clicked["ok"], clicked
    assert review.tool("browser_wait_for", text="Thank you for applying")["ok"]
    [one] = sent(a19, org)
    assert one["fields"]["email"] == "e2e-a39@example.org", one["fields"]


@pytest.mark.parametrize(
    ("form", "name", "org"),
    [
        ("help-link.html", "Continue", "a39-help-link"),
        ("no-form.html", "Proceed", "a39-no-form"),
        ("typeless.html", "Proceed", "a39-typeless"),
    ],
)
def test_a_single_page_s_send_is_the_gate_s_click(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
    form: str,
    name: str,
    org: str,
) -> None:
    opened = act(review, "browser_navigate", url=BASE + form)
    assert opened["ok"], opened
    page = opened["page"]
    for label, text in (("Full name", "Adaline Example"), ("Email", "e2e-a39@example.org")):
        typed = act(review, "browser_type", ref=ref(page, "textbox", label), text=text)
        assert typed["ok"], (label, typed)
        page = typed["page"]
    send = ref(page, "button", name)
    refused = review.tool("browser_click", ref=send)
    assert refused["error"] == "submit_permit", refused
    assert sent(a19, org) == []
    clicked = review.tool("browser_click", review.capability, ref=send, element=name)
    assert clicked["ok"], clicked
    assert review.tool("browser_wait_for", text="Thank you for applying")["ok"]
    [one] = sent(a19, org)
    assert one["fields"]["email"] == "e2e-a39@example.org", one["fields"]


def test_a_form_with_no_step_indicator_stops_at_its_first_next(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    """A20's form as many sites write it (a "Step 1 of 2" legend): its buttons with no type pass
    before the written Next of the form, the Next itself is the agent's to name, nothing sent."""
    opened = act(review, "browser_navigate", url=BASE + "no-indicator.html")
    assert opened["ok"], opened
    page = opened["page"]
    for label, text in (("Full name", "Adaline Example"), ("Email", "e2e-a39@example.org")):
        typed = act(review, "browser_type", ref=ref(page, "textbox", label), text=text)
        assert typed["ok"], (label, typed)
        page = typed["page"]
    for name in ("Add another", "Yes"):
        done = act(review, "browser_click", ref=ref(page, "button", name))
        assert done["ok"], (name, done)
        assert done.get("step_submit") is True, done
        page = done["page"]
    refused = review.tool("browser_click", ref=ref(page, "button", "Next"))
    assert refused["error"] == "submit_permit", refused
    assert sent(a19, "a39-no-indicator") == []
