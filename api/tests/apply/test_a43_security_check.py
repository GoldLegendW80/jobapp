"""A43: the apply agent clicks a simple "Verify you are human" checkbox once per page, as the
website search agent does (browser B37), and asks the person when it does not clear. One prompt
serves One click Apply, Review first and Full auto's agent, so the rule is the same in each."""

from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, full_auto, run
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application
from tests.apply.test_a13_full_auto import turn_on
from tests.apply.test_a19_applier import Stop
from tests.apply.test_a32_full_auto_assistant import started, taken

PROMPT = " ".join(applier.PROMPT.split())
RULE = (
    'When a "Verify you are human" checkbox stops you (Cloudflare\'s "Just a moment", '
    "Turnstile), click that checkbox once, wait a few seconds with browser_wait_for, and read "
    "the page again with browser_snapshot. Click it only once per page, never click an image, "
    "puzzle or audio captcha (reCAPTCHA, hCaptcha), and never solve a check by code. When the "
    "checkbox does not clear, or another captcha stops you, look first for the employer's own "
    "form as below; ask the person with kind captcha only when there is none."
)


def test_the_prompt_lets_the_agent_click_a_simple_check_once() -> None:
    assert RULE in PROMPT


def test_the_old_ban_on_any_captcha_click_is_gone() -> None:
    assert "never click a captcha" not in PROMPT


def test_the_rule_names_only_tools_and_kinds_the_agent_has() -> None:
    assert {"browser_click", "browser_wait_for", "browser_snapshot"} <= set(applier.TOOLS)
    assert "captcha" in applier.ASK_KINDS


def test_the_rule_holds_in_every_mode() -> None:
    # Mode paragraphs ("When your first message has ...") come after the shared rules.
    assert PROMPT.index(RULE) < PROMPT.index("When your first message has review_first")
    # A49's part for an item a score started follows PROMPT, whose rules it keeps.
    assert applier.APPLY_AGENT.system_prompt.startswith(applier.PROMPT)


CHECK_PAGE = (
    '- heading "Just a moment..." [level=1] [ref=e1]\n'
    '- iframe "Widget containing a Cloudflare security challenge" [ref=e2]:\n'
    '  - checkbox "Verify you are human" [ref=f1e3]'
)


def test_review_first_does_not_list_the_click_on_the_check() -> None:
    # Cloudflare's checkbox sits in its own frame: Playwright's ref there is f<n>e<n>.
    session = applier.ApplySession(tools=None, capability=None, stop=Stop(), arm=None)  # type: ignore[arg-type]
    session.page = CHECK_PAGE
    session._record("browser_click", {"ref": "f1e3"}, CHECK_PAGE, "Just a moment...")
    assert session.filled == []
    assert session.form_acts == 0


def test_full_auto_counts_a_check_only_once_the_agent_asks_about_it(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    turn_on(db, person_a)
    app_id = started(db, person_a)
    taken(factory, app_id)
    found = application(db, app_id)
    assert not full_auto._captcha_seen(db, found)
    run._event(db, found, "agent_asked", AT, kind="captcha", filled=0)
    db.commit()
    assert full_auto._captcha_seen(db, found)
