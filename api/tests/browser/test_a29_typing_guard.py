"""A29: the typing guard of the apply agent's lease (`detect.agent_verdict`) refuses a typing into
any credential input the snapshot reads (detect.CREDENTIAL_FN: a password or one time code box,
a passkey box, a sign in form's user name box or other text entry), and FACTS_JS reads a form's
own properties, never the control a form's named access gives for them. The table on real
Chromium, with the invented pages of tests/browser_pages/a29/, is test_a29_native.py."""

import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.skipif(
    not (ROOT / "browser/browserd").is_dir(), reason="the repository root is not mounted here"
)
sys.path.insert(0, str(ROOT / "browser"))

from browserd import detect, pages  # noqa: E402
from browserd.tools import actions  # noqa: E402

from tests.browser.test_a19_agent_lease import tab  # noqa: E402

PLAIN = {"names": ["Email"], "tag": "input", "type": "email", "secret": False, "credential": False}
UNREAD = {k: v for k, v in PLAIN.items() if k != "credential"}


@pytest.mark.parametrize(
    ("facts", "code"),
    [
        (PLAIN, None),
        ({**PLAIN, "credential": True}, "credential"),  # a sign in form's user name box
        ({**PLAIN, "credential": None}, "credential"),
        ({**PLAIN, "credential": "false"}, "credential"),
        (UNREAD, "credential"),
        ({**PLAIN, "secret": True}, "credential"),  # a password or one time code box
        ({**PLAIN, "secret": True, "credential": False}, "credential"),
        (None, "credential"),  # facts a page script broke
        ({**PLAIN, "point": {**PLAIN, "inside": True}}, None),
        ({**PLAIN, "point": {**PLAIN, "credential": True, "inside": True}}, "credential"),
        ({**PLAIN, "point": {**PLAIN, "credential": None, "inside": True}}, "credential"),
        ({**PLAIN, "point": {**UNREAD, "inside": False}}, "credential"),
        ({**PLAIN, "point": {**PLAIN, "credential": True, "inside": False}}, "credential"),
        ({**PLAIN, "point": {**PLAIN, "inside": False}}, None),
    ],
)
def test_a_typing_goes_ahead_only_when_neither_read_says_credential(
    facts: Any, code: str | None
) -> None:
    assert detect.agent_verdict(facts, action="type") == code


@pytest.mark.parametrize("action", ["click", "check", "key"])
def test_the_credential_read_refuses_a_typing_only(action: str) -> None:
    box = {**PLAIN, "credential": True, "in_form": False}
    assert detect.agent_verdict(box, action=action) is None


@pytest.mark.parametrize("purpose", ["apply_agent", "apply_review"])
def test_a_sign_in_forms_box_is_refused_with_the_capability_too(purpose: str) -> None:
    for gate in (False, True):
        refused = tab(purpose, gate=gate).judge({**PLAIN, "credential": True}, "type", "x")
        assert refused is not None
        assert refused["error"] == "credential"
    assert tab("apply_agent", gate=False).judge(PLAIN, "type", "browser_type") is None


@pytest.mark.parametrize(
    "read",
    [
        # A form's control named or with the id `action` (`method`, `target`, `elements`) is
        # what the form's property of that name gives (a form's named access).
        "form.action",
        "form.method",
        "form.target",
        "form.elements",
        # A form in the walk of the page: a control named `attributes` or `tagName` likewise.
        "Array.from(n.attributes)",
        "n.tagName.includes",
        # The form an element belongs to, and the walks up through it (B1 of round 1).
        "f.tagName",
        "at.tagName",
        "n.parentElement",
        "at.closest(",
        "control.tagName",
        "control.form,",
        "n.getRootNode()",
        # A document's named image takes the document's property of that name likewise.
        "r && r.host",
        "doc.defaultView",
        "doc.elementFromPoint",
        "document.createTreeWalker",
        "root.getElementById",
        "scope.querySelectorAll",
        # A box bound from outside by `form=` is one of its form's `elements`, no descendant.
        'form.querySelectorAll("input, textarea")',
        # A text read before `.slice` is a string: an SVG link's `href` is an object.
        "(control.href ||",
        "(control.name ||",
        "n.name.slice",
        # A form, a document or a shadow root of another realm (a form a page script moved in
        # from a frame) fails `instanceof`; its brand holds (round 2 of the review).
        "instanceof HTMLFormElement",
        "instanceof Document",
        "instanceof ShadowRoot",
        "instanceof Element",
        'tag(f) === "FORM"',
        # An XHTML page's tag names are in lower case: every comparison is in upper case.
        'String(get(n, "tagName"));',
        'get(e, "tagName") ===',
    ],
)
def test_the_facts_read_no_forms_property_by_its_name(read: str) -> None:
    assert read not in detect.FACTS_JS
    assert read not in pages.CREDENTIAL_JS


def test_the_focus_is_read_through_the_prototypes() -> None:
    """An image named `activeElement` takes the document's property of that name; its row on
    Chromium is test_a29_native.py's `focus.html`."""
    assert "document.activeElement" not in actions.DEEP_FOCUS_JS
    assert ".shadowRoot" not in actions.DEEP_FOCUS_JS


@pytest.mark.parametrize(
    "read",
    [
        # An `<object id="body">` takes the document's `body` (A31, its rows `FOCUS_READ`).
        "document.body",
        "document.documentElement",
        # An XHTML page's tag names are in lower case.
        ": e.tagName",
        "e.tagName",
    ],
)
def test_the_focused_elements_tag_is_read_through_the_prototypes(read: str) -> None:
    assert read not in actions.FOCUS_TAG_JS
    assert ".toUpperCase()" in actions.FOCUS_TAG_JS


def test_the_code_box_compares_its_tag_in_upper_case() -> None:
    """An XHTML page's code box is one (A31, test_a25_native.py's `code.xhtml`)."""
    assert 'e.tagName === "INPUT"' not in detect.CODE_BOX_JS
    assert 'String(e.tagName).toUpperCase() === "INPUT"' in detect.CODE_BOX_JS


def test_every_read_takes_the_prototypes_get() -> None:
    """The one read of a form's or a document's property; its table on Chromium is
    test_a29_native.py's `BOUND`."""
    for js in (detect.FACTS_JS, detect.CREDENTIAL_FN, detect.SECRET_BOX_JS):
        assert detect.PROTO_GET_JS in js
        assert "/*get*/" not in js


def test_the_sign_in_rule_is_one_read_for_the_facts_the_snapshot_and_the_code_box() -> None:
    assert detect.CREDENTIAL_FN in detect.FACTS_JS
    assert detect.CREDENTIAL_FN in pages.CREDENTIAL_JS
    assert detect.CREDENTIAL_FN in detect.CODE_BOX_JS
    assert f"length <= {detect.SIGNIN_ENTRIES}" in detect.CREDENTIAL_FN
    assert "ENTRIES" not in detect.CREDENTIAL_FN
    assert "SCAN" not in detect.CREDENTIAL_FN
