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
  whose autocomplete is off.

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
# The form's `method`, `target` and `elements` change no act: test_a29_typing_guard.py.
SHADOWS = ("action", "id-action", "attributes")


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
