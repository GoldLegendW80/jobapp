"""A50: on the review lease (`apply_review`: Review first, Full auto and the score's assistant) an
apply button that sends no filled form opens it without the capability, so a landing page's
"Postuler à cette offre" no longer stops Full auto; the send of a filled form stays refused
`submit_permit`, and the gate clicks it (hard rule 4).

The facts LANDING, ONE_CLICK, FORM_EMPTY and FORM_FILLED are those FACTS_JS read in Chromium on
the invented pages of tests/ats_forms/a50/ (the probe of the pull request);
test_a50_native.py reads them there on the browser image."""

from __future__ import annotations

import asyncio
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
from browserd.tools import actions  # noqa: E402

from tests.browser.test_a19_agent_lease import tab  # noqa: E402


def control(names: list[str], *, filled: int = 0, **rest: Any) -> dict[str, Any]:
    one = {
        "tag": "button", "type": "submit", "in_form": False, "form_entries": 0, "names": names,
        "holds_submit": False, "custom_submit": False, "selector_hit": False,
        "selector_error": False, **rest,
    }  # fmt: skip
    return {**one, "entries": {"filled": filled, "cut": False}, "point": dict(one)}


LANDING = control(["apply", "Postuler à cette offre"])  # a50/landing.html, its search box filled
ONE_CLICK = control(["apply", "Postuler en 1 clic"])  # a50/one-click.html
FORM_EMPTY = control(["Postuler"], in_form=True, form_entries=2)  # a50/form.html
FORM_FILLED = control(["Postuler"], filled=1, in_form=True, form_entries=2)  # a name typed


@pytest.mark.parametrize(
    "name",
    [
        "Postuler à cette offre", "Postuler", "POSTULER", "postuler maintenant", "Je postule",
        "Apply", "Apply now", "ApplyNow", "Apply for this job", "Apply for this position",
        "Apply on company website", "Easy Apply", "Apply with LinkedIn", "Candidater",
        "Candidatez", "Candidater à cette offre", "Postuler sur le site de l'employeur",
        "Apply here!", "apply-now",
    ],
)  # fmt: skip
def test_an_apply_button_with_nothing_filled_opens_the_form(name: str) -> None:
    facts = control([name])
    assert detect.opens_form(facts, action="click"), name
    lease = tab("apply_review", gate=False)
    assert lease.judge(facts, "click", "browser_click") is None
    assert not lease.submitted  # no possible send traced
    assert not lease.step_submit


@pytest.mark.parametrize(
    "name",
    [
        "Submit application", "Submit", "Send application", "Envoyer ma candidature",
        "Envoyer", "Soumettre", "Valider ma candidature", "Confirm and apply",
        "Complete application", "Finish", "Done", "Terminer", "Bewerbung absenden",
        "Postuler en 1 clic", "Postuler en un clic", "One-click apply", "1-Click Apply",
        "OneClick Apply", "Quick apply", "Postuler rapide", "Instant apply",
        "Candidature express", "Apply express", "Save and apply", "Enregistrer et postuler",
        "Apply 提交", "Apply and sub\u200bmit", "Postuler et finaliser", "Apply and send",
    ],
)  # fmt: skip
def test_a_send_or_a_one_click_send_stays_refused(name: str) -> None:
    facts = control([name])
    assert not detect.opens_form(facts, action="click"), name
    refused = tab("apply_review", gate=False).judge(facts, "click", "browser_click")
    if detect.agent_verdict(facts, action="click") is None:
        assert refused is None  # never a send by its words: it passed before A50 too
    else:
        assert refused is not None, name
        assert refused["error"] == "submit_permit", name


@pytest.mark.parametrize(
    ("facts", "why"),
    [
        (FORM_FILLED, "a filled form's send"),
        (FORM_EMPTY, "the send of a form a person fills, even empty"),
        (control(["Apply"], filled=1), "a field filled anywhere in the page"),
        (control(["Apply"], filled=3), "three"),
        ({**LANDING, "entries": {"filled": 0, "cut": True}}, "a page too large to read"),
        ({**LANDING, "entries": None}, "a read that threw"),
        ({k: v for k, v in LANDING.items() if k != "entries"}, "no read"),
        ({**LANDING, "entries": {"filled": False, "cut": False}}, "a bool"),
        ({**LANDING, "entries": {"filled": "0", "cut": False}}, "a string"),
        ({**LANDING, "holds_submit": True}, "a wrapper of a submit"),
        ({**LANDING, "custom_submit": True}, "a submit typed custom element"),
        ({**LANDING, "selector_hit": True}, "an adapter's submit selector"),
        ({**LANDING, "selector_error": True}, "a selector that failed"),
        ({**LANDING, "selector_hit": None}, "a structure fact unread"),
        ({**LANDING, "in_form": True, "form_entries": 1}, "in a form with an entry"),
        ({**LANDING, "in_form": True, "form_entries": -1}, "in a form cut at 300"),
        (
            {**{k: v for k, v in LANDING.items() if k != "form_entries"}, "in_form": True},
            "in a form whose entries were not read",
        ),
        ({**LANDING, "in_form": None}, "unread form"),
        ({**LANDING, "point": {**LANDING["point"], "names": ["Submit application"]}}, "the point"),
        ({**LANDING, "point": None}, "a point that could not be read"),
        ({**LANDING, "names": []}, "no name"),
        ({**LANDING, "names": ["Apply"] * 61}, "too many names"),
        ({**LANDING, "names": ["Apply", "submit-button"]}, "an id that says submit"),
        ("Postuler", "no facts"),
    ],
)
def test_what_is_not_an_apply_button_with_nothing_filled_is_refused(facts: Any, why: str) -> None:
    assert not detect.opens_form(facts, action="click"), why
    refused = tab("apply_review", gate=False).judge(facts, "click", "browser_click")
    assert refused is not None, why
    assert refused["error"] in ("submit_permit", "unreadable"), why


def test_a_form_in_the_page_with_nothing_to_fill_lets_its_apply_button_through() -> None:
    # A page wrapped in one form (a site built so), no field a person fills in it.
    assert detect.opens_form({**LANDING, "in_form": True, "form_entries": 0}, action="click")


@pytest.mark.parametrize("action", ["key", "check", "type"])
def test_only_a_click_opens(action: str) -> None:
    assert not detect.opens_form(LANDING, action=action)


def test_the_landing_page_s_button_then_the_filled_form_s_send() -> None:
    """The issue's case: on one Full auto lease the landing's button passes, the form's send
    stays refused once a field is filled, and the gate's click with the capability passes."""
    lease = tab("apply_review", gate=False)
    assert lease.judge(LANDING, "click", "browser_click") is None
    assert lease.judge(FORM_EMPTY, "click", "browser_click")["error"] == "submit_permit"
    lease.state.form_acted = True  # browser_type on the form
    assert lease.judge(FORM_FILLED, "click", "browser_click")["error"] == "submit_permit"
    gate = tab("apply_review", gate=True)
    assert gate.judge(FORM_FILLED, "click", "browser_click") is None
    assert gate.submitted


def test_after_the_agent_filled_anything_no_apply_button_passes() -> None:
    # A wizard that keeps its values in a script shows an empty page before its last "Apply".
    lease = tab("apply_review", gate=False)
    lease.state.form_acted = True
    assert lease.judge(LANDING, "click", "browser_click")["error"] == "submit_permit"
    lease.state.end()
    assert lease.state.form_acted is False


def test_the_rule_is_the_review_lease_s_alone() -> None:
    # One click Apply keeps its arm and send watch (A35); a list lease keeps the detector.
    refused = tab("apply_agent", gate=False).judge(LANDING, "click", "browser_click")
    assert refused is not None
    assert refused["error"] == "submit_permit"
    assert tab("apply_fill", gate=False).judge(LANDING, "click", "browser_click") is not None
    # The gate's own click on the review lease is the capability's, traced as before.
    gate = tab("apply_review", gate=True)
    assert gate.judge(LANDING, "click", "browser_click") is None
    assert gate.submitted


def test_a_key_through_another_tool_is_not_an_opener() -> None:
    lease = tab("apply_review", gate=False)
    assert lease.judge(LANDING, "click", "browser_type_code") is not None


@pytest.mark.parametrize(
    ("name", "args", "acted"),
    [
        ("browser_type", {"ref": "e1", "text": "x"}, True),
        ("browser_select_option", {"ref": "e1", "values": ["a"]}, True),
        ("browser_check", {"ref": "e1"}, True),
        ("browser_file_upload", {"ref": "e1", "paths": ["cv.pdf"]}, True),
        ("browser_evaluate", {"function": "() => 1"}, True),
        ("browser_type_code", {"ref": "e1"}, True),
        ("browser_press_key", {"key": "a"}, True),
        ("browser_press_key", {"key": "Enter"}, True),
        ("browser_press_key", {"key": "Escape"}, False),
        ("browser_press_key", {"key": "PageDown"}, False),
        ("browser_click", {"ref": "e1"}, False),
        ("browser_snapshot", {}, False),
        ("browser_navigate", {"url": "https://careers.example.org/"}, False),
    ],
)
def test_the_acts_that_fill_mark_the_lease(
    name: str, args: dict[str, Any], acted: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def tool(tab: actions.Tab, args: dict[str, Any]) -> dict[str, Any]:
        return {"ok": False, "error": "stale_ref"}

    monkeypatch.setitem(actions.TOOLS, name, tool)
    lease = tab_of("apply_review")
    asyncio.run(actions._run(lease, name, args, None, None))
    assert lease.state.form_acted is acted


def tab_of(purpose: str) -> actions.Tab:
    return tab(purpose, gate=False)


def test_facts_js_reads_the_entries() -> None:
    source = detect.FACTS_JS
    assert "out.entries = filledOf()" in source
    assert "catch (e) { out.entries = null; }" in source  # a throw reads as unread: refused
    assert "form_entries: formEntries" in source
    assert '"[role=search], search"' in source
    assert "if (inner) roots.push(inner);" in source  # open shadow roots are read
