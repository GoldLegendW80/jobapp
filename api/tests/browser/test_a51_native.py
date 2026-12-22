"""A51 on real Chromium in the browser container: Review first's lease (`apply_review`, Full auto's
and the score's assistant too) on the invented pages of tests/ats_forms/a51/, served by the fake
ATS forms server. On an application drawn as Ashby draws it (no form element, yes or no buttons
with no type), the agent's "Yes" and "No" go ahead without the capability and the page shows the
answer chosen; "Submit Application" is refused `submit_permit` and the fake site records nothing
until the gate's click, which sends the answers. A "Yes, submit my application", a "Confirm", a
lone "Yes" and a confirmation dialog's "Yes" stay refused, and nothing is sent.

Needs an existing BROWSER_TEST_IMAGE (test_a19_native.py's stack); never builds or pulls one.
"""

from typing import Any

import pytest

from tests.browser.test_a19_native import a19, act, review, sent  # noqa: F401
from tests.browser.test_b5_container import Lease, ref

pytestmark = pytest.mark.docker
BASE = "http://careers.a19-robotics.test:8080/forms/a51/"


def test_a_yes_or_no_answer_passes_and_the_send_is_the_gate_s(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "yes-no.html")
    assert opened["ok"], opened
    page = opened["page"]
    for label, text in (("Full name", "Adaline Example"), ("Email", "e2e-a51@example.org")):
        typed = act(review, "browser_type", ref=ref(page, "textbox", label), text=text)
        assert typed["ok"], (label, typed)
        page = typed["page"]
    # The first "Yes" is the work authorization's, the second "No" the sponsorship's.
    chosen = act(review, "browser_click", ref=ref(page, "button", "Yes"))
    assert chosen["ok"], chosen
    assert "step_submit" not in chosen, chosen
    assert "submit_clicked" not in chosen, chosen
    page = chosen["page"]
    first = next(line for line in page.splitlines() if 'button "Yes"' in line)
    assert "[pressed]" in first, page  # the answer chosen, as the adapters read it
    nos = [line for line in page.splitlines() if 'button "No"' in line]
    second = act(review, "browser_click", ref=ref(nos[1], "button", "No"))
    assert second["ok"], second
    assert "step_submit" not in second, second
    page = second["page"]
    assert sent(a19, "a51-ashby") == []
    send = ref(page, "button", "Submit Application")
    refused = review.tool("browser_click", ref=send)
    assert refused["error"] == "submit_permit", refused
    assert sent(a19, "a51-ashby") == []
    gate = review.tool("browser_click", review.capability, ref=send, element="Submit Application")
    assert gate["ok"], gate
    assert review.tool("browser_wait_for", text="Thank you for applying")["ok"]
    [one] = sent(a19, "a51-ashby")
    assert one["fields"]["email"] == "e2e-a51@example.org", one["fields"]
    assert one["fields"]["work_authorization"] == "Yes", one["fields"]
    assert one["fields"]["sponsorship"] == "No", one["fields"]


@pytest.mark.parametrize("name", ["Yes", "Yes, submit my application", "Confirm"])
def test_a_send_that_says_yes_or_confirm_stays_refused(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
    name: str,
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "send.html")
    assert opened["ok"], opened
    lines = [line for line in opened["page"].splitlines() if f'button "{name}"' in line]
    refused = review.tool("browser_click", ref=ref(lines[0], "button", name))
    assert refused["error"] == "submit_permit", refused
    assert sent(a19, "a51-send") == []


def test_a_confirmation_dialog_s_yes_stays_refused(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "dialog.html")
    assert opened["ok"], opened
    refused = review.tool("browser_click", ref=ref(opened["page"], "button", "Yes"))
    assert refused["error"] == "submit_permit", refused
    assert sent(a19, "a51-dialog") == []
