"""A browser lost under the assistant before any send is retried (apply A38, issue #965), on a
real Postgres and the fake sites of A19, A25 and A34: a run of the apply agent (One click Apply,
A19; Review first, A20; Full auto on a form no adapter knows, A32) whose lease ended under it,
whose browserd could not be reached, or whose last page did not load before the agent reported
failed with no send clicked, goes back to `queued` as an adapter's fill does before the click
(`failures.after_failure`: the waits of APPLY_RETRY_DELAYS_S by the application's attempt, the
same `retry` event), then ends `failed` with its code. A run that armed the send, traced a step
act, saw the person take the browser, or said a send was clicked keeps today's end (maybe sent,
or failed), never retried by itself. No browser, no model, no company."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, failures
from app.apply.models import Application, Mode, State
from app.browser.client import BrowserError
from tests.apply.conftest import Person
from tests.apply.test_a5_run import application, events, started
from tests.apply.test_a20_review_first import ticked
from tests.apply.test_a25_waits import AskSite, go_apply, svc
from tests.apply.test_a34_not_sent_at_a_wall import Wall, assistant_item

FORM = "https://jobs.example.org/apply/42"
REPORT = "The browser stopped working after I opened the posting, so I could not reach the form."
DELAYS = failures.retry_delays()


class Lost(AskSite):
    """A19's site whose browser goes away under the run: past `after` navigations, every call
    raises browserd's `how` (`ended`: the lease is gone, as a crash or a stalled CDP connection
    ends it; `unavailable`: browserd cannot be reached), or, `how` "page", the navigation answers
    `navigation_failed`. `on_send`: the act sent with the capability (the arm's) loses it
    instead. `taken`: the first navigation answers that the person used the browser."""

    def __init__(
        self, *, after: int = 1, how: str = "ended", on_send: bool = False, taken: bool = False
    ) -> None:
        super().__init__()
        self.after, self.how, self.on_send, self.taken = after, how, on_send, taken
        self.navigations, self.gone = 0, False

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if self.gone:
            raise BrowserError("ended")
        if self.on_send and capability is not None:
            self.gone = True
            raise BrowserError("ended")
        if name == "browser_navigate":
            self.navigations += 1
            if self.taken and self.navigations == 1:
                return {"ok": False, "error": "person_used"}
            if self.navigations > self.after:
                if self.how == "page":
                    message = "The page did not let this navigation finish."
                    return {"ok": False, "error": "navigation_failed", "message": message}
                self.gone = True
                raise BrowserError(self.how)
        return super().act(name, args, capability)


def lost_run(*, report: str | None = None, sent: str = "no") -> Any:
    """Opens the posting, then the form (where the browser is lost), then reports failed with
    `sent` when `report`, as the production run's agent did."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        await session.navigate(FORM)
        if report is not None:
            session.finish("failed", report, "", sent=sent)
        return applier.Ran(5, 1)

    return go


def sends_then_lost() -> Any:
    """One click Apply's agent fills both steps and clicks Submit application: the arm commits
    `submitting` and `agent_submit`, and the act with the capability loses the browser."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        await session.interact("browser_click", {"ref": "e1"})
        await session.interact("browser_type", {"ref": "e8", "text": "One month"})
        await session.interact("browser_click", {"ref": "e6"})
        await session.interact("browser_type", {"ref": "e7", "text": "Its robots."})
        await session.interact("browser_click", {"ref": "e9"})
        return applier.Ran(5, 1)

    return go


def stepped_then_lost() -> Any:
    """Review first's lease: the posting's View job is a step act browserd traces, then the
    lease is gone."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        await session.interact("browser_click", {"ref": "e6"})
        session.tools.gone = True  # type: ignore[attr-defined]
        await session.snapshot()
        return applier.Ran(5, 1)

    return go


class LostWall(Wall):
    gone = False

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if self.gone:
            raise BrowserError("ended")
        return super().act(name, args, capability)


def item(db: Session, factory: sessionmaker[Session], person: Person, how: str) -> uuid.UUID:
    """One application of the assistant: One click Apply's click, Review first's Apply with the
    box ticked, or a Full auto Like on a form no adapter knows (A32)."""
    if how == "direct":
        return started(db, person, Mode.direct)
    if how == "review":
        return ticked(db, person)
    return assistant_item(db, factory, person)


def retries(db: Session, app_id: uuid.UUID) -> list[dict[str, Any]]:
    """The retries the app made by itself (a person's Try again has no `needs`)."""
    return [e.data for e in events(db, app_id) if e.kind == "retry" and "needs" in e.data]


def go(factory: sessionmaker[Session], app_id: uuid.UUID, site: AskSite, script: Any) -> str:
    return go_apply(svc(factory, site, script), app_id)


KINDS = ["direct", "review", "full_auto"]


@pytest.mark.parametrize("how", KINDS)
def test_a_lease_lost_before_any_act_is_retried_twice_at_most_then_failed(
    db: Session, factory: sessionmaker[Session], person_a: Person, how: str
) -> None:
    """The production run (2026-12-01): the posting opened, the browser gone at the form."""
    app_id = item(db, factory, person_a, how)
    first = application(db, app_id).attempt  # A32: the adapters' fill that handed it over
    written: list[str] = []
    for _ in range(len(DELAYS) + 1 - first):
        written.append(go(factory, app_id, Lost(), lost_run(report=REPORT)))
        db.expire_all()
    found = application(db, app_id)
    assert written == ["queued"] * (len(DELAYS) - first) + ["failed"]
    assert (found.state, found.error_code, found.needs) == (State.failed, "lease_ended", None)
    said = retries(db, app_id)
    assert [one["delay_s"] for one in said] == list(DELAYS[first:])
    assert all(one["code"] == "lease_ended" and one["needs"] == "retry" for one in said)
    assert [e.data.get("outcome") for e in events(db, app_id) if e.kind == "agent_done"] == [
        None
    ] * len(written)
    assert "agent_submit" not in [e.kind for e in events(db, app_id)]


def test_each_retry_waits_its_time_and_counts_the_attempt(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    assert go(factory, app_id, Lost(), lost_run()) == "queued"
    found = application(db, app_id)
    assert (found.state, found.needs, found.error_code, found.attempt) == (
        State.queued,
        failures.RETRY,
        "lease_ended",
        1,
    )
    (said,) = retries(db, app_id)
    assert (said["attempt"], said["delay_s"]) == (1, DELAYS[0])
    # The tick asks for it only once its time came (A10a's `retry_waiting`).
    waiting = failures.retry_waiting(found.updated_at + timedelta(seconds=DELAYS[0] - 1), DELAYS)
    due = failures.retry_waiting(found.updated_at + timedelta(seconds=DELAYS[0] + 1), DELAYS)
    where = Application.id == app_id
    assert db.scalar(sa.select(sa.func.count()).where(where, waiting)) == 1
    assert db.scalar(sa.select(sa.func.count()).where(where, due)) == 0


@pytest.mark.parametrize("how", ["unavailable", "page"])
def test_browserd_unreachable_or_a_page_that_did_not_load_is_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person, how: str
) -> None:
    app_id = started(db, person_a, Mode.direct)
    assert go(factory, app_id, Lost(how=how), lost_run(report=REPORT)) == "queued"
    found = application(db, app_id)
    code = "unavailable" if how == "unavailable" else "navigation_failed"
    assert (found.state, found.error_code) == (State.queued, code)
    assert retries(db, app_id)[0]["code"] == code


def test_a_page_that_did_not_load_then_a_word_of_a_send_is_never_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    written = go(factory, app_id, Lost(how="page"), lost_run(report=REPORT, sent="unsure"))
    assert written == State.submit_unknown.value
    assert retries(db, app_id) == []


def test_a_page_that_did_not_load_with_no_report_is_not_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """A page that did not load is a loss only on the agent's own report of failed, no send."""
    app_id = started(db, person_a, Mode.direct)
    assert go(factory, app_id, Lost(how="page"), lost_run()) == State.failed.value
    assert retries(db, app_id) == []


def test_a_lease_lost_after_the_arm_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    written = go(factory, app_id, Lost(after=9, on_send=True), sends_then_lost())
    found = application(db, app_id)
    assert written == State.submit_unknown.value
    assert (found.state, found.error_code) == (State.submit_unknown, "lease_ended")
    assert "agent_submit" in [e.kind for e in events(db, app_id)]
    assert retries(db, app_id) == []


@pytest.mark.parametrize("how", ["review", "full_auto"])
def test_a_lease_lost_after_a_traced_step_act_stays_maybe_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person, how: str
) -> None:
    app_id = item(db, factory, person_a, how)
    assert go(factory, app_id, LostWall(), stepped_then_lost()) == State.submit_unknown.value
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.submit_unknown, "sent_before_confirm")
    assert retries(db, app_id) == []


def test_the_person_s_take_over_before_the_loss_is_not_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """They may have sent it themselves in the browser."""
    app_id = started(db, person_a, Mode.direct)

    async def script(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])  # the person used it
        await session.snapshot()
        await session.navigate(FORM)
        return applier.Ran(5, 1)

    assert go(factory, app_id, Lost(taken=True), script) == State.failed.value
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, "lease_ended")
    assert retries(db, app_id) == []


def test_an_earlier_possible_send_is_never_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """A run after the person's Try again of a `submit_unknown` (`earlier_send`) that loses its
    browser ends failed: the application may already be on the site."""
    app_id = started(db, person_a, Mode.direct)
    assert go(factory, app_id, Lost(after=9, on_send=True), sends_then_lost()) == "submit_unknown"
    with factory() as s:
        found = s.get(Application, app_id)
        assert found is not None
        applier.retry(s, found, found.updated_at)
        s.commit()
    assert go(factory, app_id, Lost(), lost_run(report=REPORT)) == State.failed.value
    assert retries(db, app_id) == []


def test_a_one_click_apply_whose_click_expires_before_the_retry_is_not_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    with factory() as s:
        found = s.get(Application, app_id)
        assert found is not None
        found.created_at -= timedelta(days=7) - timedelta(seconds=max(DELAYS) - 1)
        s.commit()
    assert go(factory, app_id, Lost(), lost_run()) == State.failed.value
    assert retries(db, app_id) == []


def test_the_runs_origin_is_the_like_or_the_click(
    db: Session, factory: sessionmaker[Session], person_a: Person, person_b: Person
) -> None:
    """Activity's trigger of the assistant's run (`applier.origin`)."""
    clicked = started(db, person_a, Mode.direct)
    liked = assistant_item(db, factory, person_b)
    assert applier.origin(db, application(db, clicked)) == "apply"
    assert applier.origin(db, application(db, liked)) == "like"
