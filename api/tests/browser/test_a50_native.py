"""A50 on real Chromium in the browser container: Review first's lease (`apply_review`, Full auto's
and the score's assistant too) on the invented pages of tests/ats_forms/a50/, served by the fake
ATS forms server. The landing page's "Postuler à cette offre" opens the form without the
capability; the form's "Postuler", once a field is filled, is refused `submit_permit` and the
fake site records nothing until the gate's click; a button that sends in one click stays refused,
as does a form's button whose form holds hidden inputs only; a plain button whose script sends is
let through with `step_submit`, a possible send.
The listing's apply link leads to another role's form; the employer's board holds the right one.

Needs an existing BROWSER_TEST_IMAGE (test_a19_native.py's stack); never builds or pulls one.
"""

from typing import Any

import pytest

from tests.browser.test_a19_native import a19, act, review, sent  # noqa: F401
from tests.browser.test_b5_container import Lease, ref

pytestmark = pytest.mark.docker
BASE = "http://careers.a19-robotics.test:8080/forms/a50/"


def test_the_landing_page_s_button_opens_the_form_and_its_send_is_the_gate_s(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "landing.html")
    assert opened["ok"], opened
    clicked = act(review, "browser_click", ref=ref(opened["page"], "button", "Postuler"))
    assert clicked["ok"], clicked
    assert "step_submit" not in clicked, clicked
    assert "submit_clicked" not in clicked, clicked
    page = clicked["page"]
    assert "Full name" in page, page
    for label, text in (("Full name", "Adaline Example"), ("Email", "e2e-a50@example.org")):
        typed = act(review, "browser_type", ref=ref(page, "textbox", label), text=text)
        assert typed["ok"], (label, typed)
        page = typed["page"]
    send = ref(page, "button", "Postuler")
    refused = review.tool("browser_click", ref=send)
    assert refused["error"] == "submit_permit", refused
    assert sent(a19, "a50-form") == []
    gate = review.tool("browser_click", review.capability, ref=send, element="Postuler")
    assert gate["ok"], gate
    assert review.tool("browser_wait_for", text="Thank you for applying")["ok"]
    [one] = sent(a19, "a50-form")
    assert one["fields"]["email"] == "e2e-a50@example.org", one["fields"]


def test_a_button_that_sends_in_one_click_stays_refused(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "one-click.html")
    assert opened["ok"], opened
    refused = review.tool("browser_click", ref=ref(opened["page"], "button", "Postuler en 1 clic"))
    assert refused["error"] == "submit_permit", refused
    assert sent(a19, "a50-one-click") == []


def test_a_one_click_form_of_hidden_inputs_stays_refused(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "hidden-post.html")
    assert opened["ok"], opened
    refused = review.tool("browser_click", ref=ref(opened["page"], "button", "Postuler"))
    assert refused["error"] == "submit_permit", refused
    assert sent(a19, "a50-hidden-post") == []


def test_a_script_s_send_under_a_plain_apply_button_is_a_possible_send(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "script-post.html")
    assert opened["ok"], opened
    clicked = act(review, "browser_click", ref=ref(opened["page"], "button", "Postuler"))
    assert clicked["ok"], clicked
    assert clicked.get("step_submit") is True, clicked
    assert "submit_clicked" not in clicked, clicked


def test_the_listing_leads_to_another_role_and_the_board_to_the_right_one(
    a19: Any,  # noqa: F811
    review: Lease,  # noqa: F811
) -> None:
    opened = act(review, "browser_navigate", url=BASE + "listing.html")
    assert opened["ok"], opened
    other = act(review, "browser_click", ref=ref(opened["page"], "link", "Apply now"))
    assert other["ok"], other
    assert "Forward Deployed Engineer" in other["page"], other["page"]
    board = act(review, "browser_navigate", url=BASE + "board.html")
    assert board["ok"], board
    right = act(
        review, "browser_click", ref=ref(board["page"], "link", "Applied Robotics Engineer")
    )
    assert right["ok"], right
    assert 'heading "Applied Robotics Engineer"' in right["page"], right["page"]
    assert sent(a19, "a50-other-role") == []
