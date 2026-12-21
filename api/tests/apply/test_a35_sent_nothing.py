"""One click Apply's arm that sent nothing is not a possible send (A35, issue #958), on a real
Postgres. The arm (`applier.arm`) stays where it is: `submitting` and `agent_submit` are committed
before browserd lets the first act on an element it marks as a submit through with the
capability, so a crash or a stop under the run ends maybe sent as before. What changes is the end
of a run whose agent reported that it sent nothing: browserd says, on that act's answer and on a
read at the run's end, whether the lease sent anything since the act (`sent`: a form submitted,
a request other than GET, HEAD or OPTIONS from any tab of the lease, or a request or a tab it
could not read). Nothing sent, the run ends as a run that never armed (`failed` with its report,
or `posting_closed`); anything else stays `submit_unknown`. The fake board answers as browserd's
`apply_agent` lease does since A35 (A27's Board, with `sent`). Also the plain name rule the api
shares with browserd (A34's table, row 14), compared on every character."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier
from app.apply.models import Mode, State
from app.browser.client import BrowserError
from tests.apply.conftest import Person
from tests.apply.test_a5_run import application, started
from tests.apply.test_a27_unknown_only_after_the_click import BUTTON, OFFER, Board, clicks, go, svc
from tests.apply.test_a34_not_sent_at_a_wall import NAMES_A_STEP, NAMES_OTHERWISE

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "browser"))
try:  # browserd's plain name rule, which the api's copies
    from browserd import detect
except ImportError:  # the repository root is not mounted here
    detect = None  # type: ignore[assignment]

EMPLOYER = "https://careers.example-turbines.test/jobs/42/apply"
# The aggregator's Apply (a button, a submit to browserd's rule) opens the employer's form; e3 is
# that form's send.
OPENS = {
    **BUTTON,
    EMPLOYER: '- heading "Robot arm engineer: your application" [level=1]\n'
    '- textbox "Full name" [ref=e4]\n- button "Send my application" [ref=e3]',
}
WHY = "The employer's form asks for an account I cannot make. I sent nothing."
ACTS = frozenset({"browser_click", "browser_type", "browser_press_key", "browser_evaluate"})


class Watched(Board):
    """A27's board as browserd answers since A35: from the first act with the capability every
    answer says whether the lease sent anything since (`sent`); a click on a ref in `sends` is a
    send. `says` False is an older browserd, which says nothing; `later` a send the page makes
    after the act, seen by the read at the run's end; `unread` that read failing."""

    def __init__(self, *, says: bool = True, later: bool = False, unread: bool = False,
                 **kwargs: Any) -> None:  # fmt: skip
        super().__init__(OPENS, goes={"e2": EMPLOYER}, marked=frozenset({"e2", "e3"}), **kwargs)
        self.says, self.later, self.unread = says, later, unread
        self.watching = self.lease_sent = False
        self.reads = 0

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if name == "browser_tabs":
            self.reads += 1
            if self.unread:
                raise BrowserError("ended")
            self.lease_sent = self.lease_sent or self.later
        if capability is not None and name in ACTS:
            self.watching = True
        result = super().act(name, args, capability)
        if name == "browser_click" and args.get("ref") in self.sends:
            self.lease_sent = True
        return {**result, "sent": self.lease_sent} if self.watching and self.says else result


def ended(db: Session, app_id: uuid.UUID) -> tuple[State, str | None]:
    found = application(db, app_id)
    return found.state, found.error_code


def kinds(db: Session, app_id: uuid.UUID) -> list[str]:
    from tests.apply.test_a5_run import events

    return [e.kind for e in events(db, app_id)]


# A34's table, the rows of A35 (tasks/apply/todo.md): One click Apply's arm.
def test_the_apply_that_only_opens_the_employers_page_ends_failed(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """Row 16: the posting's Apply opened the employer's page and nothing was sent; the agent's
    failed with `sent` no ends `failed` with its report, as a run that never armed."""
    app_id = started(db, person_a, Mode.direct)
    site = Watched()
    assert go(svc(factory, site, clicks("e2", why=WHY)), app_id) == State.failed.value
    found = application(db, app_id)
    assert (found.state, found.error_code, found.submitted_at) == (
        State.failed,
        "agent_failed",
        None,
    )
    seen = kinds(db, app_id)
    assert seen.index("agent_submit") < seen.index(applier.SENT_NOTHING_EVENT)
    assert (site.received, site.sent_with_the_capability(), site.reads) == ([], 1, 1)
    assert applier._sent(db, found) is None
    assert not applier.ran_agent(db, found)


def test_a_closed_posting_after_an_apply_that_sent_nothing_ends_posting_closed(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """Row 17."""
    app_id = started(db, person_a, Mode.direct)

    async def closed(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(OFFER)
        await session.snapshot()
        await session.interact("browser_click", {"ref": "e2"})
        session.finish("posting_closed", "The employer's page says the job is filled.", "",
                       sent="no")  # fmt: skip
        return applier.Ran(10, 2)

    assert go(svc(factory, Watched(), closed), app_id) == State.posting_closed.value
    assert ended(db, app_id) == (State.posting_closed, "posting_closed")


@pytest.mark.parametrize(
    "case",
    ["sends", "second_act_sends", "later", "older_browserd", "read_fails", "said_yes",
     "said_unsure", "no_report"],
)  # fmt: skip
def test_anything_else_after_the_arm_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, case: str
) -> None:
    """Rows 18 to 22: the Apply sent (a one click apply with a saved profile), or the employer's
    form sent after it; a send the page made after the act, seen by the read at the end; a
    browserd that does not say, or a read at the end that fails; the agent's word of a send; no
    report (a run cut short)."""
    app_id = started(db, person_a, Mode.direct)
    site = Watched(
        sends=frozenset({"e2"}) if case == "sends" else frozenset({"e3"}),
        later=case == "later", says=case != "older_browserd", unread=case == "read_fails",
    )  # fmt: skip
    refs = ("e2", "e3") if case == "second_act_sends" else ("e2",)
    said = {"said_yes": "yes", "said_unsure": "unsure"}.get(case, "no")
    agent = clicks(*refs, why=WHY, sent=said)
    if case == "no_report":

        async def cut(session: applier.ApplySession, message: str) -> applier.Ran:
            # The posting's own address (the board opens OFFER whatever it is given): a page of
            # another site the agent opens itself would need its role checked first (A50).
            await session.navigate(json.loads(message)["posting"]["url"])
            await session.snapshot()
            await session.interact("browser_click", {"ref": "e2"})
            return applier.Ran(10, 2, stopped="time_limit")

        agent = cut
    assert go(svc(factory, site, agent), app_id) == State.submit_unknown.value
    assert application(db, app_id).state is State.submit_unknown
    assert applier.SENT_NOTHING_EVENT not in kinds(db, app_id)
    assert applier._sent(db, application(db, app_id)) is not None


def test_a_run_that_never_armed_reads_nothing_more(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The read at the end follows an arm only: a run that never armed makes none."""
    app_id = started(db, person_a, Mode.direct)
    site = Watched()
    assert go(svc(factory, site, clicks(why=WHY)), app_id) == State.failed.value
    assert site.reads == 0


@pytest.mark.parametrize("armed", [True, False])
def test_the_rule_needs_its_every_part(armed: bool) -> None:
    session = applier.ApplySession(tools=None, capability="c", stop=None, arm=None)  # type: ignore[arg-type]
    session.armed, session.nothing_sent, session.sent = armed, True, "no"
    assert applier.sent_nothing(session, "failed") is armed
    assert not applier.sent_nothing(session, "submitted")
    assert not applier.sent_nothing(session, None)
    session.sent_seen = True
    assert not applier.sent_nothing(session, "failed")
    session.sent_seen, session.question = False, {"label": "Why"}
    assert not applier.sent_nothing(session, "failed")
    session.question, session.review = None, True
    assert not applier.sent_nothing(session, "failed")


# Row 14 of A34's table, A35: the plain name rule, one rule in two places.
@pytest.mark.parametrize("name", NAMES_OTHERWISE)
def test_the_names_that_are_not_a_step_are_not_plain_or_not_a_step(name: str) -> None:
    assert not applier.names_a_step(name)


HIDDEN = [
    "Nextᷤͤᷠͩ", "Nextͣ", "Continueͯ", "Next⃝", "Next⃤",
    "Next⃥", "Next҉", "Next️", "Next\U000e0073\U000e0065\U000e006e\U000e0064",
    "́Next", "Next ́", "Next1́", "Nеxt́",
]  # fmt: skip


@pytest.mark.parametrize("name", HIDDEN)
def test_a_mark_that_is_no_accent_on_a_latin_letter_fails(name: str) -> None:
    assert not applier.plain_name(name)
    assert not applier.names_a_step(name)


@pytest.mark.parametrize("name", ["Néxt", "Continué̂", "Suivant͢"])
def test_an_accent_on_a_latin_letter_is_kept(name: str) -> None:
    assert applier.plain_name(name)


def test_the_plain_name_rule_is_browserd_s() -> None:
    """The api's copy of browserd's rule (detect.py): the same answer for every character, alone
    and after a Latin letter, and for every name of A34's tables."""
    if detect is None:
        pytest.skip("the repository root is not mounted here")
    assert applier.PLAIN_PUNCTUATION == detect.PLAIN_PUNCTUATION
    assert (applier.LATIN_MARKS, applier.TAGS) == (detect.LATIN_MARKS, detect.TAGS)
    differ = [
        hex(code)
        for code in range(sys.maxunicode + 1)
        if code < 0xD800 or code > 0xDFFF
        if applier.plain_character(chr(code)) != detect.plain_character(chr(code))
        or applier.plain_name("e" + chr(code)) != detect.plain_name("e" + chr(code))
    ]
    assert differ == []
    for name in (*NAMES_A_STEP, *NAMES_OTHERWISE, *HIDDEN):
        assert applier.plain_name(name) == detect.plain_name(name), name
