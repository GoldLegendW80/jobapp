"""A41's rule, pure (no database, no browser): the page after the gate's click is a new step of
the form only when its structure proves it (`hand_back.new_step`), and anything else keeps the
end of before. The accept and refuse tables, the real Chromium snapshots of the invented wizard of
tests/ats_forms/a41/ (fixtures/a41_snapshots.json), the moves of `states`, the resumed session and
the agent's message."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from app.apply import applier, confirm, hand_back, states
from app.apply.models import Application, Mode, State

HOST = "https://jobs.example.org/apply/42"
STEP_1 = (
    '- heading "Robot Arm Engineer" [level=1] [ref=e2]\n'
    '- form "Application" [ref=e3]:\n'
    '  - textbox "Full name" [ref=e6]: Adaline Example\n'
    '  - textbox "Email" [ref=e7]: e2e-a41@example.org\n'
    '  - button "Next" [ref=e8]'
)


def ready(page: str = STEP_1, url: str = HOST, cut: Any = False) -> dict[str, Any]:
    return {"ref": "e8", "role": "button", "label": "Next", "page": page, "url": url, "cut": cut}


# browser/browserd/pages.py's ENTRY_LINE and REF, as browserd reads a text entry's ref.
ENTRY_LINE = re.compile(
    r'(?:textbox|searchbox|spinbutton|combobox)(?: "(?:[^"\\]|\\.)*")?(?P<attrs>(?: \[[^\]]*\])*)'
    r"(?::(?: .*)?)?"
)
ENTRY_REF = re.compile(r"(?:f\d{1,4})?e\d{1,7}")


def browserd_credentials(page: str) -> dict[str, bool]:
    """browserd's `credentials` on a page of no credential input: False for each text entry it
    reads (never a line written as a YAML string)."""
    found: dict[str, bool] = {}
    for raw in page.splitlines():
        stripped = raw.lstrip(" ")
        hit = ENTRY_LINE.fullmatch(stripped[2:].rstrip()) if stripped.startswith("- ") else None
        ref = re.search(r"\[ref=([^\]]*)\]", hit["attrs"]) if hit else None
        if ref and ENTRY_REF.fullmatch(ref[1]):
            found[ref[1]] = False
    return found


def after(page: str, url: str = HOST, **over: Any) -> dict[str, Any]:
    shot = {"ok": True, "snapshot": page, "url": url, "cut": False}
    if isinstance(page, str):
        shot["credentials"] = browserd_credentials(page)
    return shot | over


def form(*lines: str) -> str:
    return '- form "Application" [ref=e20]:\n' + "\n".join("  " + line for line in lines)


# A step whose fields were on no earlier page: a new step, whatever field a person writes there.
NEW_STEPS = [
    form('- textbox "What is your notice period?" [ref=e11]', '- button "Next" [ref=e13]'),
    form('- textbox "Why Example Robotics?" [ref=e12]', '- button "Submit application" [ref=e9]'),
    form('- combobox "Country you live in" [ref=e14]:', '    - option "France"'),
    form('- radio "Willing to relocate" [ref=e15]', '- radio "Not willing" [ref=e16]'),
    form('- spinbutton "Years of experience" [ref=e17]'),
    form('- searchbox "Find your school" [ref=e18]'),
    form('- slider "Expected travel" [ref=e19]'),
    form('- listbox "Languages you speak" [ref=e21]'),
    form('- textbox "Kündigungsfrist" [ref=e22]'),
    form('- textbox "Préavis" [ref=e23]', '- button "Suivant" [ref=e24]'),
    form('- textbox "Your \\"main\\" project" [ref=e25]'),
    form('- textbox "Portfolio" [ref=e26]: https://example.org/alex'),
    form('- textbox "Notice period" [ref=f1e3]'),  # inside a frame of the page
    form('- checkbox "I agree to the terms" [ref=e28]', '- textbox "Start date" [ref=e29]'),
    form('- text: "Step 2 of 3"', '- textbox "Salary expectation" [ref=e32]'),
    form('- group "Step 2" [ref=e33]:', '    - textbox "City" [ref=e34]'),
    "\n".join(f'- textbox "Question {n}" [ref=e{100 + n}]' for n in range(40)),
    form('- combobox "Email preference" [ref=e35]'),  # another role than the earlier "Email"
]


@pytest.mark.parametrize("page", NEW_STEPS)
def test_a_new_step_is_handed_back(page: str) -> None:
    assert hand_back.new_step(ready(), after(page)) == ""


@pytest.mark.parametrize(
    "url",
    [HOST, HOST + "/step-2", "https://jobs.example.org/other?step=2", "https://JOBS.example.org/"],
)
def test_the_same_host_whatever_its_path_or_case(url: str) -> None:
    assert hand_back.new_step(ready(), after(NEW_STEPS[0], url)) == ""


NOT_A_STEP = [
    # No field a person writes: a confirmation, a review summary, a consent or upload page.
    ("Thank you, your application was received.", "no_fields"),
    ('- heading "Thank you for applying" [level=1] [ref=e2]', "no_fields"),
    (form('- text: "Full name: Adaline Example"', '- button "Submit" [ref=e9]'), "no_fields"),
    (form('- checkbox "I agree" [ref=e5]', '- button "Submit" [ref=e9]'), "no_fields"),
    (form('- switch "Keep me informed" [ref=e5]'), "no_fields"),
    (form('- button "Choose File" [ref=e5]', '- button "Upload" [ref=e6]'), "no_fields"),
    (form('- textbox "Notice period" [disabled] [ref=e5]'), "no_fields"),
    (form('- textbox "Notice period"'), "no_fields"),  # no ref: nothing to act on
    (form('- button "textbox" [ref=e5]'), "no_fields"),
    (form('- text: textbox "Notice" [ref=e5]'), "no_fields"),
    ("", "no_fields"),
    # The form of before shown again: emptied after a send, or with an error.
    (STEP_1.replace(": Adaline Example", "").replace(": e2e-a41@example.org", ""), "same_fields"),
    (STEP_1 + '\n- alert: "Email is not valid"', "same_fields"),
    (form('- textbox "Email" [ref=e40]', '- textbox "Notice" [ref=e41]'), "same_fields"),
    # A field of before shown again disabled, or with no ref, is the same field.
    (form('- textbox "Full name" [disabled] [ref=e30]', '- textbox "Referee" [ref=e31]'),
     "same_fields"),
    (form('- textbox "Email"', '- textbox "Referee" [ref=e31]'), "same_fields"),
]  # fmt: skip


@pytest.mark.parametrize(("page", "why"), NOT_A_STEP)
def test_what_is_no_new_step_keeps_the_end_of_before(page: str, why: str) -> None:
    assert hand_back.new_step(ready(), after(page)) == why


def test_a_field_of_before_disabled_there_is_the_same_field() -> None:
    before = ready(STEP_1.replace("[ref=e7]", "[disabled] [ref=e7]"))
    page = form('- textbox "Email" [ref=e40]', '- textbox "Notice" [ref=e41]')
    assert hand_back.new_step(before, after(page)) == "same_fields"


def test_a_field_written_as_a_yaml_string_is_the_same_field() -> None:
    page = form("- 'textbox \"Email\" [ref=e40]'", '- textbox "Notice" [ref=e41]')
    shot = after(page, credentials={"e40": False, "e41": False})
    assert hand_back.new_step(ready(), shot) == "same_fields"


SIGN_IN = form(
    '- textbox "Email address" [ref=e11]',
    '- textbox "Password" [ref=e12]',
    '- button "Sign in" [ref=e13]',
)
FULL = {"e11": False, "e12": False, "e13": False}


# browserd leaves out each box it could not read: the page is then never proven free of one.
@pytest.mark.parametrize(
    ("page", "read"),
    [
        (SIGN_IN, {}),
        (SIGN_IN, {"e11": False}),
        (SIGN_IN, {"e12": False}),
        (SIGN_IN, {"e11": False, "e13": False}),
        (SIGN_IN, {"e11": False, "e12": None}),
        (SIGN_IN, {"e11": False, "e12": 0}),
        (SIGN_IN, {"e11": False, "e12": "false"}),
        (SIGN_IN, {"e11": False, "e12": True}),
        # browserd read the Password box as no credential input: its label still makes it one.
        (SIGN_IN, FULL),
        (form('- textbox "Pass phrase" [ref=e11]'), {"e11": False}),
        (form('- textbox "Verification code" [ref=e11]'), {"e11": False}),
        (form('- textbox "Notice period" [ref=e11]', '- textbox "Start date" [ref=e12]'),
         {"e11": False}),
        (form('- textbox "Notice period" [ref=f1e3]'), {}),
        (form('- textbox "Notice period" [ref=f1e3]'), {"e3": False}),
        (form('- textbox "Notice period" [disabled] [ref=e11]', '- textbox "City" [ref=e12]'),
         {"e12": False}),
        (form('- searchbox "Find your school" [ref=e11]'), {}),
        (form('- spinbutton "Years of experience" [ref=e11]'), {}),
        (form('- combobox "Country you live in" [ref=e11]:', '    - option "France"'), {}),
        # A name holding ": " comes as a YAML string, which browserd does not read for a box.
        (form("- 'textbox \"Notice: in weeks\" [ref=e27]'"), browserd_credentials(
            form("- 'textbox \"Notice: in weeks\" [ref=e27]'"))),
        ("\n".join(f'- textbox "Question {n}" [ref=e{100 + n}]' for n in range(201)),
         {f"e{100 + n}": False for n in range(200)}),
    ],
)  # fmt: skip
def test_a_box_browserd_did_not_read_as_no_credential_keeps_the_end_of_before(
    page: str, read: dict[str, Any]
) -> None:
    assert hand_back.new_step(ready(), after(page, credentials=read)) == "credentials"


def test_the_fake_reads_the_boxes_as_browserd_does() -> None:
    assert browserd_credentials(SIGN_IN) == {"e11": False, "e12": False}
    assert browserd_credentials(form('- textbox "Notice" [disabled] [ref=f1e3]')) == {"f1e3": False}
    assert browserd_credentials(form("- 'textbox \"A: b\" [ref=e5]'")) == {}
    assert browserd_credentials(form('- text: textbox "Notice" [ref=e5]')) == {}


def test_an_unnamed_field_on_both_pages_is_the_same_field() -> None:
    before = ready(form("- textbox [ref=e5]", '- button "Next" [ref=e8]'))
    assert hand_back.new_step(before, after(form("- textbox [ref=e9]"))) == "same_fields"


@pytest.mark.parametrize(
    ("ready_", "after_", "why"),
    [
        (ready(), after(NEW_STEPS[0], "https://apply.example.org/x"), "other_site"),
        (ready(), after(NEW_STEPS[0], "https://example.org/x"), "other_site"),
        (ready(), after(NEW_STEPS[0], "https://jobs.example.org.evil.test/x"), "other_site"),
        (ready(), after(NEW_STEPS[0], ""), "other_site"),
        (ready(url=""), after(NEW_STEPS[0], ""), "other_site"),
        (ready(), after(NEW_STEPS[0], "about:blank"), "other_site"),
        (ready(), after(NEW_STEPS[0], cut=True), "cut"),
        (ready(), {k: v for k, v in after(NEW_STEPS[0]).items() if k != "cut"}, "cut"),
        (ready(cut=True), after(NEW_STEPS[0]), "cut"),
        (ready(cut=None), after(NEW_STEPS[0]), "cut"),
        (ready("x" * applier.SNAPSHOT_MAX), after(NEW_STEPS[0]), "cut"),
        (ready(), after(NEW_STEPS[0] + "x" * applier.SNAPSHOT_MAX), "cut"),
        (ready(), after(NEW_STEPS[0], credentials={"e11": True}), "credentials"),
        (ready(), after(NEW_STEPS[0], credentials={"e11": None}), "credentials"),
        (ready(), after(NEW_STEPS[0], credentials=None), "credentials"),
        (ready(), after(NEW_STEPS[0], credentials=["e11"]), "credentials"),
        (ready(), after(NEW_STEPS[0], ok=False), "unread"),
        (ready(), after(None), "unread"),  # type: ignore[arg-type]
        (ready(None), after(NEW_STEPS[0]), "unread"),  # type: ignore[arg-type]
        (ready(), {"ok": False, "error": "person_used"}, "unread"),
    ],
)
def test_a_page_read_in_doubt_keeps_the_end_of_before(
    ready_: dict[str, Any], after_: dict[str, Any], why: str
) -> None:
    assert hand_back.new_step(ready_, after_) == why


def test_real_chromium_snapshots_of_the_invented_wizard() -> None:
    """tests/ats_forms/a41/: two middle steps handed back, the real send's confirmation and a
    form shown again after its send kept (the snapshots of the pull request's local run)."""
    found = json.loads((Path(__file__).parent / "fixtures" / "a41_snapshots.json").read_text())
    verdicts = {
        p["name"]: hand_back.new_step(
            ready(p["before"], p["before_url"]), after(p["after"], p["after_url"])
        )
        for p in found["pairs"]
    }
    assert verdicts == {
        "wizard step 1 to 2": "",
        "wizard step 2 to 3": "",
        "wizard send to confirmation": "no_fields",
        "again send shows the form again": "same_fields",
    }


# --- the moves ---------------------------------------------------------------------------------


def app(state: State, mode: Mode = Mode.review, dry_run: bool = False) -> Application:
    return Application(state=state, mode=mode, dry_run=dry_run)


@pytest.mark.parametrize("mode", [Mode.review, Mode.full_auto])
def test_the_hand_back_moves_submitting_to_filling(mode: Mode) -> None:
    found = app(State.submitting, mode)
    states.move(found, State.filling, applier.datetime(2026, 12, 8), gate_step=True)
    assert found.state is State.filling
    assert found.submitted_at is None


@pytest.mark.parametrize(
    ("state", "mode", "dry_run", "to"),
    [
        (State.submitting, Mode.direct, False, State.filling),  # One click Apply keeps its own
        (State.submitting, Mode.manual, False, State.filling),
        (State.submitting, Mode.review, True, State.filling),
        (State.submitting, Mode.review, False, State.ready),
        (State.submit_unknown, Mode.review, False, State.filling),
        (State.submitted, Mode.review, False, State.filling),
        (State.queued, Mode.review, False, State.submitting),
        (State.needs_person, Mode.review, False, State.submitting),
        (State.ready, Mode.review, False, State.held),
    ],
)
def test_no_other_move_rides_on_the_hand_back(
    state: State, mode: Mode, dry_run: bool, to: State
) -> None:
    with pytest.raises(states.TransitionError):
        states.move(app(state, mode, dry_run), to, applier.datetime(2026, 12, 8), gate_step=True)


@pytest.mark.parametrize("state", [State.filling, State.ready, State.approved, State.held])
def test_after_a_hand_back_an_end_goes_through_submitting(state: State) -> None:
    found = app(state)
    states.move(found, State.submitting, applier.datetime(2026, 12, 8), gate_step=True)
    assert found.state is State.submitting


# --- the session and the message ---------------------------------------------------------------


def test_the_session_goes_on_filling_with_what_it_filled_and_its_traces() -> None:
    session = applier.ApplySession(tools=None, capability=None, stop=None, arm=None, review=True)  # type: ignore[arg-type]
    session.filled = [{"step": "About you", "label": "Email", "kind": "text", "value": "x"}]
    session.phase, session.ready, session.clicked, session.armed = "confirm", ready(), True, True
    session.done, session.sent, session.step_sent = ("failed", "A further step.", ""), "yes", True
    session.go_on(42.0)
    assert (session.phase, session.ready, session.done, session.stopped) == ("fill", None, None, "")
    assert (session.sent, session.clicked, session.run_until) == ("", False, 42.0)
    assert session.filled
    assert session.armed
    assert session.step_sent


def test_the_message_of_the_new_step() -> None:
    first = json.dumps({"posting": {"title": "Robot Arm Engineer"}, "earlier_send": True,
                        "review_first": True})  # fmt: skip
    message = json.loads(applier._next_step_message(first))
    assert message == {"posting": {"title": "Robot Arm Engineer"}, "review_first": True,
                       "gate_step": True}  # fmt: skip
    assert "When your first message has gate_step" in applier.PROMPT
    assert "—" not in applier.PROMPT
    assert "–" not in applier.PROMPT
    assert " - " not in applier.PROMPT


def test_each_list_after_a_hand_back_hashes_apart_from_the_one_before() -> None:
    listed = [{"step": "About you", "label": "Email", "kind": "text", "value": "x"}]
    versions = {"cv": {"version_id": "v1"}}
    first = confirm.fields_hash(listed, "Next", versions)
    assert first == confirm.fields_hash(listed, "Next", versions, 0)
    hashes = {confirm.fields_hash(listed, "Next", versions, n) for n in range(4)}
    assert len(hashes) == 4


def test_the_snapshot_s_cut_reaches_apply_ready() -> None:
    session = applier.ApplySession(tools=None, capability=None, stop=None, arm=None, review=True)  # type: ignore[arg-type]
    assert session.page_cut is True  # until browserd said it was not cut
