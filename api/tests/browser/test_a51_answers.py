"""A51: on the review lease (`apply_review`: Review first, Full auto and the score's assistant, as
test_a32_full_auto_assistant.py and test_a49_by_itself.py show of the leases they take) a "Yes"
or "No" that answers a question of the form goes ahead without the capability; the send of the
filled form, a "Yes, submit" and a "Confirm" stay refused `submit_permit`, and the gate clicks
the send (hard rule 4).

YES, NO, YES_PRESSED, SUBMIT, LONE_YES, YES_SUBMIT, CONFIRM and DIALOG_YES are the facts FACTS_JS
read in Chromium on the invented pages of tests/ats_forms/a51/ (the probe of the pull request,
trimmed to the keys the rules read); test_a51_native.py reads them there on the browser image."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.skipif(
    not (ROOT / "browser/browserd").is_dir(), reason="the repository root is not mounted here"
)
sys.path.insert(0, str(ROOT / "browser"))

from browserd import detect  # noqa: E402

from tests.browser.test_a19_agent_lease import tab  # noqa: E402
from tests.browser.test_a50_opens_form import LANDING, Opened, clicked, request  # noqa: E402


def choice(
    text: str,
    *,
    names: list[str] | None = None,
    beside: Any = None,
    empty: Any = 3,
    pressed: Any = None,
    group: Any = None,
    dialog: Any = False,
    **rest: Any,
) -> dict[str, Any]:
    """A `<button>` with no type in no form (as yes-no.html's), its answer facts, and the same
    facts under the click point."""
    answer = {
        "text": text, "pressed": pressed, "beside": [] if beside is None else beside,
        "group": [] if group is None else group, "dialog": dialog, "empty": empty,
    }  # fmt: skip
    one = {
        "tag": "button", "type": "submit", "typed": False, "role": "", "in_form": False,
        "form_entries": -1, "names": [text] if names is None else names, "holds_submit": False,
        "custom_submit": False, "selector_hit": False, "selector_error": False,
        "answer": answer, **rest,
    }  # fmt: skip
    return {**one, "wizard": None, "point": {**one, "inside": True}}


YES = choice("Yes", beside=["No"])  # a51/yes-no.html, the first question, nothing typed yet
NO = choice("No", beside=["Yes"])
YES_PRESSED = choice("Yes", beside=["No"], pressed="true", empty=1)  # chosen, name and email typed
SUBMIT = choice("Submit Application")
LONE_YES = choice("Yes", empty=0)  # a51/send.html, every field filled
YES_SUBMIT = choice("Yes, submit my application", empty=0)
CONFIRM = choice("Confirm", empty=0)
DIALOG_YES = choice("Yes", names=["yes", "Yes"], beside=["No"], empty=1, dialog=True)


def test_the_issue_s_yes_was_refused_as_a_send() -> None:
    # Before A51: a `<button>` with no type is a default submit, and outside a form no written
    # send follows it, so it is no step (A39); the agent asked the person.
    assert detect.agent_verdict(YES, action="click") == "submit"
    assert not detect.review_step(YES, action="click")
    assert not detect.opens_form(YES, action="click")


@pytest.mark.parametrize("facts", [YES, NO, YES_PRESSED])
def test_a_question_s_answer_passes_and_is_watched(facts: dict[str, Any]) -> None:
    assert detect.answers_question(facts, action="click")
    lease = tab("apply_review", gate=False)
    assert lease.judge(facts, "click", "browser_click") is None
    assert not lease.submitted
    assert not lease.step_submit  # no possible send traced by the pass itself
    assert lease.opening  # its click is watched (`opening_click`)
    assert lease.state.form_acted  # the form holds an answer: no apply button opens it now


def test_the_issue_s_form_on_one_lease_then_the_gate_s_send() -> None:
    """Yes, then No of the next question, pass; "Submit Application" stays refused; the gate's
    click with the capability sends."""
    lease = tab("apply_review", gate=False)
    assert lease.judge(YES, "click", "browser_click") is None
    assert lease.judge(NO, "click", "browser_click") is None
    refused = lease.judge(SUBMIT, "click", "browser_click")
    assert refused is not None
    assert refused["error"] == "submit_permit"
    gate = tab("apply_review", gate=True)
    assert gate.judge(SUBMIT, "click", "browser_click") is None
    assert gate.submitted


@pytest.mark.parametrize(
    ("facts", "why"),
    [
        (choice("YES", beside=["NO"]), "upper case"),
        (choice("yes", beside=["no"]), "lower case"),
        (choice("Yes.", beside=["No."]), "a full stop"),
        (choice(" No ", beside=["Yes"]), "spaces"),
        (choice("Oui", beside=["Non"]), "French"),
        (choice("Non", beside=["Oui"]), "French no"),
        (choice("Ja", beside=["Nein"]), "German"),
        (choice("Nein", beside=["Ja"]), "German no"),
        (choice("Ja", beside=["Nee"]), "Dutch"),
        (choice("Sí", beside=["No"]), "Spanish"),
        (choice("Sì", beside=["No"]), "Italian"),
        (choice("No", beside=["Sí"]), "Spanish no"),
        (choice("Sim", beside=["Não"]), "Portuguese"),
        (choice("Não", beside=["Sim"]), "Portuguese no"),
        (choice("Yes", beside=["No", "Not sure"]), "beside its other answer and more"),
        (choice("Yes", empty=0, pressed="false"), "a pressed state, not chosen yet"),
        (choice("Yes", empty=0, pressed="true"), "a pressed state, chosen"),
        (choice("Yes", empty=0, role="radio"), "a radio drawn as a button"),
        (choice("Yes", empty=0, tag="div", role="radio"), "a radio drawn as a div"),
        (choice("Yes", empty=0, pressed="mixed"), "an aria-checked of mixed"),
        (choice("Yes", empty=0, group=["Yes", "No"]), "a group of answers"),
        (choice("No", empty=0, group=["Oui", "Non", "Yes", "No"]), "two tongues"),
        (choice("Yes", empty=1), "a field of the form left empty"),
        (choice("Yes", empty=12), "many"),
        (choice("Yes", empty=0, type="button", beside=["No"]), "a typed button"),
        (choice("Yes", empty=0, tag="span", role="button", type="", beside=["No"]), "a span"),
        (choice("Yes", empty=0, dialog=True, pressed="true"), "a dialog's pressed answer"),
        (choice("Yes", empty=0, dialog=True, role="radio"), "a dialog's radio"),
        (choice("Yes", names=["Yes", "q-42-yes"], beside=["No"]), "an id with no send word"),
    ],
)  # fmt: skip
def test_the_accept_table(facts: dict[str, Any], why: str) -> None:
    assert detect.answers_question(facts, action="click"), why
    assert tab("apply_review", gate=False).judge(facts, "click", "browser_click") is None, why


@pytest.mark.parametrize(
    ("facts", "why"),
    [
        (SUBMIT, "the form's send"),
        (LONE_YES, "a lone Yes beside nothing, every field filled"),
        (YES_SUBMIT, "Yes, submit my application"),
        (CONFIRM, "Confirm"),
        (DIALOG_YES, "a dialog's Yes beside its No and an empty field"),
        (choice("Yes, submit", beside=["No"]), "Yes, submit"),
        (choice("Yes, send", beside=["No"]), "Yes, send"),
        (choice("Yes, apply", beside=["No"]), "Yes, apply"),
        (choice("Yes please", beside=["No"]), "two words"),
        (choice("Yes I confirm", beside=["No"]), "a confirm"),
        (choice("Oui, envoyer", beside=["Non"]), "French send"),
        (choice("Oui, postuler", beside=["Non"]), "French apply"),
        (choice("Ja, absenden", beside=["Nein"]), "German send"),
        (choice("Sí, enviar", beside=["No"]), "Spanish send"),
        (choice("Confirm", beside=["Cancel"]), "Confirm beside Cancel"),
        (choice("Submit", beside=["No"]), "Submit beside No"),
        (choice("Send", empty=4), "Send with empty fields"),
        (choice("Done", beside=["No"]), "a last step"),
        (choice("OK", beside=["Cancel"]), "OK"),
        (choice("Y", beside=["N"]), "a letter"),
        (choice("Yeah", beside=["No"]), "another word"),
        (choice("Yes 提交", beside=["No"]), "another script"),
        (choice("Yes ✓", beside=["No"]), "a symbol"),
        (choice("", beside=["No"]), "no text"),
        (choice("Yes", names=["Yes", "submit-application"], beside=["No"]), "an id saying submit"),
        (choice("Yes", names=["Confirm your application", "Yes"], beside=["No"]), "a label"),
        (choice("Yes", names=["Yes", "Bewerbung absenden"], beside=["No"]), "a German send"),
        (choice("Yes", names=["Yes", "Finish"], beside=["No"]), "a last step's name"),
        (choice("Yes", names=[], beside=["No"]), "no name"),
        (choice("Yes", names=["Yes"] * 61, beside=["No"]), "too many names"),
        (choice("Yes", empty=0, beside=["Yes"]), "beside a Yes only"),
        (choice("Yes", empty=0, beside=["Non"]), "beside the answer of another tongue"),
        (choice("Yes", empty=0, beside=["Submit"]), "beside a send"),
        (choice("Yes", empty=0, beside=None), "beside nothing"),
        (choice("Yes", empty=0, group=["Yes", "No", "Submit application"]), "a group with a send"),
        (choice("Yes", empty=0, group=None), "a group of more than 20 controls"),
        (choice("Yes", empty=0, group=[]), "no group"),
        (choice("Yes", empty=-1), "a page too large to read"),
        (choice("Yes", empty=True), "a bool"),
        (choice("Yes", empty="3"), "a string"),
        (choice("Yes", empty=0, pressed="yes"), "a pressed state of no value"),
        (choice("Yes", empty=0, pressed=True), "a pressed state of no string"),
        (choice("Yes", beside=["No"], dialog=None), "a dialog unread"),
        (choice("Yes", beside=["No"], empty=3, dialog=True), "a dialog, fields left"),
        (choice("Yes", beside=["No"], in_form=True), "a form's default submit"),
        (choice("Yes", beside=["No"], in_form=True, typed=True), "a form's submit button"),
        (choice("Yes", beside=["No"], tag="input", type="image", in_form=True), "a form's image"),
        (choice("Yes", beside=["No"], tag="input", in_form=True), "a form's submit input"),
        (choice("Yes", beside=["No"], tag="a", role="", type=""), "a link"),
        (choice("Yes", beside=["No"], role="link"), "a link's role"),
        (choice("Yes", beside=["No"], tag="input", type="text"), "a text box"),
        (choice("Yes", beside=["No"], holds_submit=True), "a wrapper of a submit"),
        (choice("Yes", beside=["No"], custom_submit=True), "a submit typed custom element"),
        (choice("Yes", beside=["No"], selector_hit=True), "an adapter's submit selector"),
        (choice("Yes", beside=["No"], selector_error=True), "a selector that failed"),
        (choice("Yes", beside=["No"], holds_submit=None), "a structure fact unread"),
        (choice("Yes", beside=["No"], answer=None), "the answer read threw"),
        (choice("Yes", beside=["No"], answer={"text": "Yes"}), "an answer read in part"),
        ({**YES, "point": SUBMIT["point"]}, "the click lands on the send"),
        ({**YES, "point": None}, "a point that could not be read"),
        ({**YES, "point": {**YES["point"], "answer": None}}, "the point's answer unread"),
        ({**SUBMIT, "point": YES["point"]}, "the send, its point an answer"),
        ("Yes", "no facts"),
    ],
)  # fmt: skip
def test_the_refuse_table(facts: Any, why: str) -> None:
    assert not detect.answers_question(facts, action="click"), why
    refused = tab("apply_review", gate=False).judge(facts, "click", "browser_click")
    if detect.agent_verdict(facts, action="click") is None:
        assert refused is None, why  # no send by its structure or words: it passed before A51
    else:
        assert refused is not None, why
        assert refused["error"] in ("submit_permit", "unreadable"), why


@pytest.mark.parametrize("action", ["key", "check", "type"])
def test_only_a_click_answers(action: str) -> None:
    assert not detect.answers_question(YES, action=action)


def test_the_rule_is_the_review_lease_s_click_alone() -> None:
    # One click Apply keeps its arm and send watch (A35); a fill lease keeps the detector.
    refused = tab("apply_agent", gate=False).judge(YES, "click", "browser_click")
    assert refused is not None
    assert refused["error"] == "submit_permit"
    assert tab("apply_fill", gate=False).judge(YES, "click", "browser_click") is not None
    assert tab("apply_review", gate=False).judge(YES, "click", "browser_type_code") is not None
    # The gate's own click on the review lease is the capability's, traced as before.
    gate = tab("apply_review", gate=True)
    assert gate.judge(YES, "click", "browser_click") is None
    assert gate.submitted
    assert not gate.opening


def test_after_an_answer_no_apply_button_opens_the_form() -> None:
    lease = tab("apply_review", gate=False)
    assert lease.judge(YES, "click", "browser_click") is None
    assert lease.judge(LANDING, "click", "browser_click")["error"] == "submit_permit"


def test_an_answer_after_a_take_over_still_passes() -> None:
    # The person's hands may have filled the form: an answer sends nothing all the same.
    lease = tab("apply_review", gate=False)
    lease.epoch = lambda: 2
    assert lease.judge(YES, "click", "browser_click") is None


@pytest.mark.parametrize(
    ("method", "url", "sent"),
    [
        ("POST", "https://jobs.a51-ats.test/api/application", True),
        ("PUT", "https://api.a51-ats.test/answers", True),
        ("GET", "https://jobs.a51-ats.test/api/form?step=2", False),
        ("POST", "https://analytics.a51-tracker.test/collect", False),
    ],
)
def test_a_send_during_the_answer_s_click_is_a_possible_send(
    method: str, url: str, sent: bool
) -> None:
    opened = Opened("https://jobs.a51-ats.test/example-robotics/42/application")
    lease = tab("apply_review", gate=False)
    assert lease.judge(YES, "click", "browser_click") is None

    async def page() -> Opened:
        return opened

    async def home() -> Any:
        return opened.context

    lease.page = page  # type: ignore[method-assign]
    lease.home = home  # type: ignore[method-assign]
    answer = clicked(lease, lambda: opened.context.listeners["request"](request(method, url)))
    assert answer == {"ok": True}
    assert lease.step_submit is sent
    assert opened.context.listeners == {}  # the watch ends with the click


def test_facts_js_reads_the_answer() -> None:
    source = detect.FACTS_JS
    assert "try { out.answer = answerOf(control, form); } catch (e) { out.answer = null; }" in (
        source
    )
    assert '"dialog, [role=dialog], [role=alertdialog], [aria-modal=true]"' in source
    assert '"fieldset, [role=group], [role=radiogroup]"' in source
