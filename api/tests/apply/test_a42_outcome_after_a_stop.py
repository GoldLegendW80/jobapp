"""The apply agent's outcome is recorded after its ask timed out or its browser was lost (apply
A42, issue #983), on a real Postgres and the fake sites of A19, A25 and A38: `apply_done` after a
stop of REPORTED_AFTER (an ask nobody answered in time, a lease that ended, browserd gone) is
recorded, its summary in the run report and its outcome and `sent` read at the run's end; a stop
the run made itself (the emergency stop, a Cancel, apply_ready, a code shown) still refuses it.
The report never sends anything: no act reaches the site after the stop. No browser, no model."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier
from app.apply.models import ApplicationAnswer, Mode, State
from tests.apply.conftest import Person
from tests.apply.test_a5_run import application, events, started
from tests.apply.test_a25_waits import SENTENCE, AskSite, go_apply, svc
from tests.apply.test_a38_lost_browser import FORM, Lost, bare, item, retries

REPORT = "The site asked for a captcha and nobody solved it, so I filled nothing more."
RECORDED = ("Recorded. Stop now.", False)


def asks_then_reports(
    outcome: str = "failed", sent: str = "no", *, after_submit: bool = False
) -> Any:
    """Fills step 1 (and clicks its Next, a submit element, when `after_submit`), asks for a
    captcha, then calls apply_done with what it saw, as the production runs did."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        await session.interact("browser_click", {"ref": "e1"})
        await session.interact("browser_type", {"ref": "e8", "text": "One month"})
        if after_submit:
            await session.interact("browser_click", {"ref": "e6"})
        go.said = await session.ask_person("captcha", SENTENCE)  # type: ignore[attr-defined]
        go.refused = await session.snapshot()  # type: ignore[attr-defined]
        go.done = session.finish(outcome, REPORT, "", sent=sent)  # type: ignore[attr-defined]
        return applier.Ran(5, 1)

    return go


def lost_then_reports(outcome: str, sent: str = "no") -> Any:
    """Opens and reads the posting, then opens the form, where the browser is lost, then calls
    apply_done."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        posting = json.loads(message)["posting"]["url"]
        await session.navigate(posting)
        await session.snapshot()
        go.said = await session.navigate(FORM)  # type: ignore[attr-defined]
        address = session.url if outcome == "submitted" else ""  # the page it read
        go.done = session.finish(outcome, REPORT, address, sent=sent)  # type: ignore[attr-defined]
        return applier.Ran(5, 1)

    return go


def summary(db: Session, app_id: uuid.UUID) -> str:
    row = db.get(ApplicationAnswer, (app_id, applier.REPORT_KEY))
    assert row is not None
    return str(row.value["summary"])


def agent_done(db: Session, app_id: uuid.UUID) -> dict[str, Any]:
    return [e.data for e in events(db, app_id) if e.kind == "agent_done"][-1]


def still(code: str) -> tuple[str, bool]:
    return f"{applier.ENDS[code]} {applier.REPORT_STILL}", True


def test_after_nobody_answered_in_time_apply_done_is_recorded(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The ask timed out (`person_late`): the report is recorded and the application keeps its
    sentence and Try again; the browser takes no call after the stop."""
    app_id = started(db, person_a, Mode.direct)
    site, script = AskSite(), asks_then_reports()
    assert go_apply(svc(factory, site, script), app_id) == State.needs_person.value
    assert script.said == still(applier.PERSON_LATE)
    assert script.refused == still(applier.PERSON_LATE)
    assert script.done == RECORDED
    found = application(db, app_id)
    assert (found.state, found.needs) == (State.needs_person, applier.ASKED)
    assert summary(db, app_id) == REPORT
    said = agent_done(db, app_id)
    assert (said["outcome"], said["code"], said["sent"]) == ("failed", applier.PERSON_LATE, "no")
    assert site.submissions == []


@pytest.mark.parametrize("sent", ["yes", "unsure"])
def test_after_nobody_answered_a_word_of_a_send_is_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, sent: str
) -> None:
    """The agent says, after its ask timed out, that a send was clicked: `submit_unknown`, never
    the `needs_person` whose Try again would not look on the site first."""
    app_id = started(db, person_a, Mode.direct)
    script = asks_then_reports(sent=sent)
    assert go_apply(svc(factory, AskSite(), script), app_id) == State.submit_unknown.value
    assert script.done == RECORDED
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, applier.SAID_SENT[sent])


def test_after_nobody_answered_a_closed_posting_keeps_the_ask(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """Declared open point: the agent read no page after its ask, so the ask's `needs_person`
    and Try again stay, with its report."""
    app_id = started(db, person_a, Mode.direct)
    script = asks_then_reports("posting_closed")
    assert go_apply(svc(factory, AskSite(), script), app_id) == State.needs_person.value
    assert script.done == RECORDED
    assert summary(db, app_id) == REPORT


def test_after_the_arm_a_late_ask_stays_maybe_sent_whatever_the_report(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """After an act on a submit element, a report of no send made after the stop keeps A19's
    end (A35's move back to filling reads only a report made before any stop)."""
    app_id = started(db, person_a, Mode.direct)
    script = asks_then_reports(after_submit=True)
    assert go_apply(svc(factory, AskSite(), script), app_id) == State.submit_unknown.value
    assert script.done == RECORDED
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, applier.PERSON_LATE)
    assert summary(db, app_id) == REPORT
    assert applier.SENT_NOTHING_EVENT not in [e.kind for e in events(db, app_id)]


def test_after_the_lease_ended_during_the_wait_apply_done_is_recorded(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)

    def lease_gone(site: AskSite) -> None:
        site.where = "ended"

    site, script = AskSite({3: lease_gone}), asks_then_reports()
    assert go_apply(svc(factory, site, script), app_id) == State.needs_person.value
    assert script.said == still("lease_ended")
    assert script.done == RECORDED
    assert summary(db, app_id) == REPORT
    said = agent_done(db, app_id)
    assert (said["outcome"], said["code"], said["sent"]) == ("failed", "lease_ended", "no")


@pytest.mark.parametrize("how", ["ended", "unavailable"])
@pytest.mark.parametrize("mode", ["direct", "review"])
def test_after_the_browser_is_gone_a_failed_report_is_recorded_and_still_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person, how: str, mode: str
) -> None:
    """A38's retry holds, now with the agent's report and outcome kept."""
    app_id = item(db, factory, person_a, mode)
    script = lost_then_reports("failed")
    assert go_apply(svc(factory, Lost(how=how), script), app_id) == State.queued.value
    code = "lease_ended" if how == "ended" else "unavailable"
    assert script.said[1] is True
    assert applier.REPORT_STILL in script.said[0]
    assert script.done == RECORDED
    assert summary(db, app_id) == REPORT
    said = agent_done(db, app_id)
    assert (said["outcome"], said["code"], said["sent"]) == ("failed", code, "no")
    assert len(retries(db, app_id)) == 1


@pytest.mark.parametrize("mode", ["direct", "review"])
def test_after_the_browser_is_gone_a_closed_posting_ends_closed_never_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person, mode: str
) -> None:
    app_id = item(db, factory, person_a, mode)
    script = lost_then_reports("posting_closed")
    assert go_apply(svc(factory, Lost(), script), app_id) == State.posting_closed.value
    assert script.done == RECORDED
    assert retries(db, app_id) == []
    assert application(db, app_id).state is State.posting_closed


@pytest.mark.parametrize("sent", ["yes", "unsure"])
def test_after_the_browser_is_gone_a_word_of_a_send_is_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, sent: str
) -> None:
    app_id = started(db, person_a, Mode.direct)
    script = lost_then_reports("failed", sent)
    assert go_apply(svc(factory, Lost(), script), app_id) == State.submit_unknown.value
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, applier.SAID_SENT[sent])
    assert retries(db, app_id) == []


def test_after_the_browser_is_gone_a_confirmation_read_before_is_submitted(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The page the agent read before the loss showed the application received: `submitted`
    with that page, never a retry that would send it again."""
    app_id = started(db, person_a, Mode.direct)
    site, script = Lost(), lost_then_reports("submitted")
    assert go_apply(svc(factory, site, script), app_id) == State.submitted.value
    assert script.done == RECORDED
    assert retries(db, app_id) == []
    assert site.submissions == []


def test_a_confirmation_never_read_is_refused_after_a_stop_too() -> None:
    session = bare()
    said = session.finish("submitted", REPORT, "https://jobs.example.org/thanks")
    assert said[1] is True
    assert session.done is None


@pytest.mark.parametrize("code", sorted(applier.REPORTED_AFTER))
def test_each_stop_of_a_lost_browser_or_wait_takes_the_report(code: str) -> None:
    session = bare()
    session.stopped = code
    assert session.finish("failed", REPORT, "", sent="no") == RECORDED
    assert applier.reported(session) == "failed"
    assert session.finish("failed", REPORT, "", sent="no") == ("Already reported.", True)
    assert session._ended() == (applier.ENDS.get(code, "Stop now: the run ended."), True)


OWN_STOPS = ["submit_disabled", "paused", "superseded", "ready", applier.QUESTION,
             applier.CLICK_EXPIRED, applier.CODE_SHOWN]  # fmt: skip


@pytest.mark.parametrize("code", OWN_STOPS)
def test_a_stop_that_is_itself_the_outcome_still_refuses_the_report(code: str) -> None:
    session = bare()
    session.stopped = code
    assert session.finish("failed", REPORT, "", sent="no") == (applier.ENDS[code], True)
    assert session.done is None
    assert applier.reported(session) is None


def test_a_report_made_before_an_own_stop_is_not_the_outcome() -> None:
    session = bare()
    session.stopped = ""
    assert session.finish("failed", REPORT, "", sent="no") == RECORDED
    session.stopped = "submit_disabled"
    assert applier.reported(session) is None
