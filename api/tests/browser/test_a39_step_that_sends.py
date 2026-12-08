"""A39: on Review first's lease (`apply_review`, also Full auto's assistant, A32) a step act
passes only on a page that shows it is no last step; a control that may be the final send, or
whose page cannot be read, is refused `submit_permit`, so the agent names it to the gate
(`apply_ready`) and nothing leaves before the check by model and the decision.

The facts below are those FACTS_JS read on the invented forms of tests/ats_forms/a39/ (and the
A20 wizard of tests/ats_forms/a20/review.html) in Chromium; test_a39_native.py reads them there
on the browser image."""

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


def page(**rest: Any) -> dict[str, Any]:
    """FACTS_JS `wizard` of a middle step: a later step in the indicator, two fields, no box."""
    return {"later_step": True, "fields": 2, "required_boxes": 0, "send_after": False,
            "cut": False, **rest}  # fmt: skip


def button(name: str, wizard: Any, *, typed: bool = True, **rest: Any) -> dict[str, Any]:
    return {"names": [name], "tag": "button", "type": "submit", "typed": typed, "in_form": True,
            "wizard": wizard, **rest}  # fmt: skip


# The three forms of the issue, read on real Chromium (the probe of the pull request).
MIDDLE_CONTINUE = button("Continue", page())  # a39/continue.html, step 1
LAST_CONTINUE = button("Continue", page(later_step=False, fields=1))  # its step 2, which sends
SUMMARY = button("Continue", page(fields=0))  # a39/summary.html, step 2: a "Sent" step follows
CONSENT = button("Continue", page(fields=1, required_boxes=1))  # a39/consent.html, step 2
# The production case: a step phrase on a page with no step indicator at all.
NO_INDICATOR = button("Continue", page(later_step=False, fields=3))
# Round 1: last steps whose current marker has a sibling that is no step, read on Chromium: a
# screen reader span beside the marked span (a39/screen-reader.html), a help link beside the
# marked link of a div indicator (a39/help-link.html), a later list item a person cannot see
# (a39/hidden-step.html). The nearest list item has no later list item a person sees.
SCREEN_READER = button("Continue", page(later_step=False, fields=1))
HELP_LINK = button("Continue", page(later_step=False))
HIDDEN_STEP = button("Continue", page(later_step=False, fields=1))


@pytest.mark.parametrize(
    ("facts", "passes"),
    [
        (MIDDLE_CONTINUE, True),
        (button("Next", page()), True),
        (LAST_CONTINUE, False),
        (SUMMARY, False),
        (CONSENT, False),
        (NO_INDICATOR, False),
        (SCREEN_READER, False),
        (HELP_LINK, False),
        (HIDDEN_STEP, False),
    ],
    ids=[
        "middle", "middle_next", "last_continue", "summary", "consent", "no_indicator",
        "screen_reader", "help_link", "hidden_step",
    ],
)  # fmt: skip
def test_a_step_act_passes_only_on_a_middle_step(facts: dict[str, Any], passes: bool) -> None:
    assert detect.review_step(facts, action="click") is passes
    lease = tab("apply_review", gate=False)
    refused = lease.judge(facts, "click", "browser_click")
    if passes:
        assert refused is None
        assert lease.step_submit  # still traced: the api counts a step act as a possible send
    else:
        # The agent is told to name it with apply_ready; the gate clicks it after the decision.
        assert refused is not None
        assert refused["error"] == "submit_permit"
        assert not lease.step_submit
        assert not lease.submitted
        gate = tab("apply_review", gate=True)
        assert gate.judge(facts, "click", "browser_click") is None
        assert gate.submitted


def test_one_click_apply_s_lease_is_unchanged() -> None:
    # Its agent sends on the person's click (decisions, 2026-11-05): the capability passes.
    for facts in (LAST_CONTINUE, SUMMARY, NO_INDICATOR, SCREEN_READER, NO_FORM, TYPELESS):
        assert tab("apply_agent", gate=True).judge(facts, "click", "browser_click") is None


@pytest.mark.parametrize("phrase", sorted(detect.STEP_PHRASES))
def test_every_step_phrase_needs_the_page(phrase: str) -> None:
    assert detect.review_step(button(phrase, page()), action="click")
    for wizard in (page(later_step=False), page(fields=0), page(required_boxes=1), None):
        assert not detect.review_step(button(phrase, wizard), action="click"), (phrase, wizard)
    # A send after it in the form does not make a step phrase a middle step.
    assert not detect.review_step(
        button(phrase, page(later_step=False, send_after=True)), action="click"
    )


# A default submit with no send word ("Add another", Yes or No, an upload picker), A20's round 1:
# a middle step, or a send of its form after it on a page that is no last one. `send_after` is
# FACTS_JS' read: a later visible submit or image input of the same form, or a later visible
# button of it whose type attribute is written "submit"; outside any form it is always false.
# Read on Chromium: a39/no-form.html (no form, a cookie banner's button after it),
# a39/typeless.html (a Cancel with no type after it), a39/no-indicator.html (a written Next).
NO_FORM = button("Proceed", page(later_step=False), typed=False, in_form=False)
TYPELESS = button("Proceed", page(later_step=False), typed=False)
WRITTEN_NEXT = page(later_step=False, fields=4, send_after=True)


@pytest.mark.parametrize(
    ("name", "wizard", "passes"),
    [
        ("Add another", page(later_step=False, send_after=True), True),
        ("Yes", page(later_step=False, send_after=True), True),
        ("Upload your CV", page(later_step=False, send_after=True), True),
        ("Add another", page(), True),
        ("Add another", page(later_step=False), False),  # it may be the form's own send
        ("Proceed", page(later_step=False), False),
        ("OK", page(later_step=False), False),
        ("Go", page(later_step=False, fields=0, send_after=True), False),
        ("Yes", page(later_step=False, send_after=True, required_boxes=1), False),
        ("Upload", page(send_after=True, cut=True), False),
        ("Add another", WRITTEN_NEXT, True),  # a39/no-indicator.html, its "Add another"
        ("Yes", WRITTEN_NEXT, True),
        ("Proceed", NO_FORM["wizard"], False),
        ("Proceed", TYPELESS["wizard"], False),
    ],
)
def test_a_default_submit_passes_before_a_send_of_its_form(
    name: str, wizard: dict[str, Any], passes: bool
) -> None:
    facts = button(name, wizard, typed=False)
    assert detect.review_step(facts, action="click") is passes


def test_only_a_written_send_of_its_own_form_lets_a_default_submit_through() -> None:
    # The pages of round 1, as FACTS_JS read them: no later written send, so the agent names it.
    for facts in (NO_FORM, TYPELESS):
        assert not detect.review_step(facts, action="click")
        refused = tab("apply_review", gate=False).judge(facts, "click", "browser_click")
        assert refused is not None
        assert refused["error"] == "submit_permit"
    # a39/no-indicator.html: its "Add another" and Yes, a written Next after them, pass traced;
    # its Next, a step phrase with no step indicator, is refused.
    for name in ("Add another", "Yes", "No"):
        lease = tab("apply_review", gate=False)
        assert lease.judge(button(name, WRITTEN_NEXT, typed=False), "click", "x") is None
        assert lease.step_submit
    assert not detect.review_step(button("Next", page(later_step=False, fields=4)), action="click")


# A default submit whose name says apply or send in the languages of the owner's region is never
# a step, whatever its page: REVIEW_SEND refuses it before the page is read.
@pytest.mark.parametrize(
    "name",
    [
        "Jetzt bewerben", "Bewerben", "Bewerbung", "Aplicar", "Aplicar ahora", "Aplicar agora",
        "Solicitar", "Solicitar empleo", "Solliciteren", "Nu solliciteren", "Inviare", "Invia",
        "Invia candidatura", "Inviar", "Enviar", "Enviar solicitud", "Enviar candidatura",
        "Candidati", "Candidatar-se", "Candidatura", "Versturen", "Verstuur", "Verzenden",
        "Indienen", "Submeter", "Envía tu candidatura", "Direct reageren", "Reageer", "Iscriviti",
        "JETZT BEWERBEN", "jetztBewerben", "Aplicar!", "Enviar  ",
    ],
)  # fmt: skip
def test_an_apply_or_send_word_of_the_region_is_never_a_step(name: str) -> None:
    for wizard in (page(send_after=True), page(later_step=False, send_after=True)):
        assert not detect.review_step(button(name, wizard, typed=False), action="click"), name


@pytest.mark.parametrize(
    "name",
    [
        "Add another", "Yes", "No", "Ja", "Nein", "Si", "Oui", "Non", "Upload your CV", "Proceed",
        "OK", "Hinzufuegen", "Anadir otro", "Aggiungi", "Toevoegen", "Ajouter", "Choose file",
        "Remove", "Edit", "Back",
    ],
)  # fmt: skip
def test_a_default_submit_with_no_such_word_still_passes_on_a_middle_step(name: str) -> None:
    assert detect.review_step(button(name, page(send_after=True), typed=False), action="click")


@pytest.mark.parametrize(
    "wizard",
    [
        None,
        "later_step",
        [],
        {},
        {k: v for k, v in page().items() if k != "cut"},
        {k: v for k, v in page().items() if k != "required_boxes"},
        {k: v for k, v in page().items() if k != "fields"},
        page(later_step="true"),
        page(later_step=1),
        page(later_step=None),
        page(fields=True),
        page(fields="2"),
        page(fields=None),
        page(fields=-1),
        page(required_boxes=None),
        page(required_boxes="0"),
        page(required_boxes=2),
        page(cut=None),
        page(cut="false"),
        page(cut=True),
    ],
)
def test_a_page_that_cannot_be_read_fails_closed(wizard: Any) -> None:
    assert not detect.review_step(button("Next", wizard), action="click")
    assert not detect.review_step(button("Add another", wizard, typed=False), action="click")
    assert not detect.middle_step(wizard, step=False)


def test_the_page_is_read_from_the_clicked_element_not_the_point() -> None:
    # The element under the click point is judged by its names only; the page is the act's.
    facts = {**LAST_CONTINUE, "point": button("Continue", page())}
    assert not detect.review_step(facts, action="click")
    facts = {**MIDDLE_CONTINUE, "point": button("Continue", None)}
    assert detect.review_step(facts, action="click")
    # A step phrase anywhere among the targets asks for the step indicator.
    inner = {"names": ["Next"], "tag": "span", "type": "", "in_control": True}
    facts = button("Add another", page(later_step=False, send_after=True), typed=False)
    assert not detect.review_step({**facts, "point": inner}, action="click")


def test_facts_js_reads_the_page_of_the_act() -> None:
    source = detect.FACTS_JS
    assert '"[aria-current=step]"' in source
    assert "out.wizard = wizard(control, form)" in source
    assert "describe(el, true)" in source
    assert "describe(hit)" in source
    assert "catch (e) { out.wizard = null; }" in source  # a throw reads as unread: refused
    # Round 1: the later step is a list item, the later send a written one, both seen by a person.
    assert '"li, [role=listitem]"' in source
    assert "checkVisibility" in source
    assert '"[aria-hidden=true]"' in source
    assert 'call(n, "hasAttribute", "type")' in source
    assert "const after = form ?" in source


def test_the_api_tells_the_agent_a_refused_step_may_be_the_send() -> None:
    from app.apply import applier

    assert "A Next or Continue refused here may be the last step's send" in applier.REVIEW_SUBMIT
    assert "one it refuses may send the application" in applier.PROMPT
