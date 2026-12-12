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
    # A42: the agent's report after the loss is recorded, and the retry still holds.
    assert [e.data.get("outcome") for e in events(db, app_id) if e.kind == "agent_done"] == [
        "failed"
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
    browser is never retried: the application may already be on the site, so it stays
    `submit_unknown` (issue #871: a failed Try again after a possible send)."""
    app_id = started(db, person_a, Mode.direct)
    assert go(factory, app_id, Lost(after=9, on_send=True), sends_then_lost()) == "submit_unknown"
    with factory() as s:
        found = s.get(Application, app_id)
        assert found is not None
        applier.retry(s, found, found.updated_at)
        s.commit()
    assert go(factory, app_id, Lost(), lost_run(report=REPORT)) == State.submit_unknown.value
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


# --- Round 1 of the review of #968 -----------------------------------------------------------

PRESSES: dict[str, dict[str, Any]] = {
    "browser_click": {"ref": "e1"},
    "browser_type": {"ref": "e2", "text": "Ada Example", "submit": True},
    "browser_press_key": {"key": "Enter"},
    "browser_select_option": {"ref": "e2", "values": ["One month"]},
    "browser_check": {"ref": "e2"},
    "browser_file_upload": {"paths": ["cv.pdf"]},
    "browser_type_code": {"ref": "e2", "submit": "e6"},
    "browser_evaluate": {"function": "() => 1"},
}
# Each way the answer of an act can be missing: browserd raises during it (`ended`: the lease
# ended mid act, a 404 or 410, a crash; `unavailable`: unreachable, or the client's timeout),
# or answers a failure that is no refusal made before the act.
LOSSES = ["ended", "unavailable", "page_error", "timeout", "host_not_allowed", "navigation_failed"]


class Pressed(Lost):
    """The act `press` reaches the page and its answer is lost (`lose`); the lease is gone after
    it, so the run's next call finds it ended."""

    def __init__(self, press: str, lose: str) -> None:
        super().__init__(after=9)
        self.press, self.lose = press, lose

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if self.gone or name != self.press:
            return super().act(name, args, capability)
        self.gone = True
        if self.lose in ("ended", "unavailable"):
            raise BrowserError(self.lose)
        return {"ok": False, "error": self.lose, "message": "The page did not let this finish."}


def presses(name: str) -> Any:
    """Opens the posting, makes the act `name`, then goes on to the form."""

    async def go(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        await session.interact(name, dict(PRESSES[name]))
        await session.navigate(FORM)
        return applier.Ran(5, 1)

    return go


def ended_as_today(db: Session, app_id: uuid.UUID, written: str) -> None:
    """Not retried: `failed` with the loss's code, as before A38, nothing armed."""
    assert written == State.failed.value
    assert retries(db, app_id) == []
    found = application(db, app_id)
    assert (found.state, found.needs) == (State.failed, None)
    assert found.error_code in ("lease_ended", "unavailable")
    assert "agent_submit" not in [e.kind for e in events(db, app_id)]


# Review first's lease refuses browser_evaluate before any call: a script is One click Apply's.
REVIEW_PRESSES = [name for name in PRESSES if name != "browser_evaluate"]


@pytest.mark.parametrize("lose", LOSSES)
@pytest.mark.parametrize("name", REVIEW_PRESSES)
def test_an_act_that_may_press_a_control_whose_answer_was_lost_is_not_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person, name: str, lose: str
) -> None:
    """Review first's lease (Full auto's assistant's too, A32): the act reached the page, its
    answer never came back, so browserd's `step_submit` was never read (hard rule 4)."""
    app_id = item(db, factory, person_a, "review")
    ended_as_today(db, app_id, go(factory, app_id, Pressed(name, lose), presses(name)))


@pytest.mark.parametrize("lose", LOSSES)
@pytest.mark.parametrize("how", KINDS)
def test_a_click_whose_answer_was_lost_is_not_retried_in_any_mode(
    db: Session, factory: sessionmaker[Session], person_a: Person, how: str, lose: str
) -> None:
    app_id = item(db, factory, person_a, how)
    site = Pressed("browser_click", lose)
    ended_as_today(db, app_id, go(factory, app_id, site, presses("browser_click")))


@pytest.mark.parametrize("lose", LOSSES)
def test_a_script_whose_answer_was_lost_is_not_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person, lose: str
) -> None:
    app_id = item(db, factory, person_a, "direct")
    site = Pressed("browser_evaluate", lose)
    ended_as_today(db, app_id, go(factory, app_id, site, presses("browser_evaluate")))


@pytest.mark.parametrize("refusal", ["stale_ref", "credential", "submit_permit"])
@pytest.mark.parametrize("how", ["review", "full_auto"])
def test_a_refusal_made_before_the_act_then_a_lost_lease_is_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person, how: str, refusal: str
) -> None:
    """browserd refused the act before it touched the page: nothing was pressed."""
    app_id = item(db, factory, person_a, how)
    site = Pressed("browser_click", refusal)
    assert go(factory, app_id, site, presses("browser_click")) == State.queued.value


@pytest.mark.parametrize("hover", ["browser_hover", "browser_scroll"])
def test_a_hover_or_a_scroll_whose_answer_was_lost_is_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person, hover: str
) -> None:
    """Only acts that may press a control count: the pointer moved, nothing was pressed."""
    app_id = item(db, factory, person_a, "review")
    PRESSES[hover] = {"ref": "e1"}
    try:
        written = go(factory, app_id, Pressed(hover, "ended"), presses(hover))
    finally:
        del PRESSES[hover]
    assert written == State.queued.value


def test_an_expired_click_never_arms_in_the_retried_run(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """One click Apply: the requeue saw the click valid (`_click_holds`), and the retried run's
    arm falls after its 7 days (`direct.CLICK_VALID`): the arm refuses, nothing is sent."""
    app_id = started(db, person_a, Mode.direct)
    with factory() as s:
        found = s.get(Application, app_id)
        assert found is not None
        found.created_at -= timedelta(days=7) - timedelta(seconds=max(DELAYS) + 60)
        s.commit()
    assert go(factory, app_id, Lost(), lost_run()) == State.queued.value
    with factory() as s:
        found = s.get(Application, app_id)
        assert found is not None
        found.created_at -= timedelta(seconds=max(DELAYS) + 120)  # the retry's time came
        s.commit()
    site = Lost(after=9)
    assert go(factory, app_id, site, sends_then_lost()) == State.failed.value
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, applier.CLICK_EXPIRED)
    assert "agent_submit" not in [e.kind for e in events(db, app_id)]
    assert not [call for call in site.calls if call[1]]  # no act with the capability
    assert site.submissions == []
    assert len(retries(db, app_id)) == 1


# Each guard of `lost_before_send` against a send, alone, followed by a lost lease.
GUARDS: dict[str, dict[str, Any]] = {
    "a send the agent said": {"sent": "yes"},
    "a send the agent was unsure of": {"sent": "unsure"},
    "a confirmation": {"done": ("submitted", "Sent.", "https://jobs.example.org/thanks")},
    "an arm": {"armed": True},
    "a send seen": {"sent_seen": True},
    "the gate's click": {"clicked": True},
    "a traced step act": {"step_sent": True},
    "an act left without its answer": {"unanswered": True},
    "a take over": {"used": True},
    "a take over the ask could not tell": {"use_untold": True},
    "a question left": {"question": {"label": "Notice period *"}},
}


def bare(**flags: Any) -> applier.ApplySession:
    async def nothing() -> None:
        return None

    session = applier.ApplySession(tools=None, capability=None, stop=nothing, arm=nothing)
    session.stopped = "lease_ended"
    for key, value in flags.items():
        setattr(session, key, value)
    return session


def filling(db: Session, person: Person) -> Application:
    found = application(db, started(db, person, Mode.direct))
    found.state = State.filling
    return found


def test_a_lost_lease_with_none_of_the_guards_is_retried(db: Session, person_a: Person) -> None:
    assert applier.lost_before_send(db, filling(db, person_a), bare(), None) == "ended"


@pytest.mark.parametrize("flags", GUARDS.values(), ids=list(GUARDS))
def test_each_guard_against_a_send_alone_is_not_retried(
    db: Session, person_a: Person, flags: dict[str, Any]
) -> None:
    assert applier.lost_before_send(db, filling(db, person_a), bare(**flags), None) is None


@pytest.mark.parametrize("state", [State.submitting, State.needs_person, State.queued])
def test_a_lost_lease_out_of_filling_is_not_retried(
    db: Session, person_a: Person, state: State
) -> None:
    """A filling in progress only: `submitting` may have sent, the others are no run's."""
    found = filling(db, person_a)
    found.state = state
    assert applier.lost_before_send(db, found, bare(), None) is None


@pytest.mark.parametrize("sent", ["yes", "unsure"])
def test_a_said_send_then_a_lost_lease_is_not_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person, sent: str
) -> None:
    """apply_done(failed, sent) is recorded, then a later call finds the lease ended: the word
    of the send holds it."""
    app_id = started(db, person_a, Mode.direct)

    async def script(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        session.finish("failed", REPORT, "", sent=sent)
        await session.navigate(FORM)
        return applier.Ran(5, 1)

    assert go(factory, app_id, Lost(), script) != State.queued.value
    assert retries(db, app_id) == []


def test_a_confirmation_then_a_lost_lease_is_not_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    """The agent reported the site's confirmation on a page it read, with no arm."""
    app_id = started(db, person_a, Mode.direct)

    async def script(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        session.finish("submitted", "Sent.", session.url)
        await session.navigate(FORM)
        return applier.Ran(5, 1)

    assert go(factory, app_id, Lost(), script) != State.queued.value
    assert retries(db, app_id) == []


class VoidArm(Lost):
    """A35's case: the arm's act and the read at the run's end say nothing was sent; the second
    navigation does not load."""

    def __init__(self) -> None:
        super().__init__(after=1, how="page")

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if name == "browser_tabs":
            return {"ok": True, "tabs": [], "sent": False}
        result = super().act(name, args, capability)
        return {**result, "sent": False} if capability is not None else result


def test_a35_void_arm_then_a_page_that_did_not_load_is_not_retried(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)

    async def script(session: applier.ApplySession, message: str) -> applier.Ran:
        await session.navigate(json.loads(message)["posting"]["url"])
        await session.interact("browser_click", {"ref": "e1"})
        await session.interact("browser_type", {"ref": "e8", "text": "One month"})
        await session.interact("browser_click", {"ref": "e6"})  # the arm: Next, sent nothing
        await session.navigate(FORM)  # navigation_failed
        session.finish("failed", REPORT, "", sent="no")
        return applier.Ran(5, 1)

    written = go(factory, app_id, VoidArm(), script)
    assert written == State.failed.value
    assert retries(db, app_id) == []
    found = application(db, app_id)
    assert found.error_code == "navigation_failed"
    kinds = [e.kind for e in events(db, app_id)]
    assert "agent_submit" in kinds
    assert applier.SENT_NOTHING_EVENT in kinds


def test_retries_run_out_on_a_page_that_did_not_load_end_navigation_failed(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = started(db, person_a, Mode.direct)
    written = [
        go(factory, app_id, Lost(how="page"), lost_run(report=REPORT))
        for _ in range(len(DELAYS) + 1)
    ]
    assert written == ["queued"] * len(DELAYS) + ["failed"]
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, "navigation_failed")
