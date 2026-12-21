"""A `submit_unknown` application says what its run recorded, and offers the one click that fits
(A30, issue #911), on a real Postgres. The case is read from the run's records (`send_doubt`):
the agent's own report of its send click after the arm, or its one wait at a sign in or an
account that nobody answered, by a run whose one act on a send control was its arm, that put
nothing in any form, and during which the person did not use the browser; anything else, and
any record that cannot tell, keeps both actions. The first case's one click, "It was not sent,
try again", is the person's Try again under the gate's locks, for the run the page showed, once
the duplicates a new Apply meets are read: the same state and events as Try again by hand, and a
next run that looks on the site first. The fakes are A27's sites."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, gate, run, send_doubt, submit
from app.apply.models import Application, Mode, State
from app.browser.tools import LeaseTools
from app.jobs.models import Job, JobStatus
from app.main import create_app
from tests.apply.a6_support import FakeQueue
from tests.apply.conftest import AT, Person
from tests.apply.test_a5_run import application, events, started
from tests.apply.test_a6_gate import _password
from tests.apply.test_a12_likes import SECRET_KEY
from tests.apply.test_a19_applier import Stop
from tests.apply.test_a27_unknown_only_after_the_click import (
    BUTTON,
    OFFER,
    WALL,
    Board,
    clicks,
    go,
    svc,
)
from tests.conftest import make_settings
from tests.documents.two_sessions import in_thread, wait_until_blocked
from tests.identity.api_helpers import Api

SAID, WAITED, MAY = send_doubt.SAID_NOT_SENT, send_doubt.WAITED_AT_WALL, send_doubt.MAY_HAVE_SENT
APPLY_TO_WALL = {
    OFFER: '- heading "Applied AI Engineer, Example Robotics" [level=1]\n- button "Apply" [ref=e2]',
    WALL: '- heading "Create an account to apply" [level=1]\n'
    '- textbox "Email" [ref=e3]\n- textbox "Password" [ref=e4]\n'
    '- button "Create account" [ref=e5]',
}
WHY = "The Apply button did nothing and no form opened."


@pytest.fixture
def api_app(migrated_url: str, forms_base_url: str) -> FastAPI:
    settings = make_settings(
        migrated_url, secret_key=SECRET_KEY, apply_stub_base_url=forms_base_url
    )
    app = create_app(settings, clock=lambda: AT)
    app.state.queue = FakeQueue()
    return app


def button(sends: bool = False) -> Board:
    """The posting's own Apply, a button browserd marks; `sends`: a one click apply."""
    marked = frozenset({"e2"})
    return Board(BUTTON, marked=marked, sends=marked if sends else frozenset())


def case(db: Session, app_id: uuid.UUID) -> str | None:
    return send_doubt.doubt_of(db, application(db, app_id)).case


def arm(db: Session, app_id: uuid.UUID) -> int:
    found = send_doubt.doubt_of(db, application(db, app_id)).arm
    assert found is not None
    return found


def unknown(
    db: Session,
    factory: sessionmaker[Session],
    person: Person,
    script: Any,
    site: Board | None = None,
) -> uuid.UUID:
    app_id = started(db, person, Mode.direct)
    assert go(svc(factory, site or button(), script), app_id) == "submit_unknown"
    return app_id


def said(db: Session, app_id: uuid.UUID) -> list[tuple[str, dict[str, Any]]]:
    return [(e.kind, e.data) for e in events(db, app_id)]


# --- the case, from what the run recorded --------------------------------------------------------


@pytest.mark.parametrize(
    ("site", "script", "code", "expected"),
    [
        ("button", clicks("e2", sent="no", why=WHY), "no_confirmation", SAID),
        ("button", clicks("e2", sent="yes", why="I clicked Apply."), "no_confirmation", MAY),
        ("button", clicks("e2", sent="unsure", why=WHY), "no_confirmation", MAY),
        ("wall", clicks("e2", ask="account"), applier.PERSON_LATE, WAITED),
        ("wall", clicks("e2", ask="signin"), applier.PERSON_LATE, WAITED),
        ("wall", clicks("e2", ask="code"), applier.PERSON_LATE, MAY),
        ("wall", clicks("e2", ask="other"), applier.PERSON_LATE, MAY),
        ("button", clicks("e2", crash=True), "interrupted", MAY),
        ("button", clicks(sent="yes", why="I clicked Send."), "send_clicked", MAY),
        ("button", clicks(sent="unsure", why=WHY), "send_unsure", MAY),
    ],
    ids=[
        "said_no",
        "said_yes",
        "unsure",
        "account",
        "signin",
        "code",
        "other",
        "crash",
        "yes_before_the_arm",
        "unsure_before_the_arm",
    ],
)
def test_the_case_is_the_run_s_own_record(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    site: str,
    script: Any,
    code: str,
    expected: str,
) -> None:
    board = (
        button()
        if site == "button"
        else Board(APPLY_TO_WALL, goes={"e2": WALL}, marked=frozenset({"e2", "e5"}))
    )
    app_id = unknown(db, factory, person_a, script, board)
    assert application(db, app_id).error_code == code
    assert case(db, app_id) == expected


FORM = "https://careers.example.com/jobs/42/apply"
SIGN_IN = "https://careers.example.com/jobs/42/sign-in"
FORM_THEN_SIGN_IN = {
    FORM: '- heading "Apply: Applied AI Engineer" [level=1]\n'
    '- textbox "Email" [ref=e3]\n- radio "I may work in this country" [ref=e4]\n'
    '- button "Submit application" [ref=e7]',
    SIGN_IN: '- heading "Sign in to finish your application" [level=1]\n'
    '- textbox "Email" [ref=e8]\n- button "Sign in" [ref=e9]',
}
TYPED = ("browser_type", {"ref": "e3", "text": "e2e-alex@example.org"})


def form_site() -> Board:
    """An employer's form whose own Submit (marked) sends it, then a sign in page."""
    marked = frozenset({"e7", "e9"})
    return Board(FORM_THEN_SIGN_IN, goes={"e7": SIGN_IN}, marked=marked, sends=frozenset({"e7"}))


def before_the_wall(*acts: tuple[str, dict[str, Any]]) -> Any:
    """The scripted agent: opens the form, makes `acts`, clicks the form's Submit, then asks the
    person to sign in; nobody comes."""

    async def agent(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        await session.snapshot()
        for name, args in acts:
            await session.interact(name, args)
        await session.snapshot()
        if session.role_refusal():
            # A50: the aggregator's Apply led to the employer's form on another host.
            session.role_check("Applied AI Engineer")
        await session.interact("browser_click", {"ref": "e7"})
        await session.ask_person("signin", "Sign in on careers.example.com, then give it back.")
        return applier.Ran(10, 2)

    return agent


@pytest.mark.parametrize(
    ("acts", "filled", "expected"),
    [
        ((), 0, WAITED),  # the shape of an Apply button, then a wall: the code cannot tell
        ((TYPED,), 1, MAY),
        ((TYPED, TYPED), 2, MAY),
        ((("browser_press_key", {"key": "a"}),), 1, MAY),
        ((("browser_click", {"ref": "e4"}),), 1, MAY),
        ((("browser_file_upload", {"paths": ["cv.pdf"]}),), 1, MAY),
    ],
    ids=["nothing", "typed", "typed_twice", "key", "chose", "uploaded"],
)
def test_a_wall_met_after_the_run_put_something_in_a_form_keeps_the_doubt(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    acts: tuple[tuple[str, dict[str, Any]], ...],
    filled: int,
    expected: str,
) -> None:
    site = form_site()
    app_id = unknown(db, factory, person_a, before_the_wall(*acts), site)
    assert application(db, app_id).error_code == applier.PERSON_LATE
    assert site.received == [FORM]
    [asked] = [data for kind, data in said(db, app_id) if kind == "agent_asked"]
    assert asked == {"kind": "signin", "filled": filled}
    assert case(db, app_id) == expected


class TakenOver(Board):
    """The person used the browser before the agent's first scroll: browserd answers that act
    `person_used` (A23), whatever the person did there."""

    taken = False

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if name == "browser_scroll" and not self.taken:
            self.taken = True
            return {"ok": False, "error": "person_used", "message": "The person used it."}
        return super().act(name, args, capability)


def test_a_wall_after_the_person_used_the_browser_keeps_the_doubt(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The run itself typed nothing, but the person had the browser meanwhile: the form may
    hold their answers, so the ask counts it."""
    marked = frozenset({"e7", "e9"})
    site = TakenOver(FORM_THEN_SIGN_IN, goes={"e7": SIGN_IN}, marked=marked, sends=marked & {"e7"})
    scroll = ("browser_scroll", {"direction": "down"})
    app_id = unknown(db, factory, person_a, before_the_wall(scroll), site)
    [asked] = [data for kind, data in said(db, app_id) if kind == "agent_asked"]
    assert asked == {"kind": "signin", "filled": 1}
    assert case(db, app_id) == MAY


def the_one_click_is_refused(
    db: Session, factory: sessionmaker[Session], person: Person, api_app: FastAPI, app_id: uuid.UUID
) -> None:
    """The page reads `may_have_sent` for the run, and its one click answers 409
    `not_nothing_sent` with the state, the end code and the events as they were."""
    _password(factory, person)
    before = said(db, app_id)
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token = api.login_token(person.email)
        page = api.get(f"/api/applications/{app_id}", token=token).json()
        assert (page["send_case"], page["send_case_arm"]) == (MAY, arm(db, app_id))
        refused = api.post(
            f"/api/applications/{app_id}/not-sent-retry",
            token=token,
            json={"send_case_arm": page["send_case_arm"]},
        )
        assert (refused.status_code, refused.json()["code"]) == (409, "not_nothing_sent")
    db.expire_all()
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, applier.PERSON_LATE)
    assert said(db, app_id) == before


def test_a_form_sent_before_a_sign_in_page_is_refused_the_one_click(
    db: Session, factory: sessionmaker[Session], person_a: Person, api_app: FastAPI
) -> None:
    """The agent typed the e-mail and clicked the form's own Submit, which the site received,
    then met a sign in page nobody came to: the same events as an Apply button then a wall, but
    for the count. The case is the doubt, and the one click moves nothing."""
    app_id = unknown(db, factory, person_a, before_the_wall(TYPED), form_site())
    the_one_click_is_refused(db, factory, person_a, api_app, app_id)


FILLED_BY_THE_SITE = {
    OFFER: APPLY_TO_WALL[OFFER],
    FORM: '- heading "Apply: Applied AI Engineer" [level=1]\n'
    '- textbox "Email" [ref=e3]: e2e-alex@example.org\n'
    '- button "Submit application" [ref=e7]',
    SIGN_IN: FORM_THEN_SIGN_IN[SIGN_IN],
}


class SubmitRefused(Board):
    """browserd refuses the act on the form's Submit even with the capability."""

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if args.get("ref") == "e7" and capability is not None:
            self.calls.append((name, True))
            return {"ok": False, "error": "stale_ref", "message": "The element is gone."}
        return super().act(name, args, capability)


@pytest.mark.parametrize("refused", [False, True], ids=["sent", "refused"])
def test_a_second_send_after_the_arm_is_counted_and_refused_the_one_click(
    db: Session, factory: sessionmaker[Session], person_a: Person, api_app: FastAPI, refused: bool
) -> None:
    """The posting's Apply (marked) is the arm and opens a form the site filled from the
    person's session; its own Submit (marked) goes with the capability, nothing typed, then a
    sign in page nobody comes to. The arm was not the run's one act on a send control, so the
    ask counts the second, whatever browserd answered it, and the case is the doubt."""
    board = SubmitRefused if refused else Board
    marked = frozenset({"e2", "e7", "e9"})
    site = board(FILLED_BY_THE_SITE, goes={"e2": FORM, "e7": SIGN_IN}, marked=marked,
                 sends=frozenset({"e7"}))  # fmt: skip
    apply = ("browser_click", {"ref": "e2"})
    app_id = unknown(db, factory, person_a, before_the_wall(apply), site)
    assert (site.received, site.sent_with_the_capability()) == ([] if refused else [FORM], 2)
    [asked] = [data for kind, data in said(db, app_id) if kind == "agent_asked"]
    assert asked == {"kind": "signin", "filled": 1}
    the_one_click_is_refused(db, factory, person_a, api_app, app_id)


class GaveBackBeforeTheAsk(Board):
    """The person took over after the run's last tool call, sent the form the site filled and
    gave back: browserd tells it to the ask's begin (`person_used`), or says nothing (None, an
    older browserd)."""

    def __init__(self, told: bool | None) -> None:
        marked = frozenset({"e2", "e7", "e9"})
        super().__init__(FILLED_BY_THE_SITE, goes={"e2": FORM, "e7": SIGN_IN}, marked=marked)
        self.told = told

    async def ask_begin(
        self, left_s: int, ask: str = "", code: bool = False
    ) -> tuple[str, bool | None]:
        host, _ = await super().ask_begin(left_s, ask, code)
        if self.told is not False:
            self.received.append(self.page)
            self.page = SIGN_IN
        return host, self.told


@pytest.mark.parametrize(
    ("told", "filled", "expected"),
    [(True, 1, MAY), (None, 1, MAY), (False, 0, WAITED)],
    ids=["used", "untold", "not_used"],
)
def test_a_take_over_given_back_before_the_ask_keeps_the_doubt(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    told: bool | None,
    filled: int,
    expected: str,
) -> None:
    """The run's only act on a send control is its arm (the posting's Apply), and it typed
    nothing; the person's use of the browser before the ask still counts. Without it, this is
    the declared case of an Apply button then a wall."""
    site = GaveBackBeforeTheAsk(told)
    app_id = unknown(db, factory, person_a, clicks("e2", ask="signin"), site)
    assert application(db, app_id).error_code == applier.PERSON_LATE
    assert site.sent_with_the_capability() == 1
    [asked] = [data for kind, data in said(db, app_id) if kind == "agent_asked"]
    assert asked == {"kind": "signin", "filled": filled}
    assert case(db, app_id) == expected


class BeginAnswers:
    """browserd's answer to an ask's begin, and the api's lease store around it."""

    def __init__(self, answer: dict[str, Any]) -> None:
        self.answer = answer

    async def holds(self, user_id: str, lease_id: str) -> bool:
        return True

    async def wait_person(self, *args: Any) -> None:
        return None

    async def agent_ask(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self.answer


@pytest.mark.parametrize(
    ("said_used", "told"),
    [(True, True), (False, False), (None, None), ("yes", None), (1, None), ("missing", None)],
)
def test_the_ask_s_begin_reads_browserd_s_word_on_a_take_over(said_used: Any, told: Any) -> None:
    """`person_used` true or false as browserd says it; anything else, or nothing (an older
    browserd), is None, which the ask counts as a use."""
    lease = {"state": "waiting_person", "wait_reason": "ask_person", "wait_host": "example.com"}
    answer = {"lease": lease} | ({} if said_used == "missing" else {"person_used": said_used})
    fake = BeginAnswers(answer)
    tools = LeaseTools(fake, fake, "user-1", "lease-1", "token")  # type: ignore[arg-type]
    assert asyncio.run(tools.ask_begin(60, ask="a" * 16)) == ("example.com", told)


def test_no_recorded_report_is_the_second_case(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """A worker killed after the arm writes no report; an older row has no events at all."""
    app_id = started(db, person_a, Mode.direct)
    with factory() as s:
        assert run.begin(s, app_id, AT, applier.PURPOSE)
        s.commit()
    with factory() as s:
        assert applier.arm(s, app_id, AT)
        s.commit()
    with factory() as s:
        for reset in (applier.reset_interrupted, run.reset_interrupted, submit.reset_interrupted):
            reset(s, AT)
            s.commit()
    assert (application(db, app_id).state, case(db, app_id)) == (State.submit_unknown, MAY)
    db.execute(sa.update(Application).where(Application.id == app_id).values(state=State.failed))
    db.commit()
    older = started(db, person_a, Mode.direct)
    db.execute(
        sa.update(Application)
        .where(Application.id == older)
        .values(state=State.submit_unknown, error_code="no_confirmation", submitted_at=AT)
    )
    db.commit()
    assert case(db, older) == MAY


def test_an_earlier_run_s_report_never_speaks_for_a_later_run(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The first run said no; after Try again a second run is killed after its own arm: no
    report of its own, so the second case."""
    app_id = unknown(db, factory, person_a, clicks("e2", sent="no", why=WHY))
    assert case(db, app_id) == SAID
    with factory() as s:
        gate.retry(s, person_a.user_id, app_id, AT)
        s.commit()
    with factory() as s:
        assert run.begin(s, app_id, AT, applier.PURPOSE)
        s.commit()
    with factory() as s:
        assert applier.arm(s, app_id, AT)
        s.commit()
    with factory() as s:
        for reset in (applier.reset_interrupted, run.reset_interrupted, submit.reset_interrupted):
            reset(s, AT)
            s.commit()
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, "interrupted")
    assert case(db, app_id) == MAY


def ev(name: str, /, **data: Any) -> tuple[str, dict[str, Any]]:
    return name, data


ARM, RETRY = ev("agent_submit"), ev("retry", previous="submit_unknown")
NO = ev("agent_done", outcome="failed", code=None, sent="no")
LATE = [
    ev("agent_asked", kind="account", filled=0),
    ev("person_late"),
    ev("agent_done", outcome=None, code="person_late", sent=None),
]


def wall(kind: object = "signin", **data: Any) -> list[tuple[str, dict[str, Any]]]:
    """The run's one ask after its arm, nobody came: `filled` 0 unless `data` says else."""
    return [ARM, ev("agent_asked", kind=kind, **({"filled": 0} | data)), ev("person_late")]


@pytest.mark.parametrize(
    ("values", "read", "expected"),
    [
        ({}, [ARM, NO], SAID),
        ({"state": State.submitted}, [ARM, NO], None),
        ({"state": State.failed}, [ARM, NO], None),
        ({"mode": Mode.review}, [ARM, NO], MAY),
        ({"mode": Mode.full_auto}, [ARM, NO], MAY),
        ({"ats": "email"}, [ARM, NO], MAY),
        ({"dry_run": True}, [ARM, NO], MAY),
        ({}, [NO], MAY),  # no arm: no run that passed it
        ({}, [NO, ARM], MAY),  # the report came before this run's arm
        ({}, [ARM, NO, RETRY], MAY),
        ({}, [ARM, NO, RETRY, ARM], MAY),
        ({}, [ARM, ev("agent_done", outcome=None, code=None, sent="no")], MAY),
        ({}, [ARM, ev("agent_done", outcome="posting_closed", sent="no")], SAID),
        ({}, [ARM, ev("agent_done", outcome="failed", sent="No")], MAY),
        ({}, [ARM, ev("agent_done", outcome="failed", sent=None)], MAY),
        ({}, [ARM, ev("agent_done", outcome="failed")], MAY),
        ({}, [ARM, NO, ev("agent_done", outcome="failed", sent="yes")], MAY),
        ({"error_code": "interrupted"}, [ARM, NO], MAY),
        ({"error_code": "cancelled_by_person"}, [ARM, NO], MAY),
        ({"error_code": "paused"}, [ARM, NO], MAY),
        ({"error_code": "send_clicked"}, [ARM, NO], MAY),
        ({"error_code": None}, [ARM, NO], MAY),
        ({"error_code": "person_late"}, [ARM, *LATE], WAITED),
        ({"error_code": "person_late"}, wall("signin"), WAITED),
        ({"error_code": "person_late"}, wall("account"), WAITED),
        # A send after the arm, a form filled or the person's use before the ask: it may have left.
        ({"error_code": "person_late"}, wall("signin", filled=1), MAY),
        ({"error_code": "person_late"}, wall("account", filled=7), MAY),
        # Asked before the count was recorded (an older row), or a count that is not 0.
        ({"error_code": "person_late"}, [ARM, ev("agent_asked", kind="signin"), LATE[1]], MAY),
        ({"error_code": "person_late"}, wall("signin", filled=None), MAY),
        ({"error_code": "person_late"}, wall("signin", filled=False), MAY),
        ({"error_code": "person_late"}, wall("signin", filled="0"), MAY),
        ({"error_code": "person_late"}, wall("signin", filled=0.0), MAY),
        ({"error_code": "person_late"}, wall("code"), MAY),
        ({"error_code": "person_late"}, wall("captcha"), MAY),
        ({"error_code": "person_late"}, wall("confirmation_link"), MAY),
        ({"error_code": "person_late"}, wall("other"), MAY),
        ({"error_code": "person_late"}, wall("Account"), MAY),
        ({"error_code": "person_late"}, wall(None), MAY),
        # The wall came before the arm: the arm's own run never asked.
        (
            {"error_code": "person_late"},
            [ev("agent_asked", kind="account", filled=0), ev("person_late"), ARM],
            MAY,
        ),
        # Answered once, the run went on: the agent may have filled and sent since.
        (
            {"error_code": "person_late"},
            [
                ARM,
                ev("agent_asked", kind="account", filled=0),
                ev("agent_goes_on", how="answer"),
                ev("agent_asked", kind="account", filled=0),
                ev("person_late"),
            ],
            MAY,
        ),
        (
            {"error_code": "person_late"},
            [
                ARM,
                ev("agent_asked", kind="signin", filled=0),
                ev("agent_asked", kind="account", filled=0),
                ev("person_late"),
            ],
            MAY,
        ),
        ({"error_code": "person_late"}, [ARM, ev("agent_asked", kind="account", filled=0)], MAY),
        ({"error_code": "person_late"}, [ARM, *LATE, RETRY], MAY),
        ({"error_code": "person_late"}, [ARM, NO], MAY),
        ({"error_code": "no_confirmation"}, [ARM, *LATE], MAY),
        ({}, [], MAY),
    ],
)
def test_the_rule_of_the_case(values: dict[str, Any], read: list[Any], expected: str) -> None:
    fields = {
        "state": State.submit_unknown,
        "mode": Mode.direct,
        "ats": "greenhouse",
        "dry_run": False,
        "error_code": "no_confirmation",
        **values,
    }
    assert send_doubt.decide(Application(**fields), read) == expected


# --- the one click: Try again's own path ---------------------------------------------------------


def test_the_one_click_ends_as_try_again_by_hand_and_the_next_run_looks_first(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    person_b: Person,
    api_app: FastAPI,
) -> None:
    """Two people, the same run on a site whose Apply button sends: A clicks "It was not sent,
    try again", B clicks Try again by hand. Same state, same events; A's next run reads
    `earlier_send`, finds the site's notice and sends nothing more."""
    _password(factory, person_a, person_b)
    sites = {person_a.user_id: button(sends=True), person_b.user_id: button(sends=True)}
    ids = {}
    for person in (person_a, person_b):
        ids[person.user_id] = unknown(
            db, factory, person, clicks("e2", sent="no", why=WHY), sites[person.user_id]
        )
        assert case(db, ids[person.user_id]) == SAID
    a, b = ids[person_a.user_id], ids[person_b.user_id]
    before = {app_id: len(events(db, app_id)) for app_id in (a, b)}
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token_a, token_b = api.login_token(person_a.email), api.login_token(person_b.email)
        page = api.get(f"/api/applications/{a}", token=token_a).json()
        assert (page["send_case"], page["send_case_arm"]) == (SAID, arm(db, a))
        queue = api.get("/api/apply/queue", token=token_a).json()["items"]
        assert [(i["id"], i["send_case"], i["send_case_arm"]) for i in queue] == [
            (str(a), SAID, arm(db, a))
        ]
        one_click = api.post(
            f"/api/applications/{a}/not-sent-retry",
            token=token_a,
            json={"send_case_arm": page["send_case_arm"]},
        )
        by_hand = api.post(f"/api/applications/{b}/retry", token=token_b)
        assert (one_click.status_code, by_hand.status_code) == (200, 200)
        after = api.get(f"/api/applications/{a}", token=token_a).json()
        assert (after["send_case"], after["send_case_arm"]) == (None, None)
    shown = ("state", "mode", "needs", "error_code", "attempt", "submitted_at")
    assert {k: v for k, v in one_click.json().items() if k in shown} == {
        k: v for k, v in by_hand.json().items() if k in shown
    }
    found = application(db, a)
    assert (found.state, found.mode) == (State.queued, Mode.direct)
    assert (
        said(db, a)[before[a] :]
        == said(db, b)[before[b] :]
        == [("retry", {"previous": "submit_unknown"})]
    )
    again = clicks("e2")
    assert go(svc(factory, sites[person_a.user_id], again), a) == "submitted"
    assert again.brief["earlier_send"] is True
    assert sites[person_a.user_id].received == [OFFER]
    assert sites[person_a.user_id].sent_with_the_capability() == 1


def test_the_one_click_on_a_wait_at_an_account_wall_tries_again(
    db: Session, factory: sessionmaker[Session], person_a: Person, api_app: FastAPI
) -> None:
    _password(factory, person_a)
    site = Board(APPLY_TO_WALL, goes={"e2": WALL}, marked=frozenset({"e2", "e5"}))
    app_id = unknown(db, factory, person_a, clicks("e2", ask="account"), site)
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token = api.login_token(person_a.email)
        answer = api.post(
            f"/api/applications/{app_id}/not-sent-retry",
            token=token,
            json={"send_case_arm": arm(db, app_id)},
        )
        assert (answer.status_code, answer.json()["state"]) == (200, "queued")
    again = clicks("e2", ask="account")
    go(
        svc(factory, Board(APPLY_TO_WALL, goes={"e2": WALL}, marked=frozenset({"e2"})), again),
        app_id,
    )
    assert again.brief["earlier_send"] is True
    assert again.brief["your_earlier_asks"][0]["end"] == applier.PERSON_LATE


def test_the_one_click_refuses_what_the_two_clicks_refuse(
    db: Session,
    factory: sessionmaker[Session],
    person_a: Person,
    person_b: Person,
    api_app: FastAPI,
) -> None:
    _password(factory, person_a, person_b)
    maybe = unknown(db, factory, person_a, clicks("e2", sent="yes", why="I clicked Apply."))
    assert case(db, maybe) == MAY
    path, shown = f"/api/applications/{maybe}/not-sent-retry", {"send_case_arm": arm(db, maybe)}
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token, token_b = api.login_token(person_a.email), api.login_token(person_b.email)
        assert api.post(path, token=token_b, json=shown).status_code == 404
        assert (
            api.post(
                "/api/applications/not-an-id/not-sent-retry", token=token, json=shown
            ).status_code
            == 404
        )
        # Without the run the page showed, nothing is read.
        assert api.post(path, token=token).status_code == 422
        # The second case keeps both actions: the one click is refused, nothing moves.
        refused = api.post(path, token=token, json=shown)
        assert (refused.status_code, refused.json()["code"]) == (409, "not_nothing_sent")
        assert refused.json()["detail"] == send_doubt.SENTENCES["not_nothing_sent"]
        assert application(db, maybe).state is State.submit_unknown
        assert api.post(f"/api/applications/{maybe}/not-sent", token=token).status_code == 200
        # Ended: as the not sent route, the one click finds nothing to clear.
        ended = api.post(path, token=token, json=shown)
        assert (ended.status_code, ended.json()["code"]) == (409, "not_unknown")
        assert application(db, maybe).state is State.cancelled
        # Why the not sent route cannot come first: Try again refuses what it ended.
        after = api.post(f"/api/applications/{maybe}/retry", token=token)
        assert (after.status_code, after.json()["code"]) == (409, "not_retryable")

        app_id = unknown(db, factory, person_a, clicks("e2", sent="no", why=WHY))
        path, shown = (
            f"/api/applications/{app_id}/not-sent-retry",
            {"send_case_arm": arm(db, app_id)},
        )
        # A duplicate a new Apply would meet: the posting closed meanwhile.
        db.execute(
            sa.update(Job).where(Job.id == person_a.posting_id).values(status=JobStatus.closed)
        )
        db.commit()
        closed = api.post(path, token=token, json=shown)
        assert (closed.status_code, closed.json()["code"]) == (409, "posting_closed")
        assert closed.json()["detail"] == gate.SENTENCES["posting_closed"]
        found = application(db, app_id)
        assert (found.state, found.error_code) == (State.submit_unknown, "no_confirmation")
        assert [k for k, _ in said(db, app_id)].count("retry") == 0
        db.execute(
            sa.update(Job).where(Job.id == person_a.posting_id).values(status=JobStatus.found)
        )
        db.commit()
        assert api.post(path, token=token, json=shown).status_code == 200
        # Done once: a second click finds it queued, as Try again's second click does.
        twice = api.post(path, token=token, json=shown)
        by_hand = api.post(f"/api/applications/{app_id}/retry", token=token)
        assert (twice.status_code, twice.json()["code"]) == (409, "not_unknown")
        assert (by_hand.status_code, by_hand.json()["code"]) == (409, "not_retryable")
    assert [k for k, _ in said(db, app_id)].count("retry") == 1


def test_the_run_after_the_one_click_meets_every_guard_of_a_run(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The emergency stop on at the next run ends it before the lease, nothing sent, as after
    Try again by hand; a run already done after the click is never run again."""
    site = button(sends=True)
    app_id = unknown(db, factory, person_a, clicks("e2", sent="no", why=WHY), site)
    with factory() as s:
        send_doubt.not_sent_retry(s, person_a.user_id, app_id, arm(db, app_id), AT)
        s.commit()
    stopped = svc(factory, site, clicks("e2"))
    stopped.stop = Stop("submit_disabled")
    assert go(stopped, app_id) == "blocked"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.blocked, "submit_disabled")
    assert site.received == [OFFER]
    assert site.sent_with_the_capability() == 1


def test_the_one_click_acts_only_on_the_run_the_page_showed(
    db: Session, factory: sessionmaker[Session], person_a: Person, api_app: FastAPI
) -> None:
    """The page read the first run; a Try again by hand ran a second one, which says nothing
    was sent too. The page's one click names the first run: refused, nothing moves, until the
    page reads the second."""
    _password(factory, person_a)
    app_id = unknown(db, factory, person_a, clicks("e2", sent="no", why=WHY))
    first = arm(db, app_id)
    with factory() as s:
        gate.retry(s, person_a.user_id, app_id, AT)
        s.commit()
    assert go(svc(factory, button(), clicks("e2", sent="no", why=WHY)), app_id) == (
        "submit_unknown"
    )
    assert case(db, app_id) == SAID
    second = arm(db, app_id)
    assert second > first
    path = f"/api/applications/{app_id}/not-sent-retry"
    with TestClient(api_app, follow_redirects=False) as client:
        api = Api(client)
        token = api.login_token(person_a.email)
        stale = api.post(path, token=token, json={"send_case_arm": first})
        assert (stale.status_code, stale.json()["code"]) == (409, "case_changed")
        assert stale.json()["detail"] == send_doubt.SENTENCES["case_changed"]
        assert application(db, app_id).state is State.submit_unknown
        assert [kind for kind, _ in said(db, app_id)].count("retry") == 1
        assert api.get(f"/api/applications/{app_id}", token=token).json()["send_case_arm"] == (
            second
        )
        assert api.post(path, token=token, json={"send_case_arm": second}).status_code == 200
    assert [kind for kind, _ in said(db, app_id)].count("retry") == 2


@pytest.mark.parametrize(
    ("other", "refused"),
    [("one_click", "not_unknown"), ("by_hand", "not_retryable")],
    ids=["two_one_clicks", "one_click_and_try_again"],
)
def test_two_clicks_at_once_give_one_retry_and_one_run(
    db: Session,
    factory: sessionmaker[Session],
    engine: sa.Engine,
    person_a: Person,
    other: str,
    refused: str,
) -> None:
    """The first click holds the gate's locks, uncommitted; the other waits on them (Postgres
    says so), then reads the application again under them and finds it `queued`."""
    site = button(sends=True)
    app_id = unknown(db, factory, person_a, clicks("e2", sent="no", why=WHY), site)
    shown = arm(db, app_id)
    db.rollback()

    def click() -> Application:
        with factory() as s:
            if other == "one_click":
                found = send_doubt.not_sent_retry(s, person_a.user_id, app_id, shown, AT)
            else:
                found = gate.retry(s, person_a.user_id, app_id, AT)
            s.commit()
            return found

    outcome: dict[str, Any] = {}
    with factory() as first:
        send_doubt.not_sent_retry(first, person_a.user_id, app_id, shown, AT)
        thread = in_thread(click, outcome)
        wait_until_blocked(engine, [thread], 1)
        assert thread.is_alive()  # it waits on the first click's locks
        first.commit()
    thread.join()
    error = outcome.get("error")
    assert isinstance(error, gate.RefusedError), outcome
    assert error.code == refused
    assert [kind for kind, _ in said(db, app_id)].count("retry") == 1
    assert application(db, app_id).state is State.queued
    assert go(svc(factory, site, clicks("e2")), app_id) == "submitted"
    assert go(svc(factory, site, clicks("e2")), app_id) == "not_queued"
    assert site.received == [OFFER]
    assert site.sent_with_the_capability() == 1
