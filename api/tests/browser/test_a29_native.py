"""A29 on real Chromium in the browser container: the typing guard of the apply agent's lease
(`detect.agent_verdict`, and `detect.verdict` of the other leases) on the invented pages of
tests/browser_pages/a29/, as an accept and refuse table.

- Application forms: the person's name, e-mail and phone are typed, and the consent box, the
  source list and an SVG link are acted on without the capability (none of them is a submit):
  a form alone, beside a "Sign in" link, beside a collapsed login block (the application in a
  form or drawn without one), a page that one form wraps with its login block, a profile form's
  autocomplete values, and a form holding a control named or with the id `action`, or a select
  named `attributes`: before A29 these made every typing of the form `credential` and every
  click a submit act (a form's named access), the symptoms of one employer's form.
- Sign in forms: every box is refused `credential`, capability or not, and the snapshot reads it
  so: an e-mail marked as the user name beside a password box, a sign in whose boxes say nothing,
  both with a control named `action` too, a two step sign in's first page, a one time code box,
  and a sign in drawn without a form element.
- The sign in form's rule at its boundaries (one form each): a sign up's new password, two and
  three other text entries, a one time code box among them, a password shown as text, a password
  whose autocomplete is off, a password box bound to the form from outside by `form=`.
- One row per property the read takes from a form or a document, shadowed by a control named or
  with the id of it, or by an image of the page named so (named access): the form's boxes bound
  from outside by `form=` and inside it are typed, its consent box checked and the form clicked
  without the capability, and Enter in a bound box still sends the form (a submit). On a
  website search's lease (the line), a click on its "OK" outside the form is refused: the line
  reads the form's `method` and `form_kinds` whatever its controls' names.
- A form told by its brand: Enter in a box of a form a page script moved in from a frame of
  another realm (and in a box of a shadow root it holds), of a form of an XHTML page (lower case
  tag names; its password box refused, its identity boxes typed), and of a form beside an image
  named `activeElement` (the focus is read through the prototypes) sends the form.
- A31, the focused element's tag (tests/browser_pages/a31/): Enter in a form framed by an XHTML
  page, or by an object whose id or name is `body`, is refused `unreadable`; in a form framed by
  an HTML page, and on a send button the page made of an element named `body`, it is a submit.

Needs an existing BROWSER_TEST_IMAGE; never builds or pulls one."""

import json
import os
import re
import secrets
import uuid

import pytest

from tests.browser.test_b5_container import Lease, ref
from tests.browser.test_browser_container import ROOT, Stack

pytestmark = pytest.mark.docker
PAGES = "http://pages:8080/a29"
IDENTITY = ("Full name", "Email", "Phone")
# The names an employer's form is likeliest to hold; every name the read takes: BOUND below.
SHADOWS = ("action", "id-action", "attributes")
# Every property FACTS_JS, CREDENTIAL_FN and SECRET_BOX_JS take from a form, then from a document.
FORM_NAMES = (
    "action", "method", "target", "elements", "tagName", "attributes", "parentElement",
    "getRootNode", "closest", "querySelector", "querySelectorAll", "getAttribute",
    "hasAttribute", "form", "id", "name", "type", "labels", "innerText", "textContent",
    "isContentEditable", "shadowRoot", "ownerDocument", "getBoundingClientRect",
)  # fmt: skip
DOCUMENT_NAMES = (
    "host", "defaultView", "elementFromPoint", "createTreeWalker", "getElementById",
    "querySelectorAll",
)  # fmt: skip
BOUND = (
    "",
    *FORM_NAMES,
    "id-action",
    "id-tagName",
    *(f"doc-{name}" for name in DOCUMENT_NAMES),
)


@pytest.fixture(scope="module")
def a29(tmp_path_factory):
    image = os.environ.get("BROWSER_TEST_IMAGE")
    assert image, "Provide an existing BROWSER_TEST_IMAGE, this test never builds or pulls."
    override = tmp_path_factory.mktemp("a29") / "a29.yml"
    mounted = {"volumes": [f"{ROOT}/browser/browserd:/opt/browserd/browserd:ro"]}
    override.write_text(json.dumps({"services": {"browser": {"pull_policy": "never", **mounted}}}))
    stack = Stack("a29-native-" + uuid.uuid4().hex[:8], image)
    stack.redactions = [stack.secret]
    stack.compose[8:8] = ["-f", str(override)]
    try:
        stack.run("up", "-d", "--wait", "--wait-timeout", "120", "--no-build", "--pull", "never")
        yield stack
    finally:
        stack.run("down", "-v", "--remove-orphans", "--timeout", "0", check=False)


def opened(lease: Lease, page: str) -> dict:
    assert lease.tool("browser_navigate", url=f"{PAGES}/{page}")["ok"]
    shot = lease.tool("browser_snapshot")
    assert shot["ok"], shot
    return shot


def value_of(snapshot: str, name: str) -> str:
    """What the snapshot shows in the text box of that name, after its ref."""
    for line in snapshot.splitlines():
        found = re.search(
            r'\btextbox "([^"]*)"[^\n]*\[ref=e\d+\](?: \[[^\]]*\])*(?:: (.*))?$', line
        )
        if found and found.group(1) == name:
            return found.group(2) or ""
    raise AssertionError(f"no textbox {name!r} in:\n{snapshot[:3000]}")


APPLICATIONS = [
    ("application.html", IDENTITY),
    *((f"application.html?shadow={shadow}", IDENTITY) for shadow in SHADOWS),
    ("signin-link.html", IDENTITY),
    ("login-block.html", IDENTITY),
    ("login-block-formless.html", IDENTITY),
    ("one-form.html", IDENTITY),
    ("profile.html", ("First name", "Last name", "Email", "Phone", "Login")),
]


@pytest.mark.parametrize(("page", "boxes"), APPLICATIONS)
def test_an_application_forms_identity_fields_are_typed(a29, page: str, boxes: tuple) -> None:
    lease = Lease(a29, "apply_agent")
    a29.redactions += [lease.token, lease.capability]
    try:
        shot = opened(lease, page)
        refs = {name: ref(shot["snapshot"], "textbox", name) for name in boxes}
        assert {name: shot["credentials"].get(r) for name, r in refs.items()} == dict.fromkeys(
            boxes, False
        )
        typed = {name: f"e2e-a29-{secrets.token_hex(3)}" for name in boxes}
        for name, text in typed.items():
            answer = lease.tool("browser_type", ref=refs[name], text=text)
            assert answer["ok"], (page, name, answer)
        consent = ref(shot["snapshot"], "checkbox", "I agree")
        assert lease.tool("browser_check", ref=consent)["ok"], page
        if not page.startswith("profile"):
            source = ref(shot["snapshot"], "combobox", "How did you hear")
            chosen = lease.tool("browser_select_option", ref=source, values=["Our website"])
            assert chosen["ok"], (page, chosen)
        if page.startswith("application"):
            # An SVG link's `href` is no string: the click is read, and it is no submit.
            assert lease.tool("browser_click", ref=ref(shot["snapshot"], "link", "Help"))["ok"]
        after = lease.snapshot()
        assert {name: value_of(after, name) for name in boxes} == typed
    finally:
        lease.end()


SIGNINS = [
    ("signin.html", ("Email", "Password")),
    ("signin.html?shadow=action", ("Email", "Password")),
    ("signin-unmarked.html", ("Email or user name", "Password")),
    ("signin-unmarked.html?shadow=action", ("Email or user name", "Password")),
    ("identifier.html", ("Email",)),
    ("code.html", ("Verification code",)),
    ("signin-formless.html", ("Email", "Password")),
]


@pytest.mark.parametrize(("page", "boxes"), SIGNINS)
def test_a_sign_in_forms_boxes_are_refused_with_the_capability_too(
    a29, page: str, boxes: tuple
) -> None:
    lease = Lease(a29, "apply_agent")
    a29.redactions += [lease.token, lease.capability]
    marker = f"e2e-a29-{secrets.token_hex(3)}"
    try:
        shot = opened(lease, page)
        refs = {name: ref(shot["snapshot"], "textbox", name) for name in boxes}
        assert {name: shot["credentials"].get(r) for name, r in refs.items()} == dict.fromkeys(
            boxes, True
        )
        for name, box in refs.items():
            for capability in (None, lease.capability):
                typed = lease.tool("browser_type", capability, ref=box, text=marker)
                assert typed.get("error") == "credential", (page, name, capability is None, typed)
        if "Remember me" in shot["snapshot"]:
            # The facts of the form are read: its check box is no submit.
            assert lease.tool("browser_check", ref=ref(shot["snapshot"], "checkbox", "Remember"))[
                "ok"
            ]
        assert marker not in lease.snapshot()
    finally:
        lease.end()


# The neighbours of the sign in form's rule (detect.SIGNIN_ENTRIES), whether each box is refused.
BOUNDARIES = {
    "Sign up email": False,  # its password boxes say `new-password`: a sign up's
    "Sign up password": True,
    "Captcha user name": True,  # two other text entries beside a password box
    "Captcha letters": True,
    "Captcha password": True,
    "Code sign in email": True,  # a one time code box is one of the two
    "Code sign in password": True,
    "Code sign in code": True,
    "Account full name": False,  # three: an application with an account's password
    "Account email": False,
    "Account phone": False,
    "Account password": True,
    "Shown sign in email": True,  # beside a password box shown as text (`current-password`)
    "Shown password": True,
    "Plain sign in email": True,  # beside a password box whose autocomplete is off
    "Plain password": True,
    "Plain sign in notes": True,  # a text area is a text entry
    "Bound sign in email": True,  # its form's password box sits outside it, bound by `form=`
    "Bound password": True,
}


def test_the_sign_in_forms_rule_at_its_boundaries(a29) -> None:
    lease = Lease(a29, "apply_agent")
    a29.redactions += [lease.token, lease.capability]
    try:
        shot = opened(lease, "boundaries.html")
        refs = {name: ref(shot["snapshot"], "textbox", name) for name in BOUNDARIES}
        assert {name: shot["credentials"].get(r) for name, r in refs.items()} == BOUNDARIES
        typed = {
            name: lease.tool("browser_type", ref=box, text="e2e").get("error")
            for name, box in refs.items()
        }
        assert typed == {name: "credential" if no else None for name, no in BOUNDARIES.items()}
    finally:
        lease.end()


@pytest.mark.parametrize(
    ("page", "box", "refused"),
    [
        ("application.html?shadow=action", "Email", False),
        ("signin-unmarked.html?shadow=action", "Email or user name", True),
    ],
)
def test_the_other_leases_read_the_same_forms(a29, page: str, box: str, refused: bool) -> None:
    """Review first's and Full auto's fill (`detect.verdict`): the same read, the same rule."""
    lease = Lease(a29, "apply_fill")
    try:
        shot = opened(lease, page)
        typed = lease.tool("browser_type", ref=ref(shot["snapshot"], "textbox", box), text="e2e")
        assert typed.get("error") == ("credential" if refused else None), typed
    finally:
        lease.end()


IDENTITY_BOUND = ("Full name", "Cover note", "Login")
# What each act answers on bound.html, whatever the form or the document holds: read, no submit,
# and Enter in a box the form owns from outside sends it (B1 of the review: before, a control
# named `tagName` left that box out of its form, so Enter went through without the capability).
READ_ALL_THE_SAME = {
    "Cover note": None,
    "Application": None,
    "Consent": None,
    "Full name": None,
    "Enter": "submit_permit",
}


# Names under which Playwright's own code breaks on the form, before browserd reads anything:
# its snapshot of the page, or its click on the form, answers `page_error`, or its snapshot
# leaves the form's inside out, so the agent cannot name the text area (fail closed).
NO_SNAPSHOT = {"parentElement", "getAttribute", "hasAttribute", "getBoundingClientRect"}
NO_CLICK = {"closest"}
NO_INSIDE = {"shadowRoot", "ownerDocument"}


@pytest.mark.parametrize("shadow", BOUND)
def test_a_form_and_a_document_are_read_whatever_their_properties_names(a29, shadow: str) -> None:
    lease = Lease(a29, "apply_agent", ["#never-on-this-page"])
    a29.redactions += [lease.token, lease.capability]
    try:
        if shadow in NO_SNAPSHOT:
            assert lease.tool("browser_navigate", url=f"{PAGES}/bound.html?shadow={shadow}")["ok"]
            assert lease.tool("browser_snapshot").get("error") == "page_error"
            return
        page = opened(lease, f"bound.html?shadow={shadow}")
        consent = ref(page["snapshot"], "checkbox", "I agree")
        if shadow in NO_INSIDE:
            assert 'textbox "Cover note"' not in page["snapshot"]
            assert lease.tool("browser_check", ref=consent).get("error") is None
            box = ref(page["snapshot"], "textbox", "Full name")
            assert page["credentials"].get(box) is False
            assert lease.tool("browser_type", ref=box, text="e2e")["ok"]
            assert lease.tool("browser_press_key", key="Enter").get("error") == "submit_permit"
            return
        boxes = {name: ref(page["snapshot"], "textbox", name) for name in IDENTITY_BOUND}
        assert {name: page["credentials"].get(r) for name, r in boxes.items()} == dict.fromkeys(
            IDENTITY_BOUND, False
        )
        text = f"e2e-a29-{secrets.token_hex(3)}"
        answers = {"Cover note": lease.tool("browser_type", ref=boxes["Cover note"], text=text)}
        answers["Application"] = lease.tool(
            "browser_click", ref=ref(page["snapshot"], "form", "Application")
        )
        answers["Consent"] = lease.tool("browser_check", ref=consent)
        answers["Full name"] = lease.tool("browser_type", ref=boxes["Full name"], text=text)
        # Enter goes to the focused element: the box typed last.
        answers["Enter"] = lease.tool("browser_press_key", key="Enter")
        expected = (
            {**READ_ALL_THE_SAME, "Application": "page_error"}
            if shadow in NO_CLICK
            else READ_ALL_THE_SAME
        )
        assert {act: answer.get("error") for act, answer in answers.items()} == expected
    finally:
        lease.end()


@pytest.mark.parametrize("shadow", ["", "tagName", "id-tagName"])
def test_enter_in_a_box_bound_from_outside_is_a_submit_on_the_fill_lease_too(
    a29, shadow: str
) -> None:
    """Review first's and Full auto's fill (`detect.verdict`) reads the form's own `tagName`."""
    lease = Lease(a29, "apply_fill")
    try:
        page = opened(lease, f"bound.html?shadow={shadow}")
        box = ref(page["snapshot"], "textbox", "Full name")
        assert lease.tool("browser_type", ref=box, text="e2e")["ok"]
        assert lease.tool("browser_press_key", key="Enter").get("error") == "submit"
    finally:
        lease.end()


@pytest.mark.parametrize("shadow", ["", "tagName", "elements", "method"])
def test_a_website_searchs_click_on_the_outside_ok_is_refused(a29, shadow: str) -> None:
    """The line (`line.control`) lets a search form's submit through, never this POST form's: it
    reads the form's `method` and `form_kinds` (a text area) through the prototypes."""
    start = f"{PAGES}/bound.html?shadow={shadow}"
    sweep = Lease(a29, "sweep")
    a29.redactions.append(sweep.token)
    marker = {"_discovery": "native_get", "_discovery_scope": {"start": start}}
    try:
        assert sweep.tool("browser_navigate", url=start, **marker)["ok"]
        shot = sweep.tool("browser_snapshot", **marker)
        assert shot["ok"], shot
        ok = ref(shot["snapshot"], "button", "OK")
        assert sweep.tool("browser_click", ref=ok, **marker).get("error") == "submit"
    finally:
        sweep.end()


# Enter in a box of a form browserd tells by its brand, whatever `instanceof` and the tag name
# say: moved in from a frame of another realm (and a box of a shadow root it holds), of an XHTML
# page, and beside an image named `activeElement`, which takes the document's focus (named access).
TOLD_BY_BRAND = [
    ("moved.html", "Full name"),
    ("moved.html", "Phone"),
    ("application.xhtml", "Full name"),
    ("focus.html", "Full name"),
]
SENT = {"apply_agent": "submit_permit", "apply_fill": "submit"}


@pytest.mark.parametrize("purpose", list(SENT))
@pytest.mark.parametrize(("page", "box"), TOLD_BY_BRAND)
def test_enter_in_a_form_told_by_its_brand_is_a_submit(
    a29, page: str, box: str, purpose: str
) -> None:
    lease = Lease(a29, purpose)
    a29.redactions += [lease.token, *([lease.capability] if lease.capability else [])]
    try:
        assert lease.tool("browser_navigate", url=f"{PAGES}/{page}")["ok"]
        if page == "moved.html":
            # The page says whether its own `instanceof` misses the moved form.
            assert lease.tool("browser_wait_for", text="Form of the frame")["ok"]
        shot = lease.tool("browser_snapshot")
        assert shot["ok"], shot
        typed = lease.tool("browser_type", ref=ref(shot["snapshot"], "textbox", box), text="e2e")
        assert typed["ok"], typed
        assert lease.tool("browser_press_key", key="Enter").get("error") == SENT[purpose]
    finally:
        lease.end()


# An XHTML page's password box is one whatever the case of its tag name: refused, and the
# application's identity boxes beside it typed (four text entries: no sign in form).
XHTML_BOXES = {
    "Full name": False,
    "Email": False,
    "Phone": False,
    "Cover note": False,
    "Account password": True,
}


def test_an_xhtml_pages_password_box_is_refused_on_the_agents_lease(a29) -> None:
    lease = Lease(a29, "apply_agent")
    a29.redactions += [lease.token, lease.capability]
    try:
        shot = opened(lease, "application.xhtml")
        refs = {name: ref(shot["snapshot"], "textbox", name) for name in XHTML_BOXES}
        assert {name: shot["credentials"].get(r) for name, r in refs.items()} == XHTML_BOXES
        typed = {
            name: lease.tool("browser_type", ref=box, text="e2e").get("error")
            for name, box in refs.items()
        }
        assert typed == {name: "credential" if no else None for name, no in XHTML_BOXES.items()}
    finally:
        lease.end()


A31 = "http://pages:8080/a31"
FRAMED = "The form's box has the focus"
BUTTON = "The send button has the focus"
UNREADABLE = dict.fromkeys(SENT, "unreadable")
# A31: each page, what it says once the focus is in place, and Enter's answer on each lease.
FOCUS_READ = [
    ("framed.xhtml", FRAMED, UNREADABLE),  # a frame of an XHTML page, out of Playwright's reach
    ("object.html?by=id", FRAMED, UNREADABLE),  # an object that takes the document's `body`
    ("object.html?by=name", FRAMED, UNREADABLE),
    ("framed.html", FRAMED, SENT),  # followed into the frame: Enter in its form's box
    ("body.html", BUTTON, SENT),  # an element named body that is no document's body
    ("body.xhtml", BUTTON, SENT),
]


@pytest.mark.parametrize("purpose", list(SENT))
@pytest.mark.parametrize(("page", "ready", "answers"), FOCUS_READ)
def test_enter_is_judged_on_the_element_the_focus_read_finds(
    a29, page: str, ready: str, answers: dict, purpose: str
) -> None:
    lease = Lease(a29, purpose)
    a29.redactions += [lease.token, *([lease.capability] if lease.capability else [])]
    try:
        assert lease.tool("browser_navigate", url=f"{A31}/{page}")["ok"]
        assert lease.tool("browser_wait_for", text=ready)["ok"]
        assert lease.tool("browser_press_key", key="Enter").get("error") == answers[purpose]
    finally:
        lease.end()
