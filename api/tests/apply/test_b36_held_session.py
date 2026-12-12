"""Browser B36 on the api side: a Review first application that is ready keeps its session.

Production audit of 2026-11-30 to 2026-12-10: three Review first applications, filled and ready,
ended `failed` with `session_lost` before the person confirmed. Read in the code: the hold ended
the session at the first keep of its lease that did not answer ok (`browser_wait_for` answering
`person_used` after the person looked at the form through Take over, a page error, or browserd
slow once), and a person's second Review first fill, beside the first one held in the other
slot, found no room to be held (one hold per person). Now the hold ends only when the lease is
gone, its own 15 minutes are over, or browserd gave no answer for KEEP_LOST_S; while the person
holds the input it beats without a tool call; and a person may hold one per slot.

The fake site and agent are test_a20_review_first's; the clock is the session's own.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.apply import applier, confirm
from app.apply.models import State
from app.browser.client import BrowserError
from tests.apply.conftest import Person
from tests.apply.test_a5_run import application
from tests.apply.test_a19_applier import svc
from tests.apply.test_a20_review_first import (
    ReviewSite,
    confirm_now,
    review_agent,
    run,
    ticked,
)


class HeldSite(ReviewSite):
    """The keep of the held lease answers as `keeps` says, one entry a keep, then ok; the lease
    is in the person's hands (`ask_state` "held") for the polls `held` counts down."""

    def __init__(self, keeps: list[Any] | None = None, held: int = 0) -> None:
        super().__init__()
        self.keeps, self.held, self.states = list(keeps or []), held, 0

    async def ask_state(self) -> str:
        self.states += 1
        if self.held > 0:
            self.held -= 1
            return "held"
        return "back"

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if name == "browser_wait_for" and args.get("time") == 0.1 and self.keeps:
            self.kept += 1
            keep = self.keeps.pop(0)
            if isinstance(keep, BaseException):
                raise keep
            return keep
        if name == "browser_snapshot" and self.held > 0 and self.states:
            self.held = 0  # the Confirm's read waited for their Give back, then says so
            return dict(PERSON_USED)
        return super().act(name, args, capability)


def confirm_at(services_: Any, factory: Any, person: Person, app_id: uuid.UUID, after_s: float):
    """The person's Confirm once the held session has waited `after_s` on its own clock."""
    sleep, codes = services_.fill.sleep, []
    clock = services_.monotonic

    async def waiting(seconds: float) -> None:
        if seconds == confirm.POLL_S and not codes and clock() >= after_s:
            codes.append(confirm_now(factory, person, app_id, services_.fill.clock()))
        await sleep(seconds)

    services_.fill.sleep = waiting
    return codes


PERSON_USED = {"ok": False, "error": "person_used", "message": "The person used the browser."}
PAGE_ERROR = {"ok": False, "error": "page_error", "message": "The page did not let this finish."}


def test_a_keep_answered_person_used_or_a_page_error_keeps_the_session(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = HeldSite(keeps=[PERSON_USED, PAGE_ERROR])
    services_ = svc(factory, site, review_agent())
    codes = confirm_at(services_, factory, person_a, app_id, 200)
    assert run(services_, app_id) == "submitted"
    assert codes == ["confirmed"]
    assert site.keeps == []  # both answered, and the session stayed
    assert len(site.submissions) == 1


def test_while_the_person_holds_the_input_the_hold_beats_without_a_tool_call(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = HeldSite(held=10_000)  # the person holds the input through the whole wait
    services_ = svc(factory, site, review_agent())
    codes = confirm_at(services_, factory, person_a, app_id, 600)
    assert run(services_, app_id) == "submitted"
    assert codes == ["confirmed"]  # the beat went on: the Confirm was accepted after 10 minutes
    assert site.kept == 0  # no keep call while they held it: it would wait for their Give back
    assert site.states >= 9
    assert len(site.submissions) == 1


def test_browserd_slow_once_is_tried_again_and_the_session_stays(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = HeldSite(keeps=[BrowserError("unavailable"), BrowserError("busy")])
    services_ = svc(factory, site, review_agent())
    codes = confirm_at(services_, factory, person_a, app_id, 200)
    assert run(services_, app_id) == "submitted"
    assert codes == ["confirmed"]


def test_no_answer_for_keep_lost_s_or_a_lease_gone_ends_it_session_lost(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = HeldSite(keeps=[BrowserError("unavailable")] * 1000)
    services_ = svc(factory, site, review_agent())
    assert run(services_, app_id) == "failed"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, "session_lost")
    assert services_.monotonic() < confirm.READY_WAIT_S  # before the wait's own bound
    # Tried again at each poll from the first keep on, until KEEP_LOST_S without an answer.
    assert site.kept >= (confirm.KEEP_LOST_S - confirm.KEEP_S) / confirm.POLL_S
    assert site.submissions == []


def test_a_persons_two_review_first_fills_are_held_one_per_slot() -> None:
    user = uuid.uuid4()

    def held(app_id: uuid.UUID) -> applier.Held:
        brief = type("Brief", (), {"user_id": user})()
        return applier.Held(None, None, brief, app_id, None, None, "lease")  # type: ignore[arg-type]

    first, second, third = (held(uuid.uuid4()) for _ in range(3))
    try:
        assert applier.keep_held(first)
        assert applier.keep_held(second)  # before B36: refused, and the second ended lost
        assert not applier.keep_held(third)  # past confirm.HOLDS_MAX, the browser's slots
    finally:
        for one in (first, second, third):
            applier.drop_held(one.application_id)


class EditedInTakeOver(HeldSite):
    """The person changes the answer while they hold the input; the Confirm's read waits for
    their Give back, answers `person_used`, and the page read again shows their change."""

    def __init__(self, held: int, used: int = 1) -> None:
        super().__init__(held=held)
        self.used = used

    def act(self, name: str, args: dict[str, Any], capability: Any) -> dict[str, Any]:
        if name == "browser_snapshot" and self.held > 0 and self.states:
            self.used -= 1
            if self.used <= 0:
                self.held = 0
            self.values["e7"] = "changed by the page"
            return dict(PERSON_USED)
        return super().act(name, args, capability)


def test_a_form_the_person_changed_in_their_take_over_is_never_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = EditedInTakeOver(held=10_000)
    services_ = svc(factory, site, review_agent())
    codes = confirm_at(services_, factory, person_a, app_id, 200)
    run(services_, app_id)
    assert codes == ["confirmed"]
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, "form_changed")
    assert site.submissions == []
    assert site.gate_clicks == []


def test_a_confirm_read_answering_person_used_twice_is_never_sent(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = EditedInTakeOver(held=10_000, used=2)
    services_ = svc(factory, site, review_agent())
    codes = confirm_at(services_, factory, person_a, app_id, 200)
    run(services_, app_id)
    assert codes == ["confirmed"]
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, "form_changed")
    assert site.submissions == []


class GoneSite(HeldSite):
    async def ask_state(self) -> str:
        self.states += 1
        return "ended"


def test_a_lease_gone_ends_the_hold_session_lost_at_its_first_keep(
    db: Session, factory: sessionmaker[Session], person_a: Person
) -> None:
    app_id = ticked(db, person_a)
    site = GoneSite()
    services_ = svc(factory, site, review_agent())
    assert run(services_, app_id) == "failed"
    found = application(db, app_id)
    assert (found.state, found.error_code) == (State.failed, "session_lost")
    assert services_.monotonic() < confirm.KEEP_LOST_S  # at the first keep, not 150 s later
    assert site.states == 1
    assert site.submissions == []
